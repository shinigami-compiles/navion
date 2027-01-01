"""
Deterministic route validation.

Validates route structure, endpoints, bounds, altitude,
travel distance, and continuous obstacle clearance.

Only routes passing every required check may be accepted.
"""

import math

from dataclasses import dataclass

from .scene import (
    Scene,
    Point,
    SceneError,
    EPSILON,
    validate_point,
    validate_number,
)

from .geometry import (
    route_length,
    route_min_clearance,
    segment_in_bounds,
    segment_min_clearance,
    segment_intersects_box_interior,
)


# ============================================================
# Validation constants
# ============================================================

MIN_WAYPOINTS = 2
MAX_WAYPOINTS = 30

VALIDATION_CHECKS = (
    "obstacle_clearance",
    "bounds",
    "altitude",
    "distance",
)


# ============================================================
# Validation result model
# ============================================================

@dataclass(frozen=True, slots=True)
class RouteValidation:
    """
    Stores computed route metrics and validation outcomes.

    Structural errors are maintained separately from the four
    validation checks required by the assignment schema.
    """

    waypoints: tuple[Point, ...]

    length_m: float | None

    min_clearance_m: float | None

    checks: dict[str, bool]

    structural_errors: tuple[str, ...]

    @property
    def valid(self) -> bool:
        """Return True only when every required check passes."""

        return (
            not self.structural_errors
            and all(
                self.checks.get(check, False)
                for check in VALIDATION_CHECKS
            )
        )

    @property
    def failed_checks(self) -> tuple[str, ...]:
        """Return the names of failed assignment checks."""

        return tuple(
            check
            for check in VALIDATION_CHECKS
            if check in self.checks
            and not self.checks[check]
        )


# ============================================================
# Structural validation
# ============================================================

def validate_waypoints(
    waypoints,
) -> tuple[Point, ...]:
    """Validate waypoint structure and numerical coordinates."""

    if not isinstance(waypoints, (list, tuple)):
        raise SceneError(
            "Route waypoints must be a list or tuple."
        )

    if not MIN_WAYPOINTS <= len(waypoints) <= MAX_WAYPOINTS:
        raise SceneError(
            f"A route must contain between "
            f"{MIN_WAYPOINTS} and {MAX_WAYPOINTS} waypoints."
        )

    return tuple(
        validate_point(point, f"waypoints[{index}]")
        for index, point in enumerate(waypoints)
    )


# ============================================================
# Segment clearance validation
# ============================================================

def segment_clearance_valid(
    scene: Scene,
    start: Point,
    end: Point,
    actual_clearance: float,
    required_clearance: float,
) -> bool:
    """
    Validate the clearance of a complete segment.

    The required numerical tolerance is applied.

    Entering an obstacle's strict interior is prohibited,
    including when the requested clearance is zero.
    """

    if actual_clearance + EPSILON < required_clearance:
        return False

    # Handle zero or very small required clearance.
    if actual_clearance == 0.0:

        for obstacle in scene.obstacles:

            if segment_intersects_box_interior(
                start,
                end,
                obstacle.minimum,
                obstacle.maximum,
            ):
                return False

    return True


# ============================================================
# Planner-facing segment validation
# ============================================================

def segment_is_traversable(
    scene: Scene,
    start: Point,
    end: Point,
    required_clearance: float | None = None,
) -> bool:
    """
    Check whether a complete straight segment is spatially valid.

    Used by the route planner to inspect graph connections.

    The optional clearance argument permits stricter planning
    strategies but never relaxes the scene's minimum clearance.

    Total route distance and waypoint count are handled by
    the complete route validator.
    """

    if required_clearance is None:
        required_clearance = scene.clearance

    else:

        required_clearance = validate_number(
            required_clearance,
            "required_clearance",
        )

        if required_clearance < 0:
            raise SceneError(
                "required_clearance must be non-negative."
            )

        required_clearance = max(
            scene.clearance,
            required_clearance,
        )

    # Check entire segment against operating bounds.
    if not segment_in_bounds(
        start,
        end,
        scene.bounds,
    ):
        return False

    # Altitude changes linearly along a straight segment.
    if max(start[2], end[2]) > scene.max_altitude + EPSILON:
        return False

    # Compute continuous segment clearance.
    actual_clearance = segment_min_clearance(
        start,
        end,
        scene.obstacles,
    )

    return segment_clearance_valid(
        scene,
        start,
        end,
        actual_clearance,
        required_clearance,
    )


