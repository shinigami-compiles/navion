"""Unit tests for deterministic geometry and collision calculations."""

import math
import unittest

from dataclasses import replace
from pathlib import Path

from navigation.geometry import (
    euclidean_distance,
    interpolate_point,
    route_length,
)

from navigation.scene import load_scene

from navigation.validator import (
    validate_route,
    segment_is_traversable,
)


PROJECT_ROOT = Path(__file__).resolve().parents[1]

DATASETS_DIR = PROJECT_ROOT / "datasets"


class TestGeometry(unittest.TestCase):
    """Verify geometric calculations and boundary conditions."""

    @classmethod
    def setUpClass(cls):
        cls.scene = load_scene(
            DATASETS_DIR / "case_a.json"
        )

    def test_euclidean_distance(self):
        self.assertAlmostEqual(
            euclidean_distance(
                (0.0, 0.0, 0.0),
                (3.0, 4.0, 12.0),
            ),
            13.0,
            places=6,
        )

    def test_zero_distance(self):
        self.assertAlmostEqual(
            euclidean_distance(
                (2.0, 3.0, 4.0),
                (2.0, 3.0, 4.0),
            ),
            0.0,
            places=6,
        )

    def test_distance_symmetry(self):
        point_a = (1.0, 2.0, 3.0)
        point_b = (5.0, 6.0, 7.0)

        self.assertAlmostEqual(
            euclidean_distance(point_a, point_b),
            euclidean_distance(point_b, point_a),
            places=6,
        )

    def test_interpolation_midpoint(self):
        point = interpolate_point(
            (0.0, 2.0, 4.0),
            (10.0, 6.0, 8.0),
            0.5,
        )

        self.assertEqual(
            tuple(point),
            (5.0, 4.0, 6.0),
        )

    def test_interpolation_endpoints(self):
        start = (1.0, 2.0, 3.0)
        end = (5.0, 6.0, 7.0)

        self.assertEqual(
            tuple(interpolate_point(start, end, 0.0)),
            start,
        )

        self.assertEqual(
            tuple(interpolate_point(start, end, 1.0)),
            end,
        )

    def test_route_length(self):
        waypoints = (
            (0.0, 0.0, 0.0),
            (3.0, 4.0, 0.0),
            (3.0, 4.0, 12.0),
        )

        self.assertAlmostEqual(
            route_length(waypoints),
            17.0,
            places=6,
        )

    def test_route_length_with_repeated_point(self):
        waypoints = (
            (0.0, 0.0, 0.0),
            (0.0, 0.0, 0.0),
            (3.0, 4.0, 0.0),
        )

        self.assertAlmostEqual(
            route_length(waypoints),
            5.0,
            places=6,
        )

    def test_segment_crossing_obstacle(self):
        self.assertFalse(
            segment_is_traversable(
                self.scene,
                (1.0, 5.0, 2.0),
                (9.0, 5.0, 2.0),
            )
        )

    def test_segment_inside_free_space(self):
        self.assertTrue(
            segment_is_traversable(
                self.scene,
                (1.0, 1.0, 2.0),
                (9.0, 1.0, 2.0),
            )
        )

    def test_exact_required_clearance(self):
        self.assertTrue(
            segment_is_traversable(
                self.scene,
                (1.0, 2.5, 2.0),
                (9.0, 2.5, 2.0),
            )
        )

    def test_insufficient_clearance(self):
        self.assertFalse(
            segment_is_traversable(
                self.scene,
                (1.0, 2.6, 2.0),
                (9.0, 2.6, 2.0),
            )
        )

    def test_segment_above_obstacle(self):
        self.assertTrue(
            segment_is_traversable(
                self.scene,
                (1.0, 5.0, 5.5),
                (9.0, 5.0, 5.5),
            )
        )

    def test_segment_above_altitude_limit(self):
        self.assertFalse(
            segment_is_traversable(
                self.scene,
                (1.0, 5.0, 9.5),
                (9.0, 5.0, 9.5),
            )
        )

    def test_segment_outside_scene_bounds(self):
        self.assertFalse(
            segment_is_traversable(
                self.scene,
                (-1.0, 1.0, 2.0),
                (9.0, 1.0, 2.0),
            )
        )

    def test_zero_clearance_still_rejects_collision(self):
        scene = replace(
            self.scene,
            clearance=0.0,
        )

        self.assertFalse(
            segment_is_traversable(
                scene,
                (1.0, 5.0, 2.0),
                (9.0, 5.0, 2.0),
            )
        )

    def test_exact_diagonal_obstacle_clearance(self):
        start = (1.0, 2.6, 5.4)
        goal = (9.0, 2.6, 5.4)

        scene = replace(
            self.scene,
            start=start,
            goal=goal,
        )

        result = validate_route(
            scene,
            (start, goal),
        )

        expected_clearance = math.sqrt(
            0.4 ** 2 + 0.4 ** 2
        )

        self.assertTrue(result.valid)

        self.assertAlmostEqual(
            result.min_clearance_m,
            expected_clearance,
            places=6,
        )

    def test_minimum_clearance_across_complete_route(self):
        waypoints = (
            (1.0, 5.0, 2.0),
            (3.5, 2.5, 2.0),
            (7.5, 2.5, 2.0),
            (9.0, 5.0, 2.0),
        )

        result = validate_route(
            self.scene,
            waypoints,
        )

        self.assertTrue(result.valid)

        self.assertAlmostEqual(
            result.min_clearance_m,
            0.5,
            places=6,
        )

    def test_collision_between_safe_endpoints(self):
        result = validate_route(
            self.scene,
            (
                self.scene.start,
                self.scene.goal,
            ),
        )

        self.assertFalse(result.valid)

        self.assertAlmostEqual(
            result.min_clearance_m,
            0.0,
            places=6,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)