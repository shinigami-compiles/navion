"""
Deterministic three-dimensional computational geometry.

Provides exact segment-to-AABB distance calculations,
route metrics, spatial checks, and interpolation utilities.

All calculations are independent of the LLM.
"""

import math

from typing import Sequence

from .scene import Point, Bounds, Obstacle, EPSILON


# ============================================================
# Basic geometric operations
# ============================================================

def euclidean_distance(a: Point, b: Point) -> float:
    """Calculate the Euclidean distance between two 3D points."""

    return math.dist(a, b)


def interpolate_point(
    a: Point,
    b: Point,
    t: float,
) -> Point:
    """Return the point at parameter t along segment AB."""

    if t == 0.0:
        return tuple(a)

    if t == 1.0:
        return tuple(b)

    return (
        a[0] + t * (b[0] - a[0]),
        a[1] + t * (b[1] - a[1]),
        a[2] + t * (b[2] - a[2]),
    )


def route_length(waypoints: Sequence[Point]) -> float:
    """Calculate total length of a piecewise-linear route."""

    return math.fsum(
        euclidean_distance(
            waypoints[index],
            waypoints[index + 1],
        )
        for index in range(len(waypoints) - 1)
    )


# ============================================================
# Bounds checking
# ============================================================

def point_in_bounds(
    point: Point,
    bounds: Bounds,
    tolerance: float = EPSILON,
) -> bool:
    """Check whether a point lies within inclusive scene bounds."""

    return all(
        bounds.minimum[axis] - tolerance
        <= point[axis]
        <= bounds.maximum[axis] + tolerance
        for axis in range(3)
    )


def segment_in_bounds(
    start: Point,
    end: Point,
    bounds: Bounds,
    tolerance: float = EPSILON,
) -> bool:
    """
    Check whether an entire straight segment is within bounds.

    An axis-aligned bounding box is convex, so checking both
    segment endpoints is sufficient.
    """

    return (
        point_in_bounds(start, bounds, tolerance)
        and point_in_bounds(end, bounds, tolerance)
    )


# ============================================================
# Point-to-AABB distance
# ============================================================

def point_to_aabb_distance(
    point: Point,
    minimum: Point,
    maximum: Point,
) -> float:
    """
    Calculate the minimum Euclidean distance between
    a point and an axis-aligned box.

    Returns zero when the point is inside or on the box.
    """

    distances = []

    for axis in range(3):

        coordinate = point[axis]

        if coordinate < minimum[axis]:
            difference = minimum[axis] - coordinate

        elif coordinate > maximum[axis]:
            difference = coordinate - maximum[axis]

        else:
            difference = 0.0

        distances.append(difference)

    return math.hypot(*distances)


# ============================================================
# Exact segment-to-AABB distance
# ============================================================

