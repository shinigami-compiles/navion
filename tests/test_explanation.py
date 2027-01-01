
"""
Automated regression tests for NAVION's evidence-grounded
navigation explanation engine.

These tests verify explanation accuracy, route comparisons,
constraint margins, session awareness, planning evidence,
result statuses, fallback behavior, and state preservation.

No external LLM calls or API credentials are required.
"""

import unittest

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

from agent.explanation import build_evidence_explanation
from agent.tools import build_explanation


# ============================================================
# Test utilities
# ============================================================

def create_route(
    route_id,
    length,
    clearance,
    waypoints,
):
    """Create a representative serialized route fixture."""

    return {
        "id": route_id,
        "length_m": length,
        "min_clearance_m": clearance,
        "waypoints": waypoints,
    }


def create_task(
    preference="shortest",
    attempts=1,
    obstacles=True,
):
    """Create a lightweight task fixture."""

    scene = SimpleNamespace(
        id="vertical_bypass",

        start=(2, 7, 1.5),

        goal=(18, 7, 1.5),

        bounds=SimpleNamespace(
            minimum=(0, 0, 0),
            maximum=(20, 14, 8),
        ),

        obstacles=[
            SimpleNamespace(
                id="Low_partition"
            )
        ] if obstacles else [],

        preference=preference,

        max_altitude=5,

        max_distance=35,

        clearance=0.5,
    )

    return SimpleNamespace(
        scene=scene,

        prior_history=[],

        attempts=attempts,

        remaining_attempts=12 - attempts,

        attempt_history=[
            {
                "attempt": 1,
                "strategy": preference,
                "generated": 3,
                "valid": 3,
                "rejected": 0,
            }
        ],

        rejected_routes=[],

        proof=None,
    )


def create_routes():
    """Return representative ranked navigation route fixtures."""

    return [
        create_route(
            "R1",
            16.705,
            0.5,
            [
                [2, 7, 1.5],
                [7.5, 7, 3.5],
                [12.5, 7, 3.5],
                [18, 7, 1.5],
            ],
        ),

        create_route(
            "R2",
            18.038,
            1.956,
            [
                [2, 7, 1.5],
                [7.5, 7, 5],
                [12.5, 7, 5],
                [18, 7, 1.5],
            ],
        ),

        create_route(
            "R3",
            18.638,
            0.5,
            [
                [2, 7, 1.5],
                [7.5, 9, 3.5],
                [12.5, 9, 3.5],
                [18, 7, 1.5],
            ],
        ),
    ]


# ============================================================
# Evidence-grounded explanation tests
# ============================================================