# ============================================================
# Complete route validation
# ============================================================

def validate_route(
    scene: Scene,
    waypoints,
) -> RouteValidation:
    """
    Validate a complete candidate route against every
    requirement specified by the assignment.
    """

    structural_errors = []

    # --------------------------------------------------------
    # Step 1: Validate waypoint structure
    # --------------------------------------------------------

    try:
        points = validate_waypoints(waypoints)

    except SceneError as exc:

        return RouteValidation(
            waypoints=(),
            length_m=None,
            min_clearance_m=None,
            checks={},
            structural_errors=(str(exc),),
        )

    # --------------------------------------------------------
    # Step 2: Validate exact route endpoints
    # --------------------------------------------------------

    if points[0] != scene.start:

        structural_errors.append(
            "First waypoint does not match the scene start."
        )

    if points[-1] != scene.goal:

        structural_errors.append(
            "Last waypoint does not match the scene goal."
        )

    # --------------------------------------------------------
    # Step 3: Calculate route metrics
    # --------------------------------------------------------

    try:

        length_m = route_length(points)

        min_clearance_m = route_min_clearance(
            points,
            scene.obstacles,
        )

        if not math.isfinite(length_m):
            raise ValueError("Route length is not finite.")

        if (
            scene.obstacles
            and not math.isfinite(min_clearance_m)
        ):
            raise ValueError(
                "Route clearance is not finite."
            )

    except (ArithmeticError, ValueError) as exc:

        structural_errors.append(
            f"Route metric calculation failed: {exc}"
        )

        return RouteValidation(
            waypoints=points,
            length_m=None,
            min_clearance_m=None,
            checks={},
            structural_errors=tuple(structural_errors),
        )

    # --------------------------------------------------------
    # Step 4: Check complete route bounds
    # --------------------------------------------------------

    bounds_valid = all(
        segment_in_bounds(
            points[index],
            points[index + 1],
            scene.bounds,
        )
        for index in range(len(points) - 1)
    )

    # --------------------------------------------------------
    # Step 5: Check altitude restriction
    # --------------------------------------------------------

    altitude_valid = all(
        point[2] <= scene.max_altitude + EPSILON
        for point in points
    )

    # --------------------------------------------------------
    # Step 6: Check maximum travel distance
    # --------------------------------------------------------

    distance_valid = (
        length_m <= scene.max_distance + EPSILON
    )

    # --------------------------------------------------------
    # Step 7: Check minimum obstacle clearance
    # --------------------------------------------------------

    obstacle_clearance_valid = (
        min_clearance_m + EPSILON >= scene.clearance
    )

    # Explicitly reject strict obstacle interior intersections.
    # This is particularly important for zero-clearance scenes.
    if obstacle_clearance_valid and min_clearance_m == 0.0:

        for index in range(len(points) - 1):

            if any(
                segment_intersects_box_interior(
                    points[index],
                    points[index + 1],
                    obstacle.minimum,
                    obstacle.maximum,
                )
                for obstacle in scene.obstacles
            ):
                obstacle_clearance_valid = False
                break

    # --------------------------------------------------------
    # Step 8: Construct validation result
    # --------------------------------------------------------

    checks = {
        "obstacle_clearance": obstacle_clearance_valid,
        "bounds": bounds_valid,
        "altitude": altitude_valid,
        "distance": distance_valid,
    }

    return RouteValidation(
        waypoints=points,
        length_m=length_m,
        min_clearance_m=min_clearance_m,
        checks=checks,
        structural_errors=tuple(structural_errors),
    )