def segment_to_aabb_distance(
    start: Point,
    end: Point,
    minimum: Point,
    maximum: Point,
) -> float:
    """
    Calculate the exact minimum Euclidean distance between
    an entire line segment and an axis-aligned box.

    Method:
    1. Represent the segment using P(t) = start + t * direction.
    2. Identify parameters where P(t) crosses box-face planes.
    3. Split the parameter interval into quadratic regions.
    4. Evaluate interval boundaries and stationary points.
    5. Return the smallest resulting distance.

    No fixed-step sampling is used for collision validation.
    """

    direction = tuple(
        end[axis] - start[axis]
        for axis in range(3)
    )

    # A zero-length segment is equivalent to a single point.
    if all(value == 0.0 for value in direction):
        return point_to_aabb_distance(
            start,
            minimum,
            maximum,
        )

    breakpoints = {0.0, 1.0}

    # Find where the segment crosses each box-face plane.
    for axis in range(3):

        delta = direction[axis]

        if delta == 0.0:
            continue

        for boundary in (minimum[axis], maximum[axis]):

            t = (boundary - start[axis]) / delta

            if 0.0 < t < 1.0:
                breakpoints.add(t)

    parameters = sorted(breakpoints)

    minimum_distance = math.inf

    # Evaluate all interval boundaries.
    for t in parameters:

        point = interpolate_point(start, end, t)

        distance = point_to_aabb_distance(
            point,
            minimum,
            maximum,
        )

        minimum_distance = min(
            minimum_distance,
            distance,
        )

        if minimum_distance == 0.0:
            return 0.0

    # Each interval has a fixed relationship to the box faces.
    for index in range(len(parameters) - 1):

        left = parameters[index]
        right = parameters[index + 1]

        midpoint = (left + right) / 2.0

        midpoint_position = interpolate_point(
            start,
            end,
            midpoint,
        )

        active_axes = []

        for axis in range(3):

            coordinate = midpoint_position[axis]

            if coordinate < minimum[axis]:

                residual = coordinate - minimum[axis]

                active_axes.append(
                    (direction[axis], residual)
                )

            elif coordinate > maximum[axis]:

                residual = coordinate - maximum[axis]

                active_axes.append(
                    (direction[axis], residual)
                )

        # No active axes means the segment is inside the box.
        if not active_axes:
            return 0.0

        # Minimize the squared distance inside this interval.
        quadratic = math.fsum(
            delta * delta
            for delta, _ in active_axes
        )

        linear = math.fsum(
            delta * residual
            for delta, residual in active_axes
        )

        if quadratic == 0.0:
            continue

        stationary_t = midpoint - linear / quadratic

        if left <= stationary_t <= right:

            point = interpolate_point(
                start,
                end,
                stationary_t,
            )

            distance = point_to_aabb_distance(
                point,
                minimum,
                maximum,
            )

            minimum_distance = min(
                minimum_distance,
                distance,
            )

            if minimum_distance == 0.0:
                return 0.0

    return minimum_distance


# ============================================================
# Strict obstacle interior intersection
# ============================================================

def segment_intersects_box_interior(
    start: Point,
    end: Point,
    minimum: Point,
    maximum: Point,
) -> bool:
    """
    Determine whether the segment enters the strict interior
    of an axis-aligned box.

    Contact with a face, edge, or corner alone is not considered
    an interior intersection.

    This supports collision handling when required clearance
    is zero.
    """

    t_enter = 0.0
    t_exit = 1.0

    for axis in range(3):

        lower = minimum[axis]
        upper = maximum[axis]

        # A degenerate box has no strict 3D interior.
        if lower >= upper:
            return False

        origin = start[axis]
        delta = end[axis] - origin

        if delta == 0.0:

            if not lower < origin < upper:
                return False

            continue

        t1 = (lower - origin) / delta
        t2 = (upper - origin) / delta

        axis_enter = min(t1, t2)
        axis_exit = max(t1, t2)

        t_enter = max(t_enter, axis_enter)
        t_exit = min(t_exit, axis_exit)

        if t_enter >= t_exit:
            return False

    return t_enter < t_exit


# ============================================================
# Obstacle clearance calculations
# ============================================================

def segment_min_clearance(
    start: Point,
    end: Point,
    obstacles: Sequence[Obstacle],
) -> float:
    """Find the minimum clearance of a segment from all obstacles."""

    minimum_clearance = math.inf

    for obstacle in obstacles:

        clearance = segment_to_aabb_distance(
            start,
            end,
            obstacle.minimum,
            obstacle.maximum,
        )

        minimum_clearance = min(
            minimum_clearance,
            clearance,
        )

        if minimum_clearance == 0.0:
            return 0.0

    return minimum_clearance


def route_min_clearance(
    waypoints: Sequence[Point],
    obstacles: Sequence[Obstacle],
) -> float:
    """Find the minimum clearance along an entire route."""

    if not waypoints:
        raise ValueError(
            "Clearance cannot be calculated for an empty route."
        )

    if not obstacles:
        return math.inf

    # Support a single-point calculation when needed internally.
    if len(waypoints) == 1:

        return min(
            point_to_aabb_distance(
                waypoints[0],
                obstacle.minimum,
                obstacle.maximum,
            )
            for obstacle in obstacles
        )

    minimum_clearance = math.inf

    for index in range(len(waypoints) - 1):

        clearance = segment_min_clearance(
            waypoints[index],
            waypoints[index + 1],
            obstacles,
        )

        minimum_clearance = min(
            minimum_clearance,
            clearance,
        )

        if minimum_clearance == 0.0:
            return 0.0

    return minimum_clearance