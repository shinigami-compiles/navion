"""
OpenAI-compatible LLM client.

Supports hosted providers, local Ollama, native function
calling, bounded API retries, and offline scripted testing.

No provider-specific SDK is required.
"""

import os
import ssl
import json
import math
import time
import re
import http.client

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Sequence
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

from dotenv import load_dotenv


# ============================================================
# LLM configuration constants
# ============================================================

SUPPORTED_PROVIDERS = (
    "openai_compatible",
    "ollama",
)

MAX_ALLOWED_RETRIES = 3

MAX_RETRY_DELAY = 30.0

MAX_RESPONSE_BYTES = 2 * 1024 * 1024

PROJECT_ROOT = Path(__file__).resolve().parents[1]


# ============================================================
# Custom LLM exception
# ============================================================

class LLMError(RuntimeError):
    """Raised when LLM configuration or communication fails."""

    def __init__(
        self,
        message: str,
        retryable: bool = False,
        status_code: int | None = None,
        retry_after: float | None = None,
    ):

        super().__init__(message)

        self.retryable = retryable

        self.status_code = status_code

        self.retry_after = retry_after


# ============================================================
# LLM configuration model
# ============================================================

@dataclass(frozen=True, slots=True)
class LLMConfig:

    provider: str

    base_url: str

    model: str

    api_key: str = field(
        default="",
        repr=False,
    )

    timeout: float = 60.0

    max_retries: int = 3

    @property
    def endpoint(self) -> str:
        """Return the OpenAI-compatible chat endpoint."""

        return (
            self.base_url.rstrip("/")
            + "/chat/completions"
        )


# ============================================================
# Configuration loading
# ============================================================

def load_llm_config() -> LLMConfig:
    """Load and validate the LLM environment configuration."""

    load_dotenv(
        PROJECT_ROOT / ".env",
        override=False,
    )

    provider = os.getenv(
        "LLM_PROVIDER",
        "openai_compatible",
    ).strip().lower()

    if provider not in SUPPORTED_PROVIDERS:

        raise LLMError(
            f"Unsupported LLM provider: {provider}"
        )

    if provider == "ollama":

        base_url = os.getenv(
            "OLLAMA_BASE_URL",
            "http://localhost:11434/v1",
        ).strip()

        model = os.getenv(
            "OLLAMA_MODEL",
            "qwen3:8b",
        ).strip()

        # Local Ollama does not require a hosted API key.
        api_key = ""

    else:

        base_url = os.getenv(
            "LLM_BASE_URL",
            "",
        ).strip()

        model = os.getenv(
            "LLM_MODEL",
            "",
        ).strip()

        api_key = os.getenv(
            "LLM_API_KEY",
            "",
        ).strip()

    try:

        timeout = float(
            os.getenv("LLM_TIMEOUT", "60")
        )

        max_retries = int(
            os.getenv("LLM_MAX_RETRIES", "3")
        )

    except (ValueError, TypeError) as exc:

        raise LLMError(
            "Invalid LLM timeout or retry configuration."
        ) from exc

    if not math.isfinite(timeout) or timeout <= 0:

        raise LLMError(
            "LLM_TIMEOUT must be finite and positive."
        )

    if not 0 <= max_retries <= MAX_ALLOWED_RETRIES:

        raise LLMError(
            f"LLM_MAX_RETRIES must be between 0 and "
            f"{MAX_ALLOWED_RETRIES}."
        )

    try:

        parsed_url = urlsplit(base_url)

        hostname = parsed_url.hostname

    except ValueError as exc:

        raise LLMError(
            "Invalid LLM base URL."
        ) from exc

    if (
        parsed_url.scheme not in ("http", "https")
        or not hostname
        or parsed_url.username is not None
        or parsed_url.password is not None
        or parsed_url.query
        or parsed_url.fragment
    ):

        raise LLMError(
            "LLM base URL must be a valid HTTP or HTTPS "
            "endpoint without embedded credentials."
        )

    local_endpoint = hostname in (
        "localhost",
        "127.0.0.1",
        "::1",
    )

    if provider == "openai_compatible":

        if not api_key and not local_endpoint:

            raise LLMError(
                "LLM_API_KEY is not configured."
            )

        if api_key and parsed_url.scheme != "https":

            if not local_endpoint:

                raise LLMError(
                    "Hosted API keys require an HTTPS endpoint."
                )

    if "\n" in api_key or "\r" in api_key:

        raise LLMError(
            "Invalid API key format."
        )

    if not model:

        raise LLMError(
            "The LLM model name is not configured."
        )

    return LLMConfig(
        provider=provider,
        base_url=base_url.rstrip("/"),
        model=model,
        api_key=api_key,
        timeout=timeout,
        max_retries=max_retries,
    )


