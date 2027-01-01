"""Security tests for session and execution storage paths."""

import json
import unittest

from pathlib import Path
from tempfile import TemporaryDirectory

from web.service import (
    NavigationService,
    ServiceError,
)

from unittest.mock import patch

from copy import deepcopy

from agent.llm_client import (
    StubLLMClient,
    LLMError,
)

from agent.session import (
    load_session,
    SessionError,
)

from navigation.scene import scene_from_dict

class TestStorageSecurity(unittest.TestCase):

    def setUp(self):

        self.temporary_directory = TemporaryDirectory()

        self.addCleanup(
            self.temporary_directory.cleanup
        )

        self.root = Path(
            self.temporary_directory.name
        ).resolve()

        self.service = NavigationService(
            storage_root=self.root / "sessions"
        )

        self.outside = self.root / "outside"

        self.outside.mkdir()

    def _create_link(
        self,
        link,
        target,
        directory=False,
    ):

        try:

            link.symlink_to(
                target,
                target_is_directory=directory,
            )

        except (
            OSError,
            NotImplementedError,
        ):

            self.skipTest(
                "Symbolic link creation is unavailable "
                "in this environment."
            )

    def test_normal_storage_access(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        self.assertEqual(
            self.service.get_session(session_id),
            session,
        )

        execution = self._offline_execution(
            session_id
        )

        self.assertEqual(
            execution["result"]["status"],
            "ok",
        )

        self.assertEqual(
            self.service.get_run(
                session_id,
                execution["run_id"],
            ),
            execution,
        )

        self.assertGreater(
            execution["event_count"],
            0,
        )

        with self.assertRaises(ServiceError) as context:
            self.service._require_storage_path(
                self.outside
            )

        self.assertEqual(
            context.exception.code,
            "UNSAFE_STORAGE_PATH",
        )

    def test_redirected_session_directory(self):

        session_id = "b" * 32

        (self.outside / "state.json").write_text(
            "{}",
            encoding="utf-8",
        )

        self._create_link(
            self.service.sessions_dir / session_id,
            self.outside,
            directory=True,
        )

        with self.assertRaises(ServiceError) as context:

            self.service.get_session(
                session_id
            )

        self.assertEqual(
            context.exception.code,
            "UNSAFE_STORAGE_PATH",
        )

    def test_redirected_session_and_log_files(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        session_dir = (
            self.service.sessions_dir / session_id
        )

        external_file = (
            self.outside / "external.json"
        )

        external_file.write_text(
            "{}",
            encoding="utf-8",
        )

        metadata = session_dir / "metadata.json"

        backup = session_dir / "metadata_backup.json"

        metadata.rename(backup)

        self._create_link(
            metadata,
            external_file,
        )

        with self.assertRaises(ServiceError) as context:

            self.service.get_session(
                session_id
            )

        self.assertEqual(
            context.exception.code,
            "UNSAFE_STORAGE_PATH",
        )

        metadata.unlink()

        backup.rename(metadata)

        run_id = "c" * 32

        run_dir = (
            session_dir / "runs" / run_id
        )

        run_dir.mkdir()

        (run_dir / "record.json").write_text(
            "{}",
            encoding="utf-8",
        )

        self._create_link(
            run_dir / "events.jsonl",
            external_file,
        )

        with self.assertRaises(ServiceError) as context:

            self.service.get_run(
                session_id,
                run_id,
            )

        self.assertEqual(
            context.exception.code,
            "UNSAFE_STORAGE_PATH",
        )


    def test_session_metadata_integrity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        metadata_path = (
            self.service.sessions_dir
            / session_id
            / "metadata.json"
        )

        original = json.loads(
            metadata_path.read_text(
                encoding="utf-8"
            )
        )

        invalid_updates = [

            {"session_id": "f" * 32},

            {"dataset_id": "unknown_dataset"},

            {"created_at": "invalid_timestamp"},
        ]

        for updates in invalid_updates:

            with self.subTest(updates=updates):

                metadata_path.write_text(
                    json.dumps(
                        {
                            **original,
                            **updates,
                        }
                    ),
                    encoding="utf-8",
                )

                with self.assertRaises(ServiceError) as context:

                    self.service.get_session(
                        session_id
                    )

                self.assertEqual(
                    context.exception.code,
                    "STORED_DATA_INVALID",
                )

                with patch.object(
                    self.service,
                    "_execute_request",
                ) as execute_mock:

                    with self.assertRaises(ServiceError):

                        self.service.execute(
                            session_id,
                            "Find valid routes.",
                        )

                    execute_mock.assert_not_called()

        metadata_path.write_text(
            json.dumps(original),
            encoding="utf-8",
        )

        self.assertEqual(
            self.service.get_session(session_id),
            session,
        )

    def test_latest_execution_integrity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        session_dir = (
            self.service.sessions_dir / session_id
        )

        latest_path = (
            session_dir / "latest.json"
        )

        invalid_identifiers = [

            "../outside",

            "b" * 32,

            None,
        ]

        for run_id in invalid_identifiers:

            with self.subTest(run_id=run_id):

                latest_path.write_text(
                    json.dumps(
                        {"run_id": run_id}
                    ),
                    encoding="utf-8",
                )

                with self.assertRaises(ServiceError) as context:

                    self.service.get_session(
                        session_id
                    )

                self.assertEqual(
                    context.exception.code,
                    "STORED_DATA_INVALID",
                )

        latest_path.unlink()

        self.assertIsNone(
            self.service.get_session(
                session_id
            )["latest_run_id"]
        )

    def test_corrupted_session_state(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        state_path = (
            self.service.sessions_dir
            / session_id
            / "state.json"
        )

        original = state_path.read_text(
            encoding="utf-8"
        )

        corrupted_states = [

            '{"scene":',

            '{"scene":NaN}',

            '{"scene":1e999}',

            '{"scene":{},"scene":{}}',

            '{}',
        ]

        for index, content in enumerate(corrupted_states):

            with self.subTest(case=index):

                state_path.write_text(
                    content,
                    encoding="utf-8",
                )

                with self.assertRaises(ServiceError) as context:

                    self.service.get_session(
                        session_id
                    )

                self.assertEqual(
                    context.exception.code,
                    "STORED_DATA_INVALID",
                )

        state_path.write_text(
            original,
            encoding="utf-8",
        )

        self.assertEqual(
            self.service.get_session(session_id),
            session,
        )


    def _offline_execution(
        self,
        session_id,
        updates=None,
        fail=False,
    ):

        def call(index, name, arguments):
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"offline_{index}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(
                                arguments
                            ),
                        },
                    }
                ],
            }

        responses = [
            call(
                1,
                "update_constraints",
                {
                    "updates": updates or {},
                },
            )
        ]

        if fail:
            responses.append(
                LLMError(
                    "Simulated provider failure."
                )
            )

        else:
            responses.append(
                call(
                    2,
                    "generate_routes",
                    {
                        "strategy": "shortest",
                    },
                )
            )

        return self.service.execute(
            session_id,
            "Find three valid routes.",
            llm_client=StubLLMClient(responses),
        )


    def test_execution_record_integrity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        execution = self._offline_execution(
            session_id
        )

        run_id = execution["run_id"]

        run_dir = self.service.get_run_directory(
            session_id,
            run_id,
        )

        record_path = run_dir / "record.json"
        result_path = run_dir / "result.json"

        record = json.loads(
            record_path.read_text(encoding="utf-8")
        )

        result = json.loads(
            result_path.read_text(encoding="utf-8")
        )

        def assert_rejected():
            with self.assertRaises(ServiceError) as context:
                self.service.get_run(
                    session_id,
                    run_id,
                )

            self.assertEqual(
                context.exception.code,
                "STORED_DATA_INVALID",
            )

        for field, value in (
            ("session_id", "f" * 32),
            ("run_id", "f" * 32),
            ("duration_seconds", -1),
            ("duration_seconds", True),
            ("scene_matches_result", False),
        ):

            with self.subTest(field=field, value=value):

                modified = deepcopy(record)
                modified[field] = value

                record_path.write_text(
                    json.dumps(modified),
                    encoding="utf-8",
                )

                assert_rejected()

        record_path.write_text(
            json.dumps(record),
            encoding="utf-8",
        )

        modified_result = deepcopy(result)

        modified_result["routes"][0]["length_m"] += 1

        result_path.write_text(
            json.dumps(modified_result),
            encoding="utf-8",
        )

        assert_rejected()

        modified_record = deepcopy(record)
        modified_record["result"] = modified_result

        record_path.write_text(
            json.dumps(modified_record),
            encoding="utf-8",
        )

        assert_rejected()

        record_path.write_text(
            json.dumps(record),
            encoding="utf-8",
        )

        result_path.write_text(
            json.dumps(result),
            encoding="utf-8",
        )

        self.assertEqual(
            self.service.get_run(
                session_id,
                run_id,
            ),
            execution,
        )


    def test_historical_and_failed_execution_integrity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        first = self._offline_execution(
            session_id
        )

        self.assertEqual(
            first["result"]["status"],
            "ok",
        )

        failed = self._offline_execution(
            session_id,
            updates={"max_distance": 100},
            fail=True,
        )

        self.assertEqual(
            failed["result"]["status"],
            "error",
        )

        self.assertFalse(
            failed["scene_matches_result"]
        )

        recovered = self._offline_execution(
            session_id,
            updates={"max_distance": 100},
        )

        self.assertEqual(
            recovered["result"]["status"],
            "ok",
        )

        self.assertEqual(
            self.service.get_run(
                session_id,
                first["run_id"],
            ),
            first,
        )

        self.assertEqual(
            self.service.get_run(
                session_id,
                failed["run_id"],
            ),
            failed,
        )


    def test_strict_persistent_session_loading(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        scene = scene_from_dict(
            session["scene"]
        )

        state_path = (
            self.service.get_session_directory(
                session_id
            ) / "state.json"
        )

        original = state_path.read_text(
            encoding="utf-8"
        )

        for invalid_json in (
            '{"scene": NaN}',
            '{"scene": {}, "scene": {}}',
            '{"scene": 1e999}',
        ):

            with self.subTest(data=invalid_json):

                state_path.write_text(
                    invalid_json,
                    encoding="utf-8",
                )

                with self.assertRaises(SessionError):
                    load_session(
                        state_path,
                        scene,
                    )

        state_path.write_text(
            original,
            encoding="utf-8",
        )

        restored = load_session(
            state_path,
            scene,
        )

        self.assertEqual(
            restored.scene,
            scene,
        )


    def test_malformed_execution_logs(self):

        log_path = (
            self.service.sessions_dir
            / "test_events.jsonl"
        )

        invalid_logs = (
            "invalid JSON",
            "[]",
            "{}",
            '{"event": "test", "event": "duplicate"}',
            '{"event": NaN}',
            '{"event": 1e999}',
        )

        for content in invalid_logs:

            with self.subTest(content=content):

                log_path.write_text(
                    content + "\n",
                    encoding="utf-8",
                )

                with self.assertRaises(
                    ServiceError
                ) as context:

                    self.service.read_execution_events(
                        log_path
                    )

                self.assertEqual(
                    context.exception.code,
                    "STORED_DATA_INVALID",
                )


    def test_execution_log_resource_limits(self):

        log_path = (
            self.service.sessions_dir
            / "test_limits.jsonl"
        )

        event = {
            "event": "test",
            "run_id": "a" * 32,
            "timestamp": "2026-01-01T00:00:00+00:00",
        }

        line = json.dumps(event) + "\n"

        log_path.write_text(
            line * 3,
            encoding="utf-8",
        )

        limits = (
            (
                "MAX_EXECUTION_LOG_BYTES",
                32,
            ),
            (
                "MAX_EXECUTION_EVENT_BYTES",
                32,
            ),
            (
                "MAX_EXECUTION_EVENTS",
                2,
            ),
        )

        for constant, limit in limits:

            with self.subTest(constant=constant):

                with patch(
                    f"web.service.{constant}",
                    limit,
                ):

                    with self.assertRaises(
                        ServiceError
                    ) as context:

                        self.service.read_execution_events(
                            log_path
                        )

                    self.assertEqual(
                        context.exception.code,
                        "STORED_DATA_INVALID",
                    )

        self.assertEqual(
            len(
                self.service.read_execution_events(
                    log_path
                )
            ),
            3,
        )


    def test_execution_log_integrity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        execution = self._offline_execution(
            session_id
        )

        run_id = execution["run_id"]

        run_dir = self.service.get_run_directory(
            session_id,
            run_id,
        )

        log_path = run_dir / "events.jsonl"

        original = log_path.read_text(
            encoding="utf-8"
        )

        events = [
            json.loads(line)
            for line in original.splitlines()
            if line.strip()
        ]

        def assert_rejected():

            with self.assertRaises(
                ServiceError
            ) as context:

                self.service.get_run(
                    session_id,
                    run_id,
                )

            self.assertEqual(
                context.exception.code,
                "STORED_DATA_INVALID",
            )

        corrupted_logs = []

        missing_completion = deepcopy(events)
        missing_completion.pop()

        corrupted_logs.append(
            missing_completion
        )

        wrong_status = deepcopy(events)
        wrong_status[-1]["status"] = "error"

        corrupted_logs.append(
            wrong_status
        )

        wrong_count = deepcopy(events)
        wrong_count[-1]["route_count"] = 999

        corrupted_logs.append(
            wrong_count
        )

        mixed_runs = deepcopy(events)
        mixed_runs[-1]["run_id"] = "f" * 32

        corrupted_logs.append(
            mixed_runs
        )

        invalid_timestamp = deepcopy(events)
        invalid_timestamp[0]["timestamp"] = "invalid"

        corrupted_logs.append(
            invalid_timestamp
        )

        for index, modified in enumerate(
            corrupted_logs
        ):

            with self.subTest(case=index):

                log_path.write_text(
                    "\n".join(
                        json.dumps(event)
                        for event in modified
                    ) + "\n",
                    encoding="utf-8",
                )

                assert_rejected()

        log_path.unlink()

        assert_rejected()

        log_path.write_text(
            original,
            encoding="utf-8",
        )

        self.assertEqual(
            self.service.get_run(
                session_id,
                run_id,
            ),
            execution,
        )


    def test_persistent_json_size_limits(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        scene = scene_from_dict(
            session["scene"]
        )

        state_path = (
            self.service.get_session_directory(
                session_id
            ) / "state.json"
        )

        with patch(
            "web.service.MAX_PERSISTED_JSON_BYTES",
            16,
        ):

            with self.assertRaises(
                ServiceError
            ) as context:

                self.service.get_session(
                    session_id
                )

            self.assertEqual(
                context.exception.code,
                "STORED_DATA_INVALID",
            )

        with patch(
            "agent.session.MAX_PERSISTED_JSON_BYTES",
            16,
        ):

            with self.assertRaises(SessionError):

                load_session(
                    state_path,
                    scene,
                )

        self.assertEqual(
            self.service.get_session(session_id),
            session,
        )


    def test_stored_session_capacity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        with patch(
            "web.service.MAX_STORED_SESSIONS",
            1,
        ):

            with self.assertRaises(
                ServiceError
            ) as context:

                self.service.create_session(
                    dataset_id="case_a"
                )

            self.assertEqual(
                context.exception.code,
                "STORAGE_LIMIT_REACHED",
            )

            self.assertEqual(
                context.exception.status_code,
                507,
            )

        self.assertEqual(
            self.service.get_session(session_id),
            session,
        )


    def test_execution_storage_capacity(self):

        session = self.service.create_session(
            dataset_id="case_a"
        )

        session_id = session["session_id"]

        session_dir = (
            self.service.get_session_directory(
                session_id
            )
        )

        incomplete_run = (
            session_dir / "runs" / ("a" * 32)
        )

        incomplete_run.mkdir()

        limits = (
            (
                "MAX_STORED_RUNS_PER_SESSION",
                1,
            ),
            (
                "MAX_SESSION_STORAGE_BYTES",
                1,
            ),
            (
                "MAX_STORAGE_ENTRIES",
                1,
            ),
        )

        for constant, limit in limits:

            with self.subTest(constant=constant):

                with patch(
                    f"web.service.{constant}",
                    limit,
                ):

                    with patch.object(
                        self.service,
                        "_execute_request",
                    ) as execute_mock:

                        with self.assertRaises(
                            ServiceError
                        ) as context:

                            self.service.execute(
                                session_id,
                                "Find three valid routes.",
                            )

                        self.assertEqual(
                            context.exception.code,
                            "STORAGE_LIMIT_REACHED",
                        )

                        execute_mock.assert_not_called()

        self.assertTrue(
            incomplete_run.is_dir()
        )

        self.assertEqual(
            self.service.get_session(session_id),
            session,
        )
        

if __name__ == "__main__":
    unittest.main()