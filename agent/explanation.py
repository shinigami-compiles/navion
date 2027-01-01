
"""
Evidence-grounded navigation explanations.

This module describes finalized navigation evidence. It does not
generate routes, change constraints, rank candidates, validate
routes, call an LLM, or modify task state.
"""

from __future__ import annotations

import math

from collections import Counter
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .session import TaskState


# ============================================================
# Display helpers
# ============================================================

# Serialized route metrics are rounded to three decimal places.
# This tolerance is for explanation wording only, not validation.
DISPLAY_TOLERANCE = 0.0005

CHECK_LABELS = {
    "obstacle_clearance": "obstacle clearance",
    "bounds": "environment bounds",
    "altitude": "altitude restriction",
    "distance": "distance restriction",
}

PREFERENCE_LABELS = {
    "shortest": "shortest distance",
    "clearance": "maximum obstacle clearance",
}

CONSTRAINT_LABELS = {
    "max_altitude": "maximum altitude",
    "max_distance": "maximum distance",
    "clearance": "required obstacle clearance",
}


def format_meters(value: float) -> str:
    """Format a measured distance without unnecessary trailing zeros."""

    return f"{value:.3f}".rstrip("0").rstrip(".") + " m"


def route_altitudes(route: dict) -> list[float]:
    """Read the altitude of each serialized waypoint."""

    return [point[2] for point in route["waypoints"]]


def describe_movement(route: dict) -> str:
    """Describe observed vertical movement without inferring intent."""

    altitudes = route_altitudes(route)
    lowest = min(altitudes)
    peak = max(altitudes)

    if peak - lowest < DISPLAY_TOLERANCE:
        return f"The route maintains an altitude of {format_meters(peak)}."

    ascent = sum(
        max(0.0, end - start)
        for start, end in zip(altitudes, altitudes[1:])
    )

    descent = sum(
        max(0.0, start - end)
        for start, end in zip(altitudes, altitudes[1:])
    )

    return (
        f"The route varies between {format_meters(lowest)} "
        f"and {format_meters(peak)} altitude, with "
        f"{format_meters(ascent)} of total ascent and "
        f"{format_meters(descent)} of total descent."
    )




def format_explanation_section(
    title: str,
    text: str,
) -> str:
    """
    Create a plain-text section for the shared
    frontend explanation renderer.
    """

    return f"{title}\n{text.strip()}"


def describe_spatial_strategy(
    task: TaskState,
    route: dict,
) -> str:
    """
    Describe geometric properties established by
    the validated route waypoints.

    This function does not infer unsupported
    planner intentions or modify route geometry.
    """

    points = route["waypoints"]

    start = points[0]

    goal = points[-1]

    dx = goal[0] - start[0]

    dy = goal[1] - start[1]

    horizontal_distance = math.hypot(
        dx,
        dy,
    )

    # --------------------------------------------------------
    # Horizontal deviation from the direct route
    # --------------------------------------------------------

    def offset_from_direct_segment(point):

        px = point[0] - start[0]

        py = point[1] - start[1]

        if horizontal_distance == 0:

            return math.hypot(px, py)

        ux = dx / horizontal_distance

        uy = dy / horizontal_distance

        projection = min(
            horizontal_distance,
            max(
                0.0,
                px * ux + py * uy,
            ),
        )

        return math.hypot(
            px - projection * ux,
            py - projection * uy,
        )

    deviation = max(
        offset_from_direct_segment(point)
        for point in points
    )

    # Preserve existing vertical movement analysis.

    text = describe_movement(route)

    if deviation >= DISPLAY_TOLERANCE:

        text += (
            f" The route deviates horizontally by up to "
            f"{format_meters(deviation)} from the straight "
            "start-to-goal segment in the horizontal plane."
        )

    else:

        text += (
            " Its horizontal projection remains on or very near "
            "the straight start-to-goal segment."
        )

    # --------------------------------------------------------
    # Identify boundary-following segments
    # --------------------------------------------------------

    faces = (
        (
            0,
            task.scene.bounds.minimum[0],
            "X",
        ),
        (
            0,
            task.scene.bounds.maximum[0],
            "X",
        ),
        (
            1,
            task.scene.bounds.minimum[1],
            "Y",
        ),
        (
            1,
            task.scene.bounds.maximum[1],
            "Y",
        ),
    )

    boundary_segments = []

    for axis, value, label in faces:

        length = sum(
            math.hypot(
                end[0] - begin[0],
                end[1] - begin[1],
            )

            for begin, end in zip(
                points,
                points[1:],
            )

            if (
                abs(begin[axis] - value)
                < DISPLAY_TOLERANCE

                and abs(end[axis] - value)
                < DISPLAY_TOLERANCE
            )
        )

        if length >= DISPLAY_TOLERANCE:

            boundary_segments.append(
                f"{label} = {format_meters(value)} "
                f"({format_meters(length)} of horizontal travel)"
            )

    if boundary_segments:

        text += (
            " The route contains boundary-following segments near "
            + "; ".join(boundary_segments)
            + "."
        )

    return text



# ============================================================
# Session and planning evidence
# ============================================================

def describe_constraint_changes(task: TaskState) -> str:
    """Compare with the last recorded request for the same scene."""

    if not task.prior_history:
        return ""

    previous = task.prior_history[-1]

    if not isinstance(previous, dict):
        return ""

    if previous.get("scene_id") != task.scene.id:
        return ""

    old = previous.get("constraints_applied")

    if not isinstance(old, dict):
        return ""

    changes = []

    for field, label in CONSTRAINT_LABELS.items():

        before = old.get(field)
        after = getattr(task.scene, field)

        if (
            isinstance(before, (float, int))
            and not isinstance(before, bool)
            and math.isfinite(before)
            and before != after
        ):

            changes.append(
                f"{label} changed from {format_meters(before)} "
                f"to {format_meters(after)}"
            )

    for field in ("start", "goal"):

        before = old.get(field)

        if isinstance(before, (list, tuple)) and len(before) == 3:

            if list(before) != list(getattr(task.scene, field)):
                changes.append(f"{field} point changed")

    before_ids = old.get("obstacle_ids")

    if isinstance(before_ids, list):

        if before_ids != [
            obstacle.id
            for obstacle in task.scene.obstacles
        ]:

            changes.append("obstacle identifiers changed")

    old_preference = previous.get("preference")

    if (
        old_preference in PREFERENCE_LABELS
        and old_preference != task.scene.preference
    ):

        changes.append(
            f"route preference changed from "
            f"{PREFERENCE_LABELS[old_preference]} to "
            f"{PREFERENCE_LABELS[task.scene.preference]}"
        )

    if not changes:
        return ""

    return (
        "Compared with the last recorded request in this scene, "
        + "; ".join(changes)
        + "."
    )


def describe_planning(
    task: TaskState,
    routes_count: int,
) -> str:
    """Summarize actual generator calls and observed rejection evidence."""

    text = (
        f"Planning used {task.attempts} attempt(s), leaving "
        f"{task.remaining_attempts} available. "
        f"{routes_count} pairwise-distinct valid route(s) were selected."
    )

    completed = [
        entry
        for entry in task.attempt_history
        if isinstance(entry, dict)
        and "error" not in entry
    ]

    strategies = list(
        dict.fromkeys(
            entry["strategy"]
            for entry in completed
            if isinstance(entry.get("strategy"), str)
        )
    )

    if strategies:

        text += (
            " Recorded completed strategies: "
            + ", ".join(strategies)
            + "."
        )

    failures = sum(
        isinstance(entry, dict) and "error" in entry
        for entry in task.attempt_history
    )

    if failures:

        text += (
            f" {failures} planning attempt(s) "
            "recorded an execution error."
        )

    rejections = task.rejected_routes

    if rejections:

        counts = Counter(
            check
            for route in rejections
            for check in set(route.failed_checks)
            if check in CHECK_LABELS
        )

        text += (
            f" {len(rejections)} rejected validation record(s) "
            "were retained, including any session revalidations."
        )

        if counts:

            reasons = ", ".join(
                f"{CHECK_LABELS[check]} ({counts[check]})"
                for check in CHECK_LABELS
                if counts[check]
            )

            text += f" Failed checks: {reasons}."

    return text


# ============================================================
# Recommendation and constraint evidence
# ============================================================

def describe_recommendation(
    task: TaskState,
    routes: list[dict],
) -> str:
    """Describe the existing rank-1 result; never rerank routes."""

    recommended = routes[0]

    route_id = recommended["id"]

    preference = PREFERENCE_LABELS[
        task.scene.preference
    ]

    text = (
        f"{route_id} is recommended as the best-ranked returned route "
        f"under the {preference} preference. Its computed length "
        f"is {format_meters(recommended['length_m'])}"
    )

    if task.scene.obstacles:

        text += (
            f" and its minimum obstacle clearance is "
            f"{format_meters(recommended['min_clearance_m'])}."
        )

    else:

        text += (
            ". The scene contains no obstacles, so actual obstacle "
            "clearance is unbounded; the reported finite clearance "
            "is a serialization convention."
        )

    return text


def describe_alternatives(
    task: TaskState,
    routes: list[dict],
) -> str:
    """Compare rounded metrics against the recommended route."""

    if len(routes) < 2:

        return (
            "No other valid distinct route was "
            "returned for comparison."
        )

    first = routes[0]

    comparisons = []

    for alternate in routes[1:]:

        length_delta = round(
            alternate["length_m"]
            - first["length_m"],
            3,
        )

        if abs(length_delta) < DISPLAY_TOLERANCE:

            distance = "the same reported length"

        else:

            direction = (
                "longer"
                if length_delta > 0
                else "shorter"
            )

            distance = (
                f"{format_meters(abs(length_delta))} "
                f"{direction}"
            )

        comparison = (
            f"{alternate['id']} is {distance}"
        )

        # Avoid comparing finite placeholder
        # clearances in an empty scene.

        if task.scene.obstacles:

            clearance_delta = round(
                alternate["min_clearance_m"]
                - first["min_clearance_m"],
                3,
            )

            if abs(clearance_delta) < DISPLAY_TOLERANCE:

                comparison += (
                    " with the same reported minimum clearance"
                )

            else:

                direction = (
                    "more"
                    if clearance_delta > 0
                    else "less"
                )

                comparison += (
                    f" with "
                    f"{format_meters(abs(clearance_delta))} "
                    f"{direction} minimum obstacle clearance"
                )

        comparisons.append(
            comparison + "."
        )

    return (
        " ".join(comparisons)
        + " Ranking follows the active preference and the existing "
        "deterministic selection rules; comparisons use reported metrics."
    )



def describe_constraints(
    task: TaskState,
    route: dict,
) -> str:
    """Report margins against the active constraints."""

    scene = task.scene

    peak = max(
        route_altitudes(route)
    )

    distance_margin = (
        scene.max_distance
        - route["length_m"]
    )

    altitude_margin = (
        scene.max_altitude
        - peak
    )

    # Validation results remain authoritative.
    # Rounded display metrics are not used to
    # override any existing validation decision.

    text = (
        "The route passed the recorded deterministic constraint checks. "

        f"The distance limit is "
        f"{format_meters(scene.max_distance)} "
        f"with approximately "
        f"{format_meters(max(0.0, distance_margin))} remaining. "

        f"Peak altitude is {format_meters(peak)} against a limit of "
        f"{format_meters(scene.max_altitude)}, leaving approximately "
        f"{format_meters(max(0.0, altitude_margin))} of altitude margin."
    )

    if scene.obstacles:

        margin = (
            route["min_clearance_m"]
            - scene.clearance
        )

        if margin >= DISPLAY_TOLERANCE:

            text += (
                f" Minimum obstacle clearance exceeds the required "
                f"{format_meters(scene.clearance)} by approximately "
                f"{format_meters(margin)}."
            )

        else:

            text += (
                f" Reported minimum obstacle clearance is "
                f"{format_meters(route['min_clearance_m'])} "
                f"against a required "
                f"{format_meters(scene.clearance)}."
            )

    return text


def describe_considerations(
    task: TaskState,
    route: dict,
) -> str:
    """
    Report relevant modeled constraint margins
    without implying physical flight safety.
    """

    scene = task.scene

    notes = []

    # --------------------------------------------------------
    # Obstacle clearance margin
    # --------------------------------------------------------

    if scene.obstacles:

        margin = (
            route["min_clearance_m"]
            - scene.clearance
        )

        if margin < DISPLAY_TOLERANCE:

            notes.append(
                "The reported obstacle clearance meets the configured "
                f"{format_meters(scene.clearance)} requirement at its "
                "displayed precision, with no measurable additional "
                "clearance margin at that precision."
            )

    # --------------------------------------------------------
    # Remaining distance allowance
    # --------------------------------------------------------

    if (
        scene.max_distance
        - route["length_m"]
        < DISPLAY_TOLERANCE
    ):

        notes.append(
            "The route has no measurable remaining distance allowance "
            "at the reported precision."
        )

    # --------------------------------------------------------
    # Remaining altitude allowance
    # --------------------------------------------------------

    if (
        scene.max_altitude
        - max(route_altitudes(route))
        < DISPLAY_TOLERANCE
    ):

        notes.append(
            "The peak altitude has no measurable additional altitude "
            "margin at the reported precision."
        )

    # --------------------------------------------------------
    # Environment boundary consideration
    # --------------------------------------------------------

    touches_boundary = any(
        abs(
            point[axis] - boundary[axis]
        ) < DISPLAY_TOLERANCE

        for point in route["waypoints"]

        for boundary in (
            scene.bounds.minimum,
            scene.bounds.maximum,
        )

        for axis in range(3)
    )

    if touches_boundary:

        notes.append(
            "A waypoint is on or very near an environment boundary. "
            "No additional vehicle-to-boundary margin is implied "
            "by the recorded bounds check."
        )

    return " ".join(notes)



# ============================================================
# Public explanation interface
# ============================================================