# ============================================================
# Assistant message normalization
# ============================================================

def normalize_assistant_message(
    message: dict,
) -> dict:
    """
    Normalize an OpenAI-compatible assistant response.

    Returns standard assistant content and tool calls
    for use by the orchestration layer.
    """

    if not isinstance(message, dict):

        raise LLMError(
            "Invalid assistant message.",
            retryable=True,
        )

    role = message.get(
        "role",
        "assistant",
    )

    if role != "assistant":

        raise LLMError(
            "Unexpected LLM response role.",
            retryable=True,
        )

    content = message.get("content")

    if (
        content is not None
        and not isinstance(content, str)
    ):

        raise LLMError(
            "Invalid assistant content.",
            retryable=True,
        )

    raw_tool_calls = message.get(
        "tool_calls"
    ) or []

    if not isinstance(raw_tool_calls, list):

        raise LLMError(
            "Invalid LLM tool call structure.",
            retryable=True,
        )

    normalized_calls = []

    seen_ids = set()

    for call in raw_tool_calls:

        if not isinstance(call, dict):

            raise LLMError(
                "Malformed tool call.",
                retryable=True,
            )

        call_id = call.get("id")

        function = call.get("function")

        if (
            not isinstance(call_id, str)
            or not call_id
            or call_id in seen_ids
            or call.get("type", "function") != "function"
            or not isinstance(function, dict)
        ):

            raise LLMError(
                "Malformed function call.",
                retryable=True,
            )

        name = function.get("name")

        arguments = function.get(
            "arguments",
            "{}",
        )

        if not isinstance(name, str) or not name:

            raise LLMError(
                "Tool call has no valid function name.",
                retryable=True,
            )

        # Some compatible providers return arguments
        # directly as an object instead of a JSON string.
        if isinstance(arguments, dict):

            try:

                arguments = json.dumps(
                    arguments,
                    allow_nan=False,
                )

            except (ValueError, TypeError) as exc:

                raise LLMError(
                    "Invalid function arguments.",
                    retryable=True,
                ) from exc

        if not isinstance(arguments, str):

            raise LLMError(
                "Invalid function argument format.",
                retryable=True,
            )

        normalized_calls.append(
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": arguments,
                },
            }
        )

        seen_ids.add(call_id)

    if (
        not normalized_calls
        and not (content and content.strip())
    ):

        raise LLMError(
            "The LLM returned an empty response.",
            retryable=True,
        )

    normalized_message = {
        "role": "assistant",
        "content": content,
    }

    if normalized_calls:

        normalized_message["tool_calls"] = (
            normalized_calls
        )

    return normalized_message


def parse_chat_response(
    response: dict,
) -> dict:
    """Extract the assistant message from a chat response."""

    try:

        message = response["choices"][0]["message"]

    except (
        KeyError,
        IndexError,
        TypeError,
    ) as exc:

        raise LLMError(
            "Malformed chat completion response.",
            retryable=True,
        ) from exc

    return normalize_assistant_message(message)


# ============================================================
# Provider token usage extraction
# ============================================================