class TestNavigationExplanation(unittest.TestCase):

    def setUp(self):

        self.task = create_task()

        self.routes = create_routes()

    # --------------------------------------------------------
    # Test 1: Shortest-distance recommendation
    # --------------------------------------------------------

    def test_shortest_route_recommendation(self):

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "R1 is recommended",
            explanation,
        )

        self.assertIn(
            "shortest distance",
            explanation,
        )

        self.assertIn(
            "16.705 m",
            explanation,
        )

        self.assertIn(
            "0.5 m",
            explanation,
        )

    # --------------------------------------------------------
    # Test 2: Maximum-clearance recommendation
    # --------------------------------------------------------

    def test_maximum_clearance_recommendation(self):

        task = create_task(
            preference="clearance"
        )

        routes = [
            deepcopy(self.routes[1]),
            deepcopy(self.routes[0]),
            deepcopy(self.routes[2]),
        ]

        for index, route in enumerate(
            routes,
            start=1,
        ):

            route["id"] = f"R{index}"

        explanation = build_evidence_explanation(
            task,
            "ok",
            routes,
        )

        self.assertIn(
            "maximum obstacle clearance",
            explanation,
        )

        self.assertIn(
            "1.956 m",
            explanation,
        )

        self.assertIn(
            "18.038 m",
            explanation,
        )

    # --------------------------------------------------------
    # Test 3: Alternative route comparison
    # --------------------------------------------------------

    def test_alternative_route_comparison(self):

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "1.333 m longer",
            explanation,
        )

        self.assertIn(
            "1.456 m more minimum obstacle clearance",
            explanation,
        )

        self.assertIn(
            "1.933 m longer",
            explanation,
        )

    # --------------------------------------------------------
    # Test 4: Vertical movement analysis
    # --------------------------------------------------------

    def test_vertical_movement_analysis(self):

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "1.5 m and 3.5 m altitude",
            explanation,
        )

        self.assertIn(
            "2 m of total ascent",
            explanation,
        )

        self.assertIn(
            "2 m of total descent",
            explanation,
        )

    # --------------------------------------------------------
    # Test 5: Constant altitude analysis
    # --------------------------------------------------------

    def test_constant_altitude_analysis(self):

        routes = deepcopy(
            self.routes
        )

        routes[0]["waypoints"] = [
            [2, 7, 1.5],
            [7.5, 9, 1.5],
            [12.5, 9, 1.5],
            [18, 7, 1.5],
        ]

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            routes,
        )

        self.assertIn(
            "maintains an altitude of 1.5 m",
            explanation,
        )

    # --------------------------------------------------------
    # Test 6: Constraint margin calculations
    # --------------------------------------------------------

    def test_constraint_margin_calculation(self):

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "18.295 m remaining",
            explanation,
        )

        self.assertIn(
            "1.5 m of altitude margin",
            explanation,
        )

        self.assertIn(
            "no measurable additional clearance margin",
            explanation,
        )

    # --------------------------------------------------------
    # Test 7: Session constraint changes
    # --------------------------------------------------------

    def test_session_constraint_changes(self):

        self.task.prior_history = [
            {
                "scene_id": "vertical_bypass",

                "preference": "clearance",

                "constraints_applied": {
                    "max_distance": 20,
                    "max_altitude": 5,
                    "clearance": 0.5,

                    "start": [2, 7, 1.5],

                    "goal": [18, 7, 1.5],

                    "obstacle_ids": [
                        "Low_partition"
                    ],
                },
            }
        ]

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "maximum distance changed from 20 m to 35 m",
            explanation,
        )

        self.assertIn(
            "route preference changed from maximum "
            "obstacle clearance to shortest distance",
            explanation,
        )

    # --------------------------------------------------------
    # Test 8: Rejected-route evidence
    # --------------------------------------------------------

    def test_rejected_route_evidence(self):

        self.task.rejected_routes = [
            SimpleNamespace(
                failed_checks=(
                    "obstacle_clearance",
                )
            ),

            SimpleNamespace(
                failed_checks=(
                    "altitude",
                    "distance",
                )
            ),
        ]

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "2 rejected validation record(s)",
            explanation,
        )

        self.assertIn(
            "obstacle clearance (1)",
            explanation,
        )

        self.assertIn(
            "altitude restriction (1)",
            explanation,
        )

        self.assertIn(
            "distance restriction (1)",
            explanation,
        )

    # --------------------------------------------------------
    # Test 9: Planning attempt evidence
    # --------------------------------------------------------

    def test_planning_attempt_evidence(self):

        self.task.attempts = 2

        self.task.remaining_attempts = 10

        self.task.attempt_history = [
            {
                "attempt": 1,
                "strategy": "direct",
                "generated": 1,
                "valid": 0,
                "rejected": 1,
            },

            {
                "attempt": 2,
                "strategy": "shortest",
                "generated": 3,
                "valid": 3,
                "rejected": 0,
            },
        ]

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "Planning used 2 attempt(s)",
            explanation,
        )

        self.assertIn(
            "leaving 10 available",
            explanation,
        )

        self.assertIn(
            "direct, shortest",
            explanation,
        )

    # --------------------------------------------------------
    # Test 10: Mathematical infeasibility
    # --------------------------------------------------------

    def test_infeasibility_proof_preservation(self):

        proof_reason = (
            "The sealed wall separates the start "
            "and goal, blocking every continuous route."
        )

        self.task.proof = SimpleNamespace(
            reason=proof_reason
        )

        explanation = build_evidence_explanation(
            self.task,
            "infeasible",
            [],
        )

        self.assertIn(
            proof_reason,
            explanation,
        )

        self.assertIn(
            "0 pairwise-distinct valid route(s)",
            explanation,
        )

    # --------------------------------------------------------
    # Test 11: Partial navigation success
    # --------------------------------------------------------

    def test_partial_success_explanation(self):

        self.task.attempts = 12

        self.task.remaining_attempts = 0

        explanation = build_evidence_explanation(
            self.task,
            "partial",
            self.routes[:1],
        )

        self.assertIn(
            "planning budget was exhausted",
            explanation,
        )

        self.assertIn(
            "1 pairwise-distinct valid route(s)",
            explanation,
        )

        self.assertIn(
            "No other valid distinct route",
            explanation,
        )

    # --------------------------------------------------------
    # Test 12: Search budget exhaustion
    # --------------------------------------------------------

    def test_not_found_is_not_infeasible(self):

        self.task.attempts = 12

        self.task.remaining_attempts = 0

        explanation = build_evidence_explanation(
            self.task,
            "not_found",
            [],
        )

        self.assertIn(
            "No valid route was found",
            explanation,
        )

        self.assertIn(
            "Mathematical infeasibility was not established",
            explanation,
        )

        self.assertNotIn(
            "R1 is recommended",
            explanation,
        )

    # --------------------------------------------------------
    # Test 13: Obstacle-free environment
    # --------------------------------------------------------

    def test_obstacle_free_explanation(self):

        task = create_task(
            obstacles=False
        )

        explanation = build_evidence_explanation(
            task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "actual obstacle clearance is unbounded",
            explanation,
        )

        self.assertIn(
            "serialization convention",
            explanation,
        )

        self.assertNotIn(
            "1.456 m more minimum obstacle clearance",
            explanation,
        )

    # --------------------------------------------------------
    # Test 14: Explanation must not mutate navigation state
    # --------------------------------------------------------

    def test_navigation_state_preservation(self):

        original_task = deepcopy(
            self.task
        )

        original_routes = deepcopy(
            self.routes
        )

        build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertEqual(
            self.task,
            original_task,
        )

        self.assertEqual(
            self.routes,
            original_routes,
        )

    # --------------------------------------------------------
    # Test 15: Deterministic exception fallback
    # --------------------------------------------------------

    @patch(
        "agent.tools.build_evidence_explanation",
        side_effect=RuntimeError(
            "Simulated explanation failure."
        ),
    )
    def test_exception_fallback(
        self,
        mock_explanation,
    ):

        explanation = build_explanation(
            self.task,
            "ok",
            self.routes,
        )

        mock_explanation.assert_called_once()

        self.assertIn(
            "R1 is recommended",
            explanation,
        )

        self.assertIn(
            "16.705 m",
            explanation,
        )

        self.assertIn(
            "3 pairwise-distinct valid route(s)",
            explanation,
        )

    # --------------------------------------------------------
    # Test 16: Empty explanation fallback
    # --------------------------------------------------------

    @patch(
        "agent.tools.build_evidence_explanation",
        return_value="",
    )
    def test_empty_explanation_fallback(
        self,
        mock_explanation,
    ):

        explanation = build_explanation(
            self.task,
            "ok",
            self.routes,
        )

        mock_explanation.assert_called_once()

        self.assertTrue(
            isinstance(explanation, str)
        )

        self.assertTrue(
            explanation.strip()
        )

        self.assertIn(
            "R1 is recommended",
            explanation,
        )



    # --------------------------------------------------------
    # Test 17: Structured explanation headings
    # --------------------------------------------------------

    def test_structured_explanation_headings(self):

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        headings = [
            paragraph.split("\n", 1)[0].strip()
            for paragraph in explanation.split("\n\n")
            if paragraph.strip()
        ]

        expected_headings = [
            "Environment Assessment",
            "Recommendation Reasoning",
            "Spatial Route Strategy",
            "Alternative Route Comparison",
            "Constraint Compliance",
            "Planning and Validation Insights",
        ]

        for heading in expected_headings:

            with self.subTest(heading=heading):

                self.assertIn(
                    heading,
                    headings,
                )

        # Ensure each required section has content.

        for paragraph in explanation.split("\n\n"):

            if not paragraph.strip():

                continue

            parts = paragraph.split("\n", 1)

            if parts[0].strip() in expected_headings:

                self.assertEqual(
                    len(parts),
                    2,
                )

                self.assertTrue(
                    parts[1].strip()
                )

        # Recommendation should not precede
        # environment assessment.

        self.assertLess(
            headings.index("Environment Assessment"),
            headings.index("Recommendation Reasoning"),
        )

    # --------------------------------------------------------
    # Test 18: Horizontal route strategy
    # --------------------------------------------------------

    def test_horizontal_route_strategy(self):

        routes = [
            create_route(
                "R1",
                16.705,
                0.5,
                [
                    [2, 7, 1.5],
                    [7.5, 9, 1.5],
                    [12.5, 9, 1.5],
                    [18, 7, 1.5],
                ],
            )
        ]

        explanation = build_evidence_explanation(
            self.task,
            "partial",
            routes,
        )

        self.assertIn(
            "Spatial Route Strategy\n",
            explanation,
        )

        self.assertIn(
            "horizontal",
            explanation.lower(),
        )

        self.assertIn(
            "maintains an altitude of 1.5 m",
            explanation,
        )

    # --------------------------------------------------------
    # Test 19: Environment boundary evidence
    # --------------------------------------------------------

    def test_environment_boundary_warning(self):

        routes = [
            create_route(
                "R1",
                30.0,
                2.0,
                [
                    [2, 7, 1.5],
                    [2, 14, 1.5],
                    [18, 14, 1.5],
                    [18, 7, 1.5],
                ],
            )
        ]

        explanation = build_evidence_explanation(
            self.task,
            "partial",
            routes,
        )

        self.assertIn(
            "Clearance and Boundary Considerations\n",
            explanation,
        )

        self.assertIn(
            "environment boundary",
            explanation.lower(),
        )

        self.assertIn(
            "vehicle-to-boundary",
            explanation.lower(),
        )

    # --------------------------------------------------------
    # Test 20: Clearance threshold warning
    # --------------------------------------------------------

    def test_minimum_clearance_warning(self):

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertIn(
            "Clearance and Boundary Considerations\n",
            explanation,
        )

        self.assertIn(
            "no measurable additional clearance margin",
            explanation,
        )

        # The warning must not incorrectly contradict
        # the deterministic route validator.

        self.assertIn(
            "passed the recorded deterministic constraint checks",
            explanation,
        )

    # --------------------------------------------------------
    # Test 21: Session-aware structured explanation
    # --------------------------------------------------------

    def test_structured_session_updates(self):

        self.task.prior_history = [
            {
                "scene_id": self.task.scene.id,

                "preference": "clearance",

                "constraints_applied": {
                    "max_distance": 25,
                    "max_altitude": 5,
                    "clearance": 0.5,
                },
            }
        ]

        explanation = build_evidence_explanation(
            self.task,
            "ok",
            self.routes,
        )

        self.assertTrue(
            explanation.startswith("Session Updates\n")
        )

        self.assertIn(
            "maximum distance changed from 25 m to 35 m",
            explanation,
        )

        self.assertIn(
            "route preference changed from maximum "
            "obstacle clearance to shortest distance",
            explanation,
        )

    # --------------------------------------------------------
    # Test 22: Structured mathematical infeasibility
    # --------------------------------------------------------

    def test_structured_infeasibility_explanation(self):

        self.task.scene.max_distance = 10

        proof_reason = (
            "The straight-line distance between start "
            "and goal is 16 m, exceeding the maximum "
            "travel distance of 10 m."
        )

        self.task.proof = SimpleNamespace(
            reason=proof_reason
        )

        explanation = build_evidence_explanation(
            self.task,
            "infeasible",
            [],
        )

        self.assertIn(
            "Mathematical Infeasibility\n",
            explanation,
        )

        self.assertIn(
            proof_reason,
            explanation,
        )

        self.assertIn(
            "Planning and Validation Insights\n",
            explanation,
        )

        self.assertNotIn(
            "Recommendation Reasoning\n",
            explanation,
        )

    # --------------------------------------------------------
    # Test 23: Search failure is not mathematical
    # infeasibility
    # --------------------------------------------------------

    def test_structured_search_exhaustion(self):

        self.task.attempts = 12

        self.task.remaining_attempts = 0

        self.task.proof = None

        explanation = build_evidence_explanation(
            self.task,
            "not_found",
            [],
        )

        self.assertIn(
            "Search Outcome\n",
            explanation,
        )

        self.assertIn(
            "Mathematical infeasibility was not established",
            explanation,
        )

        self.assertNotIn(
            "Mathematical Infeasibility\n",
            explanation,
        )

        self.assertNotIn(
            "Recommendation Reasoning\n",
            explanation,
        )


# ============================================================
# Test execution entry point
# ============================================================

if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )
