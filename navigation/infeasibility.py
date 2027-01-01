"""
Deterministic infeasibility detection.

Produces mathematical justifications for navigation
problems that cannot have a valid solution.

Failure to prove infeasibility does not guarantee
that a feasible route exists.
"""

from dataclasses import dataclass
from itertools import product

from .scene import Scene, Point, Obstacle, EPSILON

from .geometry import (
    euclidean_distance,
    point_in_bounds,
    point_to_aabb_distance,
)

from .validator import segment_is_traversable


# ============================================================
# Infeasibility proof model
# ============================================================

@dataclass(frozen=True, slots=True)
class InfeasibilityProof:
    """Stores a deterministic proof of navigation infeasibility."""

    code: str
    reason: str

    def to_shortfall(self) -> dict:
        """Convert the proof into the required result structure."""

        return {
            "kind": "proven",
            "code": self.code,
            "reason": self.reason,
        }


# ============================================================
# Endpoint feasibility
# ============================================================

def check_endpoint_feasibility(
    scene: Scene,
) -> InfeasibilityProof | None:
    """
    Check whether the start and goal satisfy the
    mandatory spatial constraints.
    """

    endpoints = (
        ("Start", scene.start),
        ("Goal", scene.goal),
    )

    for name, point in endpoints:

        # Bounds check.
        if not point_in_bounds(point, scene.bounds):

            return InfeasibilityProof(
                code="START_OR_GOAL_INVALID",
                reason=(
                    f"{name} point {point} lies outside "
                    f"the permitted operating bounds."
                ),
            )

        # Altitude check.
        if point[2] > scene.max_altitude + EPSILON:

            return InfeasibilityProof(
                code="START_OR_GOAL_INVALID",
                reason=(
                    f"{name} altitude {point[2]:.6f} m "
                    f"exceeds the maximum altitude of "
                    f"{scene.max_altitude:.6f} m."
                ),
            )

        # A zero-length segment validates the point itself.
        if not segment_is_traversable(
            scene,
            point,
            point,
        ):

            return InfeasibilityProof(
                code="START_OR_GOAL_INVALID",
                reason=(
                    f"{name} point {point} violates "
                    f"the obstacle-clearance or collision "
                    f"constraints."
                ),
            )

    return None


# ============================================================
# Distance lower-bound proof
# ============================================================

def check_distance_feasibility(
    scene: Scene,
) -> InfeasibilityProof | None:
    """
    Prove infeasibility when even the straight-line
    start-to-goal distance exceeds the travel budget.
    """

    direct_distance = euclidean_distance(
        scene.start,
        scene.goal,
    )

    if direct_distance > scene.max_distance + EPSILON:

        return InfeasibilityProof(
            code="DISTANCE_LIMIT",
            reason=(
                f"The straight-line distance between "
                f"start and goal is {direct_distance:.6f} m, "
                f"which exceeds the maximum travel distance "
                f"of {scene.max_distance:.6f} m. "
                f"Every possible route must be at least "
                f"as long as the straight-line distance."
            ),
        )

    return None


# ============================================================
# Effective operating space
# ============================================================

def effective_operating_bounds(
    scene: Scene,
) -> tuple[Point, Point]:
    """
    Return the effective operating space after applying
    the altitude restriction and numerical tolerance.
    """

    minimum = tuple(
        coordinate - EPSILON
        for coordinate in scene.bounds.minimum
    )

    maximum = (
        scene.bounds.maximum[0] + EPSILON,
        scene.bounds.maximum[1] + EPSILON,
        min(
            scene.bounds.maximum[2] + EPSILON,
            scene.max_altitude + EPSILON,
        ),
    )

    return minimum, maximum


# ============================================================
# Separating plane construction
# ============================================================

def separating_plane(
    scene: Scene,
    obstacle: Obstacle,
    axis: int,
) -> float | None:
    """
    Find a plane perpendicular to the selected axis
    that intersects the obstacle and separates the
    start from the goal.
    """

    start_coordinate = scene.start[axis]
    goal_coordinate = scene.goal[axis]

    endpoint_min = min(
        start_coordinate,
        goal_coordinate,
    )

    endpoint_max = max(
        start_coordinate,
        goal_coordinate,
    )

    if endpoint_min == endpoint_max:
        return None

    overlap_min = max(
        endpoint_min,
        obstacle.minimum[axis],
    )

    overlap_max = min(
        endpoint_max,
        obstacle.maximum[axis],
    )

    if overlap_min > overlap_max:
        return None

    plane = (
        overlap_min / 2.0
        + overlap_max / 2.0
    )

    # The plane must lie strictly between start and goal.
    if not endpoint_min < plane < endpoint_max:
        return None

    return plane


# ============================================================
# Cross-section geometry
# ============================================================

def cross_section_corners(
    minimum: Point,
    maximum: Point,
    axis: int,
    plane: float,
) -> tuple[Point, ...]:
    """
    Return the four corners of a rectangular operating-space
    cross-section on the selected separating plane.
    """

    remaining_axes = [
        index
        for index in range(3)
        if index != axis
    ]

    first_axis = remaining_axes[0]
    second_axis = remaining_axes[1]

    corners = []

    for first_value, second_value in product(
        (
            minimum[first_axis],
            maximum[first_axis],
        ),
        (
            minimum[second_axis],
            maximum[second_axis],
        ),
    ):

        point = [0.0, 0.0, 0.0]

        point[axis] = plane
        point[first_axis] = first_value
        point[second_axis] = second_value

        corners.append(tuple(point))

    return tuple(corners)


# ============================================================
# Complete cross-section obstruction
# ============================================================

def cross_section_is_blocked(
    scene: Scene,
    obstacle: Obstacle,
    axis: int,
    plane: float,
    minimum: Point,
    maximum: Point,
) -> bool:
    """
    Prove whether the obstacle blocks the entire
    permitted cross-section.

    Euclidean distance to a convex box is a convex function.
    Therefore, the maximum distance over a rectangular
    cross-section is attained at one or more corners.

    If every corner violates clearance, every point of
    the cross-section violates clearance.
    """

    if not minimum[axis] <= plane <= maximum[axis]:
        return False

    corners = cross_section_corners(
        minimum,
        maximum,
        axis,
        plane,
    )

    maximum_clearance = max(
        point_to_aabb_distance(
            point,
            obstacle.minimum,
            obstacle.maximum,
        )
        for point in corners
    )

    # Strict inequality is necessary because touching
    # the required clearance exactly is allowed.
    if maximum_clearance + EPSILON < scene.clearance:
        return True

    # Handle zero-clearance collision rules.
    # Prove that the entire cross-section lies strictly
    # inside the obstacle.
    entirely_inside = all(
        all(
            obstacle.minimum[index]
            < point[index]
            < obstacle.maximum[index]
            for index in range(3)
        )
        for point in corners
    )

    return entirely_inside


# ============================================================
# Separating wall proof
# ============================================================

def check_separating_wall(
    scene: Scene,
) -> InfeasibilityProof | None:
    """
    Detect an obstacle that completely blocks a separating
    cross-section of the effective operating space.

    Supports separation along all three coordinate axes.
    """

    minimum, maximum = effective_operating_bounds(scene)

    axis_names = ("X", "Y", "Z")

    for obstacle in scene.obstacles:

        for axis in range(3):

            plane = separating_plane(
                scene,
                obstacle,
                axis,
            )

            if plane is None:
                continue

            blocked = cross_section_is_blocked(
                scene,
                obstacle,
                axis,
                plane,
                minimum,
                maximum,
            )

            if blocked:

                axis_name = axis_names[axis]

                return InfeasibilityProof(
                    code="WALL_SEPARATES_START_GOAL",
                    reason=(
                        f"Obstacle '{obstacle.id}' completely "
                        f"blocks the permitted operating-space "
                        f"cross-section at {axis_name} = "
                        f"{plane:.6f} m. "
                        f"The start and goal lie on opposite "
                        f"sides of this separating plane. "
                        f"Every continuous route must cross "
                        f"the plane, but no crossing can satisfy "
                        f"the obstacle-clearance and collision "
                        f"constraints."
                    ),
                )

    return None


# ============================================================
# Main infeasibility checker
# ============================================================

def check_infeasibility(
    scene: Scene,
) -> InfeasibilityProof | None:
    """
    Attempt to mathematically prove that no valid route exists.

    Proof order:
    1. Invalid start or goal.
    2. Impossible travel-distance budget.
    3. Complete separating wall.

    Returns None when infeasibility cannot be proven.
    """

    proof = check_endpoint_feasibility(scene)

    if proof is not None:
        return proof

    proof = check_distance_feasibility(scene)

    if proof is not None:
        return proof

    proof = check_separating_wall(scene)

    if proof is not None:
        return proof

    return None