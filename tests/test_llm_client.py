"""
Tests for LLM retry handling and provider communication.

All network requests and retry delays are mocked.
No API key or internet connection is required.
"""

import unittest

from datetime import datetime, timezone, timedelta
from email.message import Message
from email.utils import format_datetime
from unittest.mock import patch
from urllib.error import HTTPError

from agent.llm_client import (
    LLMClient,
    LLMConfig,
    LLMError,
    parse_retry_after,
    MAX_RETRY_DELAY,
)


class TestLLMClient(unittest.TestCase):

    def setUp(self):

        self.retry_events = []

        self.config = LLMConfig(
            provider="openai_compatible",
            base_url="https://example.invalid/v1",
            model="test-model",
            timeout=10.0,
            max_retries=3,
        )

        self.client = LLMClient(
            config=self.config,
            on_retry=self.retry_events.append,
        )

        self.messages = [
            {
                "role": "user",
                "content": "Find valid routes.",
            }
        ]

        self.success_response = {
            "role": "assistant",
            "content": "Test response",
        }

    # ========================================================
    # Retry-After parsing
    # ========================================================

    def test_numeric_retry_after(self):

        self.assertEqual(
            parse_retry_after("15"),
            15.0,
        )

        self.assertEqual(
            parse_retry_after("2.5"),
            2.5,
        )

        self.assertEqual(
            parse_retry_after("0"),
            0.0,
        )

    def test_invalid_retry_after(self):

        invalid_values = [
            None,
            "",
            "-1",
            "invalid",
            "nan",
            "inf",
            "-inf",
        ]

        for value in invalid_values:

            with self.subTest(value=value):

                self.assertIsNone(
                    parse_retry_after(value)
                )

    def test_http_date_retry_after(self):

        future_time = (
            datetime.now(timezone.utc)
            + timedelta(seconds=120)
        )

        header = format_datetime(
            future_time,
            usegmt=True,
        )

        delay = parse_retry_after(header)

        self.assertIsNotNone(delay)

        self.assertGreaterEqual(delay, 110.0)

        self.assertLessEqual(delay, 120.0)

        past_time = (
            datetime.now(timezone.utc)
            - timedelta(seconds=60)
        )

        past_header = format_datetime(
            past_time,
            usegmt=True,
        )

        self.assertEqual(
            parse_retry_after(past_header),
            0.0,
        )

    # ========================================================
    # HTTP error handling
    # ========================================================

    def test_http_429_header_handling(self):

        headers = Message()

        headers["Retry-After"] = "12"

        http_error = HTTPError(
            url=self.config.endpoint,
            code=429,
            msg="Too Many Requests",
            hdrs=headers,
            fp=None,
        )

        with patch(
            "agent.llm_client.urlopen",
            side_effect=http_error,
        ):

            with self.assertRaises(LLMError) as context:

                self.client._request_once(
                    self.messages,
                    None,
                )

        error = context.exception

        self.assertEqual(error.status_code, 429)

        self.assertTrue(error.retryable)

        self.assertEqual(error.retry_after, 12.0)

    # ========================================================
    # Rate-limit retries
    # ========================================================

    def test_rate_limit_respects_provider_delay(self):

        error = LLMError(
            "LLM provider rate limit exceeded.",
            retryable=True,
            status_code=429,
            retry_after=12.0,
        )

        with patch.object(
            self.client,
            "_request_once",
            side_effect=[
                error,
                self.success_response,
            ],
        ) as request_mock:

            with patch(
                "agent.llm_client.time.sleep",
            ) as sleep_mock:

                response = self.client.chat(
                    self.messages
                )

        self.assertEqual(
            response,
            self.success_response,
        )

        self.assertEqual(
            request_mock.call_count,
            2,
        )

        sleep_mock.assert_called_once_with(12.0)

        self.assertEqual(
            len(self.retry_events),
            1,
        )

        self.assertEqual(
            self.retry_events[0]["delay_seconds"],
            12.0,
        )

    def test_rate_limit_exponential_backoff(self):

        errors = [
            LLMError(
                "Rate limit exceeded.",
                retryable=True,
                status_code=429,
            )
            for _ in range(3)
        ]

        with patch.object(
            self.client,
            "_request_once",
            side_effect=[
                *errors,
                self.success_response,
            ],
        ) as request_mock:

            with patch(
                "agent.llm_client.time.sleep",
            ) as sleep_mock:

                response = self.client.chat(
                    self.messages
                )

        self.assertEqual(
            response,
            self.success_response,
        )

        self.assertEqual(
            request_mock.call_count,
            4,
        )

        actual_delays = [
            call.args[0]
            for call in sleep_mock.call_args_list
        ]

        self.assertEqual(
            actual_delays,
            [5.0, 10.0, 20.0],
        )

        self.assertEqual(
            len(self.retry_events),
            3,
        )

    def test_long_provider_delay_fails_fast(self):

        requested_delay = MAX_RETRY_DELAY + 60.0

        error = LLMError(
            "Rate limit exceeded.",
            retryable=True,
            status_code=429,
            retry_after=requested_delay,
        )

        with patch.object(
            self.client,
            "_request_once",
            side_effect=error,
        ) as request_mock:

            with patch(
                "agent.llm_client.time.sleep",
            ) as sleep_mock:

                with self.assertRaises(
                    LLMError
                ) as context:

                    self.client.chat(
                        self.messages
                    )

        self.assertEqual(
            request_mock.call_count,
            1,
        )

        sleep_mock.assert_not_called()

        self.assertEqual(
            context.exception.status_code,
            429,
        )

        self.assertFalse(
            context.exception.retryable
        )

        self.assertEqual(
            context.exception.retry_after,
            requested_delay,
        )

        self.assertIn(
            "Please retry after",
            str(context.exception),
        )

        self.assertEqual(
            len(self.retry_events),
            0,
        )

    # ========================================================
    # Network and permanent failures
    # ========================================================

    def test_network_retry_backoff_unchanged(self):

        error = LLMError(
            "Network request failed.",
            retryable=True,
        )

        with patch.object(
            self.client,
            "_request_once",
            side_effect=[
                error,
                self.success_response,
            ],
        ) as request_mock:

            with patch(
                "agent.llm_client.time.sleep",
            ) as sleep_mock:

                response = self.client.chat(
                    self.messages
                )

        self.assertEqual(
            response,
            self.success_response,
        )

        self.assertEqual(
            request_mock.call_count,
            2,
        )

        sleep_mock.assert_called_once_with(1.0)

    def test_non_retryable_errors(self):

        for status_code in (401, 403, 413):

            with self.subTest(status=status_code):

                error = LLMError(
                    f"HTTP error {status_code}.",
                    retryable=False,
                    status_code=status_code,
                )

                with patch.object(
                    self.client,
                    "_request_once",
                    side_effect=error,
                ) as request_mock:

                    with patch(
                        "agent.llm_client.time.sleep",
                    ) as sleep_mock:

                        with self.assertRaises(
                            LLMError
                        ) as context:

                            self.client.chat(
                                self.messages
                            )

                self.assertEqual(
                    request_mock.call_count,
                    1,
                )

                sleep_mock.assert_not_called()

                self.assertEqual(
                    context.exception.status_code,
                    status_code,
                )

        self.assertEqual(
            len(self.retry_events),
            0,
        )

    def test_retry_budget_exhaustion(self):

        error = LLMError(
            "Persistent server failure.",
            retryable=True,
            status_code=503,
        )

        with patch.object(
            self.client,
            "_request_once",
            side_effect=error,
        ) as request_mock:

            with patch(
                "agent.llm_client.time.sleep",
            ) as sleep_mock:

                with self.assertRaises(LLMError):

                    self.client.chat(
                        self.messages
                    )

        self.assertEqual(
            request_mock.call_count,
            self.config.max_retries + 1,
        )

        self.assertEqual(
            sleep_mock.call_count,
            self.config.max_retries,
        )

        actual_delays = [
            call.args[0]
            for call in sleep_mock.call_args_list
        ]

        self.assertEqual(
            actual_delays,
            [1.0, 2.0, 4.0],
        )

        self.assertEqual(
            len(self.retry_events),
            self.config.max_retries,
        )


if __name__ == "__main__":

    unittest.main()