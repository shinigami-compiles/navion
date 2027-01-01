"""Integration tests for the deterministic navigation engine."""

import unittest

from dataclasses import replace
from pathlib import Path

from navigation.scene import (
    load_scene,
    scene_to_dict,
    scene_from_dict,
    apply_constraint_updates,
)

from navigation.planner import (
    generate_routes,
    MAX_PLANNING_ATTEMPTS,
)

from navigation.validator import validate_route

from navigation.infeasibility import check_infeasibility

from navigation.route_selection import (
    rank_routes,
    select_distinct_routes,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASETS_DIR = PROJECT_ROOT / "datasets"


class TestNavigation(unittest.TestCase):
    """Verify navigation planning, validation and ranking."""

    @classmethod
    def setUpClass(cls):
        cls.scene_a = load_scene(
            DATASETS_DIR / "case_a.json"
        )

        cls.scene_b = load_scene(
            DATASETS_DIR / "case_b.json"
        )

        cls.scene_c = load_scene(
            DATASETS_DIR / "case_c.json"
        )

        # Generate reusable candidates once to avoid unnecessary
        # repeated planning during individual test cases.

        cls.candidates_a = generate_routes(
            cls.scene_a,
            "shortest",
            1,
        )

        cls.validated_a = [
            validate_route(cls.scene_a, route)
            for route in cls.candidates_a
        ]

        cls.candidates_b = generate_routes(
            cls.scene_b,
            "shortest",
            1,
        )

        cls.validated_b = [
            validate_route(cls.scene_b, route)
            for route in cls.candidates_b
        ]

    def test_all_supplied_scenes_load(self):
        self.assertEqual(self.scene_a.id, "A")
        self.assertEqual(self.scene_b.id, "B")
        self.assertEqual(self.scene_c.id, "C")

        self.assertEqual(len(self.scene_a.obstacles), 1)
        self.assertEqual(len(self.scene_b.obstacles), 2)

        self.assertEqual(self.scene_a.max_altitude, 9.0)
        self.assertEqual(self.scene_b.max_altitude, 4.0)

    def test_scene_serialization_round_trip(self):
        for scene in (
            self.scene_a,
            self.scene_b,
            self.scene_c,
        ):
            with self.subTest(scene=scene.id):
                restored = scene_from_dict(
                    scene_to_dict(scene)
                )

                self.assertEqual(scene, restored)

    def test_constraint_updates_preserve_existing_values(self):
        updated = apply_constraint_updates(
            self.scene_a,
            {
                "obstacle_case": "B",
                "max_altitude": 4.0,
            },
            DATASETS_DIR,
        )

        self.assertEqual(updated.id, "B")
        self.assertEqual(updated.max_altitude, 4.0)

        self.assertEqual(
            updated.obstacles,
            self.scene_b.obstacles,
        )

        self.assertEqual(
            updated.start,
            self.scene_a.start,
        )

        self.assertEqual(
            updated.goal,
            self.scene_a.goal,
        )

        self.assertEqual(
            updated.max_distance,
            self.scene_a.max_distance,
        )

        self.assertEqual(
            updated.clearance,
            self.scene_a.clearance,
        )

        self.assertEqual(
            updated.preference,
            self.scene_a.preference,
        )

        # The original immutable scene must remain unchanged.
        self.assertEqual(self.scene_a.id, "A")
        self.assertEqual(self.scene_a.max_altitude, 9.0)

    def test_direct_route_is_rejected(self):
        candidates = generate_routes(
            self.scene_a,
            "direct",
            1,
        )

        self.assertEqual(len(candidates), 1)

        result = validate_route(
            self.scene_a,
            candidates[0],
        )

        self.assertFalse(result.valid)

        self.assertIn(
            "obstacle_clearance",
            result.failed_checks,
        )

    def test_case_a_three_valid_distinct_routes(self):
        selected = select_distinct_routes(
            self.validated_a,
            "shortest",
        )

        self.assertEqual(len(selected), 3)

        for result in selected:
            self.assertTrue(result.valid)

            self.assertLessEqual(
                result.length_m,
                self.scene_a.max_distance + 1e-6,
            )

            self.assertGreaterEqual(
                result.min_clearance_m,
                self.scene_a.clearance - 1e-6,
            )

            self.assertEqual(
                result.waypoints[0],
                self.scene_a.start,
            )

            self.assertEqual(
                result.waypoints[-1],
                self.scene_a.goal,
            )

    def test_case_b_three_valid_distinct_routes(self):
        selected = select_distinct_routes(
            self.validated_b,
            "shortest",
        )

        self.assertEqual(len(selected), 3)

        for result in selected:
            self.assertTrue(result.valid)

            for point in result.waypoints:
                self.assertLessEqual(
                    point[2],
                    self.scene_b.max_altitude + 1e-6,
                )

            self.assertGreaterEqual(
                result.min_clearance_m,
                self.scene_b.clearance - 1e-6,
            )

    def test_shortest_route_ranking(self):
        valid_routes = [
            route
            for route in self.validated_a
            if route.valid
        ]

        self.assertGreater(len(valid_routes), 0)

        ranked = rank_routes(
            valid_routes,
            "shortest",
        )

        minimum_length = min(
            route.length_m
            for route in valid_routes
        )

        self.assertLessEqual(
            ranked[0].length_m,
            minimum_length + 0.001001,
        )

    def test_clearance_preference(self):
        clearance_scene = replace(
            self.scene_b,
            preference="clearance",
        )

        candidates = generate_routes(
            clearance_scene,
            "clearance",
            2,
        )

        validated = [
            validate_route(clearance_scene, route)
            for route in candidates
        ]

        selected = select_distinct_routes(
            validated,
            "clearance",
        )

        self.assertEqual(len(selected), 3)

        self.assertTrue(
            all(route.valid for route in selected)
        )

        highest_clearance = max(
            route.min_clearance_m
            for route in selected
        )

        self.assertGreaterEqual(
            selected[0].min_clearance_m,
            highest_clearance - 0.001001,
        )

        # The clearance-focused recommendation should improve
        # upon the minimum permitted obstacle clearance.
        self.assertGreater(
            selected[0].min_clearance_m,
            clearance_scene.clearance,
        )

    def test_duplicate_routes_are_not_counted_as_distinct(self):
        valid_routes = [
            route
            for route in self.validated_a
            if route.valid
        ]

        self.assertGreater(len(valid_routes), 0)

        route = valid_routes[0]

        selected = select_distinct_routes(
            [route, route, route],
            "shortest",
        )

        self.assertEqual(len(selected), 1)

    def test_distance_limit_violation(self):
        restricted_scene = replace(
            self.scene_a,
            max_distance=9.0,
        )

        waypoints = (
            (1.0, 5.0, 2.0),
            (3.5, 2.5, 2.0),
            (7.5, 2.5, 2.0),
            (9.0, 5.0, 2.0),
        )

        result = validate_route(
            restricted_scene,
            waypoints,
        )

        self.assertFalse(result.valid)

        self.assertIn(
            "distance",
            result.failed_checks,
        )

    def test_case_c_proven_infeasible(self):
        proof = check_infeasibility(self.scene_c)

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "WALL_SEPARATES_START_GOAL",
        )

        shortfall = proof.to_shortfall()

        self.assertEqual(
            shortfall["kind"],
            "proven",
        )

    def test_invalid_start_proven_infeasible(self):
        invalid_scene = replace(
            self.scene_a,
            start=(5.0, 5.0, 2.0),
        )

        proof = check_infeasibility(
            invalid_scene
        )

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "START_OR_GOAL_INVALID",
        )

    def test_impossible_distance_proven_infeasible(self):
        restricted_scene = replace(
            self.scene_a,
            max_distance=7.0,
        )

        proof = check_infeasibility(
            restricted_scene
        )

        self.assertIsNotNone(proof)

        self.assertEqual(
            proof.code,
            "DISTANCE_LIMIT",
        )

    def test_feasible_scenes_are_not_declared_infeasible(self):
        self.assertIsNone(
            check_infeasibility(self.scene_a)
        )

        self.assertIsNone(
            check_infeasibility(self.scene_b)
        )

    def test_planner_is_deterministic(self):
        repeated = generate_routes(
            self.scene_a,
            "shortest",
            1,
        )

        self.assertEqual(
            self.candidates_a,
            repeated,
        )

    def test_required_attempt_limit(self):
        self.assertEqual(
            MAX_PLANNING_ATTEMPTS,
            12,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)