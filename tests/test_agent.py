"""Offline integration tests for the complete navigation agent."""

import json
import tempfile
import unittest

from pathlib import Path

from agent.llm_client import StubLLMClient

from agent.session import load_session

from navigation.scene import load_scene

from run import (
    main,
    load_result_validator,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASETS_DIR = PROJECT_ROOT / "datasets"

CASE_A = DATASETS_DIR / "case_a.json"
CASE_B = DATASETS_DIR / "case_b.json"
CASE_C = DATASETS_DIR / "case_c.json"

DEFAULT_REQUEST = (
    "Find three routes and recommend the shortest."
)


def scripted_client(*calls):
    """Create a deterministic LLM using scripted tool calls."""

    responses = []

    for index, (name, arguments) in enumerate(
        calls,
        start=1,
    ):
        responses.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"call_{index}",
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
        )

    return StubLLMClient(responses)


class TestAgent(unittest.TestCase):
    """Verify the complete CLI and LLM-driven workflow."""

    @classmethod
    def setUpClass(cls):
        cls.validator = load_result_validator()

    def setUp(self):
        self.temp_directory = (
            tempfile.TemporaryDirectory()
        )

        self.root = Path(
            self.temp_directory.name
        )

        self.output_path = (
            self.root / "result.json"
        )

        self.session_path = (
            self.root / "session.json"
        )

        self.log_path = (
            self.root / "execution.jsonl"
        )

    def tearDown(self):
        self.temp_directory.cleanup()

    def execute_request(
        self,
        scene_path,
        request,
        client,
        session_path=None,
        generator=None,
    ):
        """Execute the real CLI with an injected LLM client."""

        arguments = [
            "--scene",
            str(scene_path),
            "--request",
            request,
            "--out",
            str(self.output_path),
        ]

        if session_path is not None:
            arguments.extend(
                [
                    "--session",
                    str(session_path),
                ]
            )

        exit_code = main(
            arguments,
            llm_client=client,
            generator=generator,
            log_path=self.log_path,
        )

        self.assertEqual(exit_code, 0)

        self.assertTrue(
            self.output_path.is_file()
        )

        with self.output_path.open(
            "r",
            encoding="utf-8",
        ) as file:
            result = json.load(file)

        # Every result must satisfy the original assignment schema.
        self.validator.validate(result)

        self.assertEqual(
            result["request"],
            request,
        )

        self.assertEqual(
            result["max_attempts"],
            12,
        )

        self.assertLessEqual(
            result["attempts"],
            12,
        )

        return result

    def read_logs(self):
        """Read execution events from the JSONL log."""

        self.assertTrue(
            self.log_path.is_file()
        )

        with self.log_path.open(
            "r",
            encoding="utf-8",
        ) as file:
            return [
                json.loads(line)
                for line in file
                if line.strip()
            ]

    def assert_successful_result(self, result):
        """Verify a complete successful navigation result."""

        self.assertEqual(
            result["status"],
            "ok",
        )

        self.assertEqual(
            len(result["routes"]),
            3,
        )

        route_ids = [
            route["id"]
            for route in result["routes"]
        ]

        self.assertEqual(
            len(set(route_ids)),
            3,
        )

        self.assertIn(
            result["recommended_route_id"],
            route_ids,
        )

        for route in result["routes"]:
            validation = route["validation"]

            self.assertEqual(
                validation["status"],
                "valid",
            )

            self.assertTrue(
                all(
                    validation["checks"].values()
                )
            )

    def test_successful_navigation_request(self):
        client = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        result = self.execute_request(
            CASE_A,
            DEFAULT_REQUEST,
            client,
        )

        self.assert_successful_result(result)

        self.assertEqual(
            result["scene_id"],
            "A",
        )

        self.assertEqual(
            result["preference"],
            "shortest",
        )

        self.assertEqual(
            result["attempts"],
            1,
        )

    def test_invalid_route_then_successful_replanning(self):
        client = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "generate_routes",
                {"strategy": "direct"},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        result = self.execute_request(
            CASE_A,
            DEFAULT_REQUEST,
            client,
        )

        self.assert_successful_result(result)

        self.assertEqual(
            result["attempts"],
            2,
        )

        rejected_routes = result.get(
            "rejected_routes",
            [],
        )

        self.assertGreater(
            len(rejected_routes),
            0,
        )

        self.assertTrue(
            any(
                "obstacle_clearance"
                in route["failed_checks"]
                for route in rejected_routes
            )
        )

    def test_proven_infeasibility(self):
        client = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        result = self.execute_request(
            CASE_C,
            DEFAULT_REQUEST,
            client,
        )

        self.assertEqual(
            result["status"],
            "infeasible",
        )

        self.assertEqual(
            result["routes"],
            [],
        )

        self.assertIsNone(
            result["recommended_route_id"]
        )

        self.assertEqual(
            result["attempts"],
            0,
        )

        self.assertEqual(
            result["shortfall"]["kind"],
            "proven",
        )

        self.assertEqual(
            result["shortfall"]["code"],
            "WALL_SEPARATES_START_GOAL",
        )

    def test_malformed_input(self):
        malformed_file = (
            self.root / "malformed_scene.json"
        )

        malformed_file.write_text(
            '{"invalid_json": ',
            encoding="utf-8",
        )

        client = scripted_client()

        result = self.execute_request(
            malformed_file,
            DEFAULT_REQUEST,
            client,
        )

        self.assertEqual(
            result["status"],
            "error",
        )

        self.assertEqual(
            result["error"]["code"],
            "MALFORMED_INPUT",
        )

        self.assertEqual(
            result["routes"],
            [],
        )

        self.assertEqual(
            result["attempts"],
            0,
        )

        self.assertEqual(
            len(client.calls),
            0,
        )

    def test_simulated_tool_failure(self):
        invocations = []

        def failing_generator(*args, **kwargs):
            invocations.append(1)

            raise RuntimeError(
                "Simulated planner failure."
            )

        client = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
        )

        result = self.execute_request(
            CASE_A,
            DEFAULT_REQUEST,
            client,
            generator=failing_generator,
        )

        self.assertEqual(
            result["status"],
            "error",
        )

        self.assertEqual(
            result["error"]["code"],
            "TOOL_FAILURE",
        )

        self.assertEqual(
            result["routes"],
            [],
        )

        # Initial invocation plus three retries.
        self.assertEqual(
            len(invocations),
            4,
        )

        self.assertEqual(
            result["attempts"],
            4,
        )

    def test_search_budget_exhaustion(self):
        invocations = []

        def empty_generator(*args, **kwargs):
            invocations.append(1)

            return []

        calls = [
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
        ]

        for _ in range(12):
            calls.append(
                (
                    "generate_routes",
                    {"strategy": "shortest"},
                )
            )

        calls.append(
            (
                "finalize_result",
                {},
            )
        )

        client = scripted_client(*calls)

        result = self.execute_request(
            CASE_A,
            DEFAULT_REQUEST,
            client,
            generator=empty_generator,
        )

        self.assertEqual(
            result["status"],
            "not_found",
        )

        self.assertEqual(
            result["attempts"],
            12,
        )

        self.assertEqual(
            len(invocations),
            12,
        )

        self.assertEqual(
            result["routes"],
            [],
        )

        self.assertEqual(
            result["shortfall"]["kind"],
            "budget_exhausted",
        )

        self.assertEqual(
            result["shortfall"]["code"],
            "SEARCH_BUDGET_EXHAUSTED",
        )

    def test_session_and_constraint_updates(self):
        # First request: Case A.

        client_a = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        result_a = self.execute_request(
            CASE_A,
            DEFAULT_REQUEST,
            client_a,
            session_path=self.session_path,
        )

        self.assert_successful_result(
            result_a
        )

        self.assertTrue(
            self.session_path.is_file()
        )

        # Second request: change obstacles and altitude.

        request_b = (
            "Switch to obstacle case B, "
            "set maximum altitude to 4 meters, "
            "and recommend the shortest route."
        )

        client_b = scripted_client(
            (
                "update_constraints",
                {
                    "updates": {
                        "obstacle_case": "B",
                        "max_altitude": 4.0,
                    }
                },
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        result_b = self.execute_request(
            CASE_A,
            request_b,
            client_b,
            session_path=self.session_path,
        )

        self.assert_successful_result(
            result_b
        )

        self.assertEqual(
            result_b["scene_id"],
            "B",
        )

        constraints = result_b[
            "constraints_applied"
        ]

        self.assertEqual(
            constraints["max_altitude"],
            4.0,
        )

        self.assertEqual(
            constraints["max_distance"],
            30.0,
        )

        self.assertEqual(
            constraints["clearance"],
            0.5,
        )

        self.assertEqual(
            len(constraints["obstacle_ids"]),
            2,
        )

        # Third request: change only the route preference.

        request_clearance = (
            "Keep the current constraints and "
            "recommend maximum obstacle clearance."
        )

        client_clearance = scripted_client(
            (
                "update_constraints",
                {
                    "updates": {
                        "preference": "clearance",
                    }
                },
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "generate_routes",
                {"strategy": "clearance"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        result_clearance = self.execute_request(
            CASE_A,
            request_clearance,
            client_clearance,
            session_path=self.session_path,
        )

        self.assert_successful_result(
            result_clearance
        )

        self.assertEqual(
            result_clearance["scene_id"],
            "B",
        )

        self.assertEqual(
            result_clearance["preference"],
            "clearance",
        )

        self.assertEqual(
            result_clearance["constraints_applied"],
            result_b["constraints_applied"],
        )

        # Verify the persisted session itself.

        restored = load_session(
            self.session_path,
            load_scene(CASE_A),
        )

        self.assertEqual(
            restored.scene.id,
            "B",
        )

        self.assertEqual(
            restored.scene.max_altitude,
            4.0,
        )

        self.assertEqual(
            restored.scene.preference,
            "clearance",
        )

        self.assertEqual(
            len(restored.scene.obstacles),
            2,
        )

        self.assertEqual(
            len(restored.history),
            3,
        )

    def test_execution_logging(self):
        client = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        self.execute_request(
            CASE_C,
            DEFAULT_REQUEST,
            client,
        )

        events = self.read_logs()

        self.assertGreater(
            len(events),
            0,
        )

        for event in events:
            self.assertIn(
                "timestamp",
                event,
            )

            self.assertIn(
                "run_id",
                event,
            )

        final_event = events[-1]

        self.assertEqual(
            final_event["event"],
            "cli_result_written",
        )

        self.assertEqual(
            final_event["status"],
            "infeasible",
        )

        self.assertTrue(
            final_event["schema_validated"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)