def extract_token_usage(response: dict) -> dict:
    """
    Extract provider-reported token usage.

    Missing or invalid token counts remain unknown.
    Never estimate actual API consumption.
    """

    usage = (
        response.get("usage")
        if isinstance(response, dict)
        else None
    )

    if not isinstance(usage, dict):
        usage = {}

    def nonnegative_int(value):

        if type(value) is int and value >= 0:
            return value

        return None

    prompt_details = usage.get(
        "prompt_tokens_details"
    )

    completion_details = usage.get(
        "completion_tokens_details"
    )

    if not isinstance(prompt_details, dict):
        prompt_details = {}

    if not isinstance(completion_details, dict):
        completion_details = {}

    metrics = {
        "prompt_tokens": nonnegative_int(
            usage.get("prompt_tokens")
        ),
        "completion_tokens": nonnegative_int(
            usage.get("completion_tokens")
        ),
        "total_tokens": nonnegative_int(
            usage.get("total_tokens")
        ),
        "cached_tokens": nonnegative_int(
            prompt_details.get("cached_tokens")
        ),
        "reasoning_tokens": nonnegative_int(
            completion_details.get("reasoning_tokens")
        ),
    }


    # --------------------------------------------------------
    # Safe completion termination diagnostics
    # --------------------------------------------------------

    finish_reason = None

    if isinstance(response, dict):

        choices = response.get("choices")

        if (
            isinstance(choices, list)
            and choices
            and isinstance(choices[0], dict)
        ):

            reason = choices[0].get("finish_reason")

            if reason in (
                "stop",
                "length",
                "tool_calls",
                "content_filter",
                "function_call",
            ):

                finish_reason = reason

    metrics["finish_reason"] = finish_reason


    metrics["usage_complete"] = all(
        metrics[key] is not None
        for key in (
            "prompt_tokens",
            "completion_tokens",
            "total_tokens",
        )
    )

    return metrics


# ============================================================
# Provider rate-limit header extraction
# ============================================================

def extract_rate_limit_headers(headers) -> dict:
    """
    Extract allowlisted rate-limit metadata.

    Never record authorization headers, API keys,
    cookies, or unrelated provider response headers.
    """

    if headers is None:
        return {}

    normalized = {
        name.lower(): value
        for name, value in headers.items()
        if isinstance(name, str)
    }

    result = {}

    # --------------------------------------------------------
    # Request and token counters
    # --------------------------------------------------------

    for header, field in (
        (
            "x-ratelimit-limit-requests",
            "limit_requests",
        ),
        (
            "x-ratelimit-remaining-requests",
            "remaining_requests",
        ),
        (
            "x-ratelimit-limit-tokens",
            "limit_tokens",
        ),
        (
            "x-ratelimit-remaining-tokens",
            "remaining_tokens",
        ),
    ):

        value = normalized.get(header)

        if isinstance(value, str):

            value = value.strip()

            if (
                0 < len(value) <= 18
                and value.isascii()
                and value.isdigit()
            ):

                result[field] = int(value)

    # --------------------------------------------------------
    # Provider reset intervals
    # --------------------------------------------------------

    for header, field in (
        (
            "x-ratelimit-reset-requests",
            "reset_requests",
        ),
        (
            "x-ratelimit-reset-tokens",
            "reset_tokens",
        ),
    ):

        value = normalized.get(header)

        if isinstance(value, str):

            value = value.strip()

            if (
                0 < len(value) <= 64
                and re.fullmatch(
                    r"(?:[0-9]+(?:\.[0-9]+)?(?:ms|s|m|h|d))+",
                    value,
                )
            ):

                result[field] = value

    return result



def parse_retry_after(value: str | None) -> float | None:
    """
    Read a Retry-After delay in seconds or HTTP-date form.
    """
    if not value:
        return None

    try:
        delay = float(value)

    except (ValueError, TypeError):

        try:
            retry_time = parsedate_to_datetime(value)

            if retry_time.tzinfo is None:
                retry_time = retry_time.replace(
                    tzinfo=timezone.utc
                )

            delay = max(
                0.0,
                (
                    retry_time
                    - datetime.now(timezone.utc)
                ).total_seconds(),
            )

        except (ValueError, TypeError, OverflowError):
            return None

    if not math.isfinite(delay) or delay < 0:
        return None

    return delay



# ============================================================
# OpenAI-compatible LLM client
# ============================================================

