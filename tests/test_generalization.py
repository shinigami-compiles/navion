"""Generalization tests using scenes outside the public datasets."""

import json
import tempfile
import unittest

from dataclasses import replace
from pathlib import Path

from navigation.scene import (
    scene_from_dict,
    apply_constraint_updates,
)

from navigation.planner import generate_routes
from navigation.validator import validate_route
from navigation.infeasibility import check_infeasibility
from navigation.route_selection import select_distinct_routes

from test_agent import scripted_client

from run import main, load_result_validator


PROJECT_ROOT = Path(__file__).resolve().parents[1]


CUSTOM_SCENE = {
    "id": "custom_01",
    "bounds": {
        "min": [0, 0, 0],
        "max": [16, 14, 10]
    },
    "start": [2, 7, 3],
    "goal": [14, 7, 3],
    "max_altitude": 7,
    "max_distance": 35,
    "clearance": 0.6,
    "obstacles": [
        {
            "id": "Obstacle_1",
            "min": [6, 5, 0],
            "max": [9, 9, 6]
        },
        {
            "id": "Obstacle_2",
            "min": [10, 0, 0],
            "max": [12, 4, 8]
        }
    ],
    "preference": "shortest"
}


class TestGeneralization(unittest.TestCase):
    """Verify navigation independently of the public cases."""

    @classmethod
    def setUpClass(cls):

        cls.scene = scene_from_dict(CUSTOM_SCENE)

    def test_unseen_scene_three_distinct_routes(self):

        candidates = generate_routes(
            self.scene,
            "shortest",
            1,
        )

        validated = [
            validate_route(self.scene, route)
            for route in candidates
        ]

        selected = select_distinct_routes(
            validated,
            "shortest",
        )

        self.assertEqual(len(selected), 3)

        for result in selected:

            self.assertTrue(result.valid)

            self.assertEqual(
                result.waypoints[0],
                self.scene.start,
            )

            self.assertEqual(
                result.waypoints[-1],
                self.scene.goal,
            )

    def test_obstacle_free_environment(self):

        scene = replace(
            self.scene,
            obstacles=(),
        )

        candidates = generate_routes(
            scene,
            "shortest",
            1,
        )

        validated = [
            validate_route(scene, route)
            for route in candidates
        ]

        self.assertTrue(
            any(result.valid for result in validated)
        )

        direct = validate_route(
            scene,
            (scene.start, scene.goal),
        )

        self.assertTrue(direct.valid)

        self.assertAlmostEqual(
            direct.length_m,
            12.0,
            places=6,
        )

    def test_three_dimensional_vertical_route(self):

        waypoints = (
            (2.0, 7.0, 3.0),
            (2.0, 7.0, 6.6),
            (14.0, 7.0, 6.6),
            (14.0, 7.0, 3.0),
        )

        result = validate_route(
            self.scene,
            waypoints,
        )

        self.assertTrue(result.valid)

        self.assertAlmostEqual(
            result.length_m,
            19.2,
            places=6,
        )

        self.assertAlmostEqual(
            result.min_clearance_m,
            0.6,
            places=6,
        )

    def test_unseen_separating_wall(self):

        data = {
            **CUSTOM_SCENE,
            "id": "custom_wall",
            "obstacles": [
                {
                    "id": "CustomWall",
                    "min": [7, 0, 0],
                    "max": [8, 14, 10]
                }
            ]
        }

        scene = scene_from_dict(data)

        proof = check_infeasibility(scene)

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "WALL_SEPARATES_START_GOAL",
        )

    def test_goal_inside_obstacle(self):

        scene = replace(
            self.scene,
            goal=(7.0, 7.0, 3.0),
        )

        proof = check_infeasibility(scene)

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "START_OR_GOAL_INVALID",
        )

    def test_impossible_altitude_restriction(self):

        scene = replace(
            self.scene,
            max_altitude=2.0,
        )

        proof = check_infeasibility(scene)

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "START_OR_GOAL_INVALID",
        )

    def test_impossible_distance_restriction(self):

        scene = replace(
            self.scene,
            max_distance=11.0,
        )

        proof = check_infeasibility(scene)

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "DISTANCE_LIMIT",
        )

    def test_clearance_boundary_precision(self):

        valid_waypoints = (
            (2.0, 7.0, 3.0),
            (2.0, 9.6, 3.0),
            (14.0, 9.6, 3.0),
            (14.0, 7.0, 3.0),
        )

        invalid_waypoints = (
            (2.0, 7.0, 3.0),
            (2.0, 9.5, 3.0),
            (14.0, 9.5, 3.0),
            (14.0, 7.0, 3.0),
        )

        valid = validate_route(
            self.scene,
            valid_waypoints,
        )

        invalid = validate_route(
            self.scene,
            invalid_waypoints,
        )

        self.assertTrue(valid.valid)

        self.assertFalse(invalid.valid)

        self.assertAlmostEqual(
            valid.min_clearance_m,
            0.6,
            places=6,
        )

        self.assertIn(
            "obstacle_clearance",
            invalid.failed_checks,
        )

    def test_dynamic_endpoint_changes(self):

        updated = apply_constraint_updates(
            self.scene,
            {
                "start": [2.0, 8.0, 3.0],
                "goal": [14.0, 8.0, 3.0],
                "max_distance": 32.0,
            },
            PROJECT_ROOT / "datasets",
        )

        self.assertEqual(
            updated.start,
            (2.0, 8.0, 3.0),
        )

        self.assertEqual(
            updated.goal,
            (14.0, 8.0, 3.0),
        )

        self.assertEqual(
            updated.max_distance,
            32.0,
        )

        self.assertEqual(
            updated.obstacles,
            self.scene.obstacles,
        )

        self.assertEqual(
            updated.clearance,
            self.scene.clearance,
        )

        self.assertEqual(
            updated.max_altitude,
            self.scene.max_altitude,
        )

        candidates = generate_routes(
            updated,
            "shortest",
            1,
        )

        validated = [
            validate_route(updated, route)
            for route in candidates
        ]

        self.assertTrue(
            any(result.valid for result in validated)
        )

    def test_complete_agent_on_unseen_scene(self):

        with tempfile.TemporaryDirectory() as folder:

            root = Path(folder)

            scene_path = root / "custom_scene.json"
            result_path = root / "custom_result.json"
            log_path = root / "custom_log.jsonl"

            scene_path.write_text(
                json.dumps(CUSTOM_SCENE),
                encoding="utf-8",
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
                (
                    "rank_routes",
                    {},
                ),
                (
                    "finalize_result",
                    {},
                ),
            )

            exit_code = main(
                [
                    "--scene",
                    str(scene_path),
                    "--request",
                    "Navigate to the destination using "
                    "three distinct feasible routes and "
                    "recommend the shortest.",
                    "--out",
                    str(result_path),
                ],
                llm_client=client,
                log_path=log_path,
            )

            self.assertEqual(exit_code, 0)

            result = json.loads(
                result_path.read_text(
                    encoding="utf-8"
                )
            )

            load_result_validator().validate(result)

            self.assertEqual(
                result["scene_id"],
                "custom_01",
            )

            self.assertEqual(result["status"], "ok")

            self.assertEqual(len(result["routes"]), 3)

            self.assertEqual(
                result["constraints_applied"]["start"],
                [2.0, 7.0, 3.0],
            )

            self.assertEqual(
                result["constraints_applied"]["goal"],
                [14.0, 7.0, 3.0],
            )

            for route in result["routes"]:

                self.assertEqual(
                    route["validation"]["status"],
                    "valid",
                )

                self.assertTrue(
                    all(
                        route["validation"]["checks"].values()
                    )
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)