def build_evidence_explanation(
    task: TaskState,
    status: str,
    routes: list[dict],
) -> str:
    """
    Build a structured, backward-compatible
    plain-text navigation explanation.

    This function does not change the result status,
    route ranking, validation outcomes, or task state.
    """

    paragraphs = []

    # --------------------------------------------------------
    # Add a section only when evidence is available
    # --------------------------------------------------------

    def add_section(
        title: str,
        text: str,
    ) -> None:

        if text.strip():

            paragraphs.append(
                format_explanation_section(
                    title,
                    text,
                )
            )

    # --------------------------------------------------------
    # Session-aware constraint changes
    # --------------------------------------------------------

    changes = describe_constraint_changes(task)

    add_section(
        "Session Updates",
        changes,
    )

    # --------------------------------------------------------
    # Mathematically proven infeasibility
    # --------------------------------------------------------

    if status == "infeasible":

        if task.proof is None:

            raise ValueError(
                "Infeasible explanation requires a proof."
            )

        add_section(
            "Mathematical Infeasibility",
            task.proof.reason,
        )

        add_section(
            "Planning and Validation Insights",
            describe_planning(task, 0),
        )

        return "\n\n".join(paragraphs)

    # --------------------------------------------------------
    # Search budget exhausted
    # --------------------------------------------------------

    if status == "not_found":

        add_section(
            "Search Outcome",

            "No valid route was found within the planning attempt "
            "budget. Mathematical infeasibility was not established.",
        )

        add_section(
            "Planning and Validation Insights",
            describe_planning(task, 0),
        )

        return "\n\n".join(paragraphs)

    # --------------------------------------------------------
    # Execution failure
    # --------------------------------------------------------

    if status == "error":

        return (
            "Navigation execution failed. "
            "See the recorded error details."
        )

    # --------------------------------------------------------
    # Validate explanation inputs
    # --------------------------------------------------------

    if status not in (
        "ok",
        "partial",
    ) or not routes:

        raise ValueError(
            "Unexpected status or missing ranked route evidence."
        )

    # --------------------------------------------------------
    # Environment assessment
    # --------------------------------------------------------

    scene = task.scene

    recommended = routes[0]

    direct_distance = math.dist(
        scene.start,
        scene.goal,
    )

    obstacle_count = len(
        scene.obstacles
    )

    environment = (
        f"The modeled environment contains "
        f"{obstacle_count} obstacle(s). "

        f"The straight-line separation between start and goal is "
        f"{format_meters(direct_distance)}, a geometric lower bound "
        "on route length."
    )

    excess = (
        recommended["length_m"]
        - direct_distance
    )

    if excess >= DISPLAY_TOLERANCE:

        environment += (
            f" The recommended route adds approximately "
            f"{format_meters(excess)} of travel "
            "relative to that bound."
        )

        # Calculate percentage overhead only when
        # the geometric lower bound is nonzero
        # at the configured display tolerance.

        if direct_distance > DISPLAY_TOLERANCE:

            overhead = (
                excess
                / direct_distance
                * 100
            )

            environment += (
                f" This is approximately "
                f"{overhead:.2f}% above "
                "the geometric lower bound."
            )

    # --------------------------------------------------------
    # Section: Environment assessment
    # --------------------------------------------------------

    add_section(
        "Environment Assessment",
        environment,
    )

    # --------------------------------------------------------
    # Section: Recommendation reasoning
    # --------------------------------------------------------

    add_section(
        "Recommendation Reasoning",

        describe_recommendation(
            task,
            routes,
        ),
    )

    # --------------------------------------------------------
    # Section: Spatial route strategy
    # --------------------------------------------------------

    add_section(
        "Spatial Route Strategy",

        describe_spatial_strategy(
            task,
            recommended,
        ),
    )

    # --------------------------------------------------------
    # Section: Alternative route comparison
    # --------------------------------------------------------

    add_section(
        "Alternative Route Comparison",

        describe_alternatives(
            task,
            routes,
        ),
    )

    # --------------------------------------------------------
    # Section: Constraint compliance
    # --------------------------------------------------------

    add_section(
        "Constraint Compliance",

        describe_constraints(
            task,
            recommended,
        ),
    )

    # --------------------------------------------------------
    # Section: Relevant constraint considerations
    # --------------------------------------------------------

    add_section(
        "Clearance and Boundary Considerations",

        describe_considerations(
            task,
            recommended,
        ),
    )

    # --------------------------------------------------------
    # Section: Planning and validation insights
    # --------------------------------------------------------

    add_section(
        "Planning and Validation Insights",

        describe_planning(
            task,
            len(routes),
        ),
    )

    # --------------------------------------------------------
    # Partial navigation success
    # --------------------------------------------------------

    if status == "partial":

        add_section(
            "Search Outcome",

            "The planning budget was exhausted before three distinct "
            "valid routes were found. The returned routes remain valid "
            "under the applied constraints.",
        )

    return "\n\n".join(paragraphs)