class LLMClient:
    """HTTP-based LLM client supporting native tool calling."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        on_retry: Callable[[dict], None] | None = None,
        on_telemetry: Callable[[dict], None] | None = None,
    ):

        self.config = (
            config
            if config is not None
            else load_llm_config()
        )

        self.on_retry = on_retry

        self.on_telemetry = on_telemetry

        self._http_attempt_sequence = 0



    # --------------------------------------------------------
    # API telemetry
    # --------------------------------------------------------

    def emit_telemetry(
        self,
        event: str,
        **details,
    ) -> None:
        """
        Emit structured API telemetry independently
        of the navigation conversation.

        Telemetry failures must not interrupt planning
        or cause additional API retries.
        """

        if self.on_telemetry is not None:

            try:

                self.on_telemetry(
                    {
                        "event": event,
                        "model": self.config.model,
                        **details,
                    }
                )

            except Exception:

                pass


    # --------------------------------------------------------
    # Provider rate-limit diagnostics
    # --------------------------------------------------------

    def record_rate_limit_headers(
        self,
        headers,
        http_attempt_id: int,
        status_code: int | None = None,
    ) -> None:
        """
        Record provider rate-limit information without
        affecting API execution or navigation behavior.
        """

        try:

            details = extract_rate_limit_headers(
                headers
            )

            if details:

                self.emit_telemetry(
                    "llm_rate_limit",

                    http_attempt_id=http_attempt_id,

                    status_code=(
                        status_code
                        if type(status_code) is int
                        else None
                    ),

                    **details,
                )

        except Exception:

            # Diagnostic failures must not interrupt
            # successful navigation requests.

            pass


    # --------------------------------------------------------
    # HTTP request construction
    # --------------------------------------------------------

    def build_request(
        self,
        messages: Sequence[dict],
        tools: Sequence[dict] | None = None,
    ) -> Request:
        """Build an OpenAI-compatible chat completion request."""

        payload = {
            "model": self.config.model,
            "messages": list(messages),
            "stream": False,
        }

        # --------------------------------------------------------
        # Groq GPT-OSS completion budget
        # --------------------------------------------------------

        if (
            self.config.provider == "openai_compatible"
            and urlsplit(self.config.base_url).hostname
            == "api.groq.com"
            and self.config.model == "openai/gpt-oss-20b"
        ):

            constraint_phase = (
                tools
                and len(tools) == 1
                and tools[0]["function"]["name"]
                == "update_constraints"
            )

            # Adaptive reasoning according to execution phase.

            payload["reasoning_effort"] = (
                "low" if constraint_phase else "medium"
            )

            payload["max_completion_tokens"] = 3072

            # Focus initial constraint interpretation.

            if (
                constraint_phase
                and payload["messages"]
                and payload["messages"][0].get("role")
                == "system"
            ):

                first = payload["messages"][0]

                payload["messages"][0] = {
                    **first,
                    "content": first["content"] + (
                        "\n\nCURRENT ACTION: Interpret only the user's "
                        "explicit constraint updates and preference. "
                        "The only available tool is update_constraints. "
                        "Call it now using its schema. Do not search for "
                        "routes or decide feasibility in this phase; "
                        "Python handles those operations later. "
                        "Preserve all unspecified fields."
                    ),
                }

        if tools:

            payload["tools"] = list(tools)

            if self.config.provider == "openai_compatible":

                payload["tool_choice"] = "auto"

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Vavetek-Navigation-Agent/1.0",
        }

        if self.config.api_key:

            headers["Authorization"] = (
                f"Bearer {self.config.api_key}"
            )

        try:

            body = json.dumps(
                payload,
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")

        except (ValueError, TypeError) as exc:

            raise LLMError(
                "Unable to serialize the LLM request."
            ) from exc

        return Request(
            url=self.config.endpoint,
            data=body,
            headers=headers,
            method="POST",
        )

    # --------------------------------------------------------
    # Single HTTP attempt
    # --------------------------------------------------------

    def _request_once(
        self,
        messages: Sequence[dict],
        tools: Sequence[dict] | None,
    ) -> dict:
        """Execute one HTTP request and normalize its response."""

        request = self.build_request(
            messages,
            tools,
        )

        # Record each actual HTTP attempt separately
        # from the logical LLM decision count.

        self._http_attempt_sequence += 1

        http_attempt_id = (
            self._http_attempt_sequence
        )

        self.emit_telemetry(
            "llm_http_attempt",
            http_attempt_id=http_attempt_id,
            request_bytes=len(
                request.data or b""
            ),
        )

        try:

            with urlopen(
                request,
                timeout=self.config.timeout,
            ) as response:

                # Capture provider rate-limit information.

                self.record_rate_limit_headers(
                    headers=getattr(
                        response,
                        "headers",
                        None,
                    ),

                    http_attempt_id=http_attempt_id,

                    status_code=getattr(
                        response,
                        "status",
                        None,
                    ),
                )

                raw_data = response.read(
                    MAX_RESPONSE_BYTES + 1
                )

        except HTTPError as exc:

            status = exc.code

            # Preserve rate-limit diagnostics for failed
            # HTTP requests, including HTTP 429.

            self.record_rate_limit_headers(
                headers=getattr(
                    exc,
                    "headers",
                    None,
                ),

                http_attempt_id=http_attempt_id,

                status_code=status,
            )

            retry_after = parse_retry_after(
                exc.headers.get("Retry-After")
                if exc.headers is not None
                else None
            )


            retryable = (
                status in (408, 429)
                or 500 <= status < 600
            )

            # Some providers report malformed generated
            # tool calls as HTTP 400 tool_use_failed.
            if status == 400:

                try:

                    error_data = json.loads(
                        exc.read(65536)
                    )

                    error_code = error_data.get(
                        "error",
                        {},
                    ).get("code")

                    if error_code == "tool_use_failed":

                        retryable = True

                except Exception:

                    pass

            exc.close()

            if status in (401, 403):

                message = (
                    f"LLM authentication or authorization "
                    f"failed (HTTP {status})."
                )

            elif status == 429:

                message = (
                    "LLM provider rate limit exceeded."
                )

            else:

                message = (
                    f"LLM provider returned HTTP {status}."
                )

            raise LLMError(
                message,
                retryable=retryable,
                status_code=status,
                retry_after=retry_after,
            ) from None

        except URLError as exc:

            if isinstance(
                exc.reason,
                ssl.SSLCertVerificationError,
            ):

                raise LLMError(
                    "LLM TLS certificate verification failed. "
                    "Check the system certificate configuration."
                ) from None

            raise LLMError(
                "Unable to connect to the LLM provider.",
                retryable=True,
            ) from None

        except ssl.SSLCertVerificationError:

            raise LLMError(
                "LLM TLS certificate verification failed."
            ) from None

        except (
            TimeoutError,
            OSError,
            http.client.HTTPException,
        ):

            raise LLMError(
                "LLM network request failed or timed out.",
                retryable=True,
            ) from None

        if len(raw_data) > MAX_RESPONSE_BYTES:

            raise LLMError(
                "LLM response exceeded the permitted size."
            )

        try:

            response_data = json.loads(
                raw_data.decode("utf-8")
            )

        except (
            UnicodeError,
            json.JSONDecodeError,
        ) as exc:

            raise LLMError(
                "LLM returned an invalid JSON response.",
                retryable=True,
            ) from exc

        # Capture provider usage before assistant
        # message normalization discards metadata.

        usage_metrics = extract_token_usage(response_data)

        self.emit_telemetry(
            "llm_usage",
            http_attempt_id=http_attempt_id,
            **usage_metrics,
        )

        # Prevent repeated expensive truncated completions.

        if (
            tools
            and self.config.provider == "openai_compatible"
            and urlsplit(self.config.base_url).hostname
            == "api.groq.com"
            and self.config.model == "openai/gpt-oss-20b"
            and usage_metrics.get("finish_reason") == "length"
        ):

            raise LLMError(
                "The LLM exhausted its completion budget "
                "before finishing a navigation response. "
                "Identical automatic retries have been stopped.",
                retryable=False,
            )

        return parse_chat_response(
            response_data
        )

    # --------------------------------------------------------
    # Public chat interface with bounded retries
    # --------------------------------------------------------

    def chat(
        self,
        messages: Sequence[dict],
        tools: Sequence[dict] | None = None,
    ) -> dict:
        """
        Execute LLM requests using bounded,
        provider-aware retry behavior.

        Respect provider-requested waiting periods
        without triggering unnecessary API requests.
        """

        max_retries = self.config.max_retries

        # Groq-specific rate-limit recovery.

        is_groq = (
            self.config.provider == "openai_compatible"
            and urlsplit(self.config.base_url).hostname
            == "api.groq.com"
        )

        cumulative_wait = 0.0

        for attempt in range(
            max_retries + 1
        ):

            attempts_before = (
                self._http_attempt_sequence
            )

            try:

                return self._request_once(
                    messages,
                    tools,
                )

            except LLMError as exc:

                # --------------------------------------------
                # Validate provider retry instructions
                # --------------------------------------------

                retry_after = exc.retry_after

                if (
                    type(retry_after)
                    not in (int, float)
                    or not math.isfinite(retry_after)
                    or retry_after < 0
                ):

                    retry_after = None


                delay_limit = (
                    60.0
                    if is_groq and exc.status_code == 429
                    else MAX_RETRY_DELAY
                )

                delay = None

                retry_reason = (
                    "not_retryable"
                )

                # --------------------------------------------
                # Determine retry eligibility
                # --------------------------------------------

                if exc.retryable:

                    if attempt >= max_retries:

                        retry_reason = (
                            "retry_budget_exhausted"
                        )

                    elif (
                        retry_after is not None
                        and retry_after > delay_limit
                    ):

                        # Never shorten a provider-required
                        # waiting period to our local limit.

                        retry_reason = (
                            "provider_wait_exceeds_limit"
                        )

                    else:

                        # Use a more conservative backoff
                        # for rate limits without provider
                        # retry guidance.

                        base_delay = (
                            5.0
                            if (
                                exc.status_code == 429
                                and retry_after is None
                            )
                            else 1.0
                        )

                        delay = min(
                            delay_limit,
                            base_delay * (2 ** attempt),
                        )

                        if retry_after is not None:

                            delay = max(
                                delay,
                                retry_after,
                            )

                            retry_reason = (
                                "provider_retry_after"
                            )

                        else:

                            retry_reason = (
                                "exponential_backoff"
                            )


                # Prevent excessive cumulative retry waiting.

                if (
                    is_groq
                    and delay is not None
                    and cumulative_wait + delay > 65.0
                ):

                    delay = None

                    retry_reason = (
                        "cumulative_wait_budget_exhausted"
                    )

                # --------------------------------------------
                # Record the actual retry decision
                # --------------------------------------------

                self.emit_telemetry(
                    "llm_attempt_failed",

                    attempt=attempt + 1,

                    http_attempt_id=(
                        self._http_attempt_sequence
                        if (
                            self._http_attempt_sequence
                            > attempts_before
                        )
                        else None
                    ),

                    status_code=exc.status_code,

                    retryable=exc.retryable,

                    will_retry=(
                        delay is not None
                    ),

                    retry_after_seconds=(
                        retry_after
                    ),

                    retry_reason=retry_reason,
                )

                # --------------------------------------------
                # Stop when retrying is inappropriate
                # --------------------------------------------

                if delay is None:

                    if (
                        exc.status_code == 429
                        and retry_after is not None
                        and retry_reason in (
                            "provider_wait_exceeds_limit",
                            "cumulative_wait_budget_exhausted",
                        )
                    ):

                        raise LLMError(
                            "LLM provider rate limit exceeded. "
                            f"Please retry after "
                            f"{math.ceil(retry_after)} seconds. "
                            "Automatic retries have been stopped.",

                            retryable=False,

                            status_code=429,

                            retry_after=retry_after,

                        ) from None

                    raise

                # --------------------------------------------
                # Preserve existing retry logging
                # --------------------------------------------

                if self.on_retry is not None:

                    self.on_retry(
                        {
                            "event": "llm_retry",

                            "retry": attempt + 1,

                            "max_retries": max_retries,

                            "reason": str(exc),

                            "delay_seconds": delay,

                            "status_code": exc.status_code,

                            "retry_after_seconds": retry_after,

                            "retry_reason": retry_reason,
                        }
                    )

                # --------------------------------------------
                # Respect the selected waiting period
                # --------------------------------------------


                cumulative_wait += delay

                time.sleep(delay)

        raise LLMError(
            "LLM retry budget exhausted."
        )

# ============================================================
# Offline stubbed LLM
# ============================================================

class StubLLMClient:
    """
    Scripted LLM replacement for deterministic offline tests.

    Supports normal assistant messages, function calls,
    and simulated exceptions without network access.
    """

    def __init__(
        self,
        responses: Sequence[dict | Exception],
    ):

        self.responses = list(responses)

        self.calls = []

        self.position = 0

    def chat(
        self,
        messages: Sequence[dict],
        tools: Sequence[dict] | None = None,
    ) -> dict:

        self.calls.append(
            {
                "messages": deepcopy(
                    list(messages)
                ),
                "tools": deepcopy(
                    list(tools or [])
                ),
            }
        )

        if self.position >= len(self.responses):

            raise LLMError(
                "Stubbed LLM response sequence exhausted."
            )

        response = self.responses[
            self.position
        ]

        self.position += 1

        if isinstance(response, Exception):

            raise response

        return normalize_assistant_message(
            deepcopy(response)
        )