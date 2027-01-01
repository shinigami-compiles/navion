"""
Deterministic route distinctness, selection, and ranking.

Implements the assignment's sampling interval, distinctness
threshold, route count limit, and ranking tie-break rules.
"""

import math

from itertools import combinations, product
from typing import Sequence

from .scene import Point, VALID_PREFERENCES

from .geometry import (
    euclidean_distance,
    interpolate_point,
)

from .validator import RouteValidation


# ============================================================
# Assignment constants
# ============================================================

SAMPLING_INTERVAL = 0.02

MAX_ROUTE_SAMPLES = 50_001

MAX_SELECTION_CANDIDATES = 512

MAX_CACHED_ROUTE_SAMPLES = 500_000

MAX_SELECTION_WORK = 50_000_000


DISTINCTNESS_THRESHOLD = 1.5

RANKING_TOLERANCE = 0.001

MAX_ROUTES = 3


class RouteSelectionLimitError(RuntimeError):
    """Raised when route selection exceeds a resource limit."""


class _SelectionWorkBudget:
    """Bound cumulative selection work without changing ranking."""

    def __init__(self):
        self.remaining = MAX_SELECTION_WORK

    def consume(self, units: int = 1) -> None:

        self.remaining -= units

        if self.remaining < 0:
            raise RouteSelectionLimitError(
                "Route selection exceeded its comparison work budget."
            )


# Spatial hashing offsets for adjacent three-dimensional cells.
NEIGHBOUR_OFFSETS = tuple(
    product((-1, 0, 1), repeat=3)
)


# ============================================================
# Route sampling
# ============================================================

def sample_route(
    waypoints: Sequence[Point],
    interval: float = SAMPLING_INTERVAL,
) -> tuple[Point, ...]:
    """
    Sample a piecewise-linear route at fixed cumulative
    travel-distance intervals.

    The start and goal are always included.

    Sampling continues uniformly across waypoint boundaries.
    """

    if not math.isfinite(interval) or interval <= 0:
        raise ValueError(
            "Sampling interval must be finite and positive."
        )

    if not waypoints:
        return ()

    samples = [tuple(waypoints[0])]

    travelled = 0.0

    sample_index = 1

    for index in range(len(waypoints) - 1):

        start = waypoints[index]
        end = waypoints[index + 1]

        segment_length = euclidean_distance(
            start,
            end,
        )

        if segment_length == 0.0:
            continue

        segment_end = travelled + segment_length


        if (
            not math.isfinite(segment_end)
            or segment_end > (MAX_ROUTE_SAMPLES - 1) * interval
        ):
            raise RouteSelectionLimitError(
                f"Route sampling exceeds the supported limit "
                f"of {MAX_ROUTE_SAMPLES:,} points."
            )


        while True:

            target_distance = sample_index * interval

            if target_distance > segment_end:
                break

            if sample_index >= MAX_ROUTE_SAMPLES:
                raise RouteSelectionLimitError(
                    f"Route sampling exceeds the supported limit "
                    f"of {MAX_ROUTE_SAMPLES:,} points."
                )

            distance_on_segment = (
                target_distance - travelled
            )

            if distance_on_segment < 0.0:

                sample_index += 1

                continue

            t = min(
                1.0,
                max(
                    0.0,
                    distance_on_segment / segment_length,
                ),
            )

            point = interpolate_point(
                start,
                end,
                t,
            )

            samples.append(point)

            sample_index += 1

        travelled = segment_end

    goal = tuple(waypoints[-1])

    if samples[-1] != goal:

        if len(samples) >= MAX_ROUTE_SAMPLES:
            raise RouteSelectionLimitError(
                f"Route sampling exceeds the supported limit "
                f"of {MAX_ROUTE_SAMPLES:,} points."
            )

        samples.append(goal)

    return tuple(samples)


# ============================================================
# Spatial hashing
# ============================================================

def spatial_cell(
    point: Point,
    cell_size: float,
) -> tuple[int, int, int]:
    """Return the spatial-grid cell containing a 3D point."""

    return (
        math.floor(point[0] / cell_size),
        math.floor(point[1] / cell_size),
        math.floor(point[2] / cell_size),
    )


def build_spatial_index(
    samples: Sequence[Point],
    cell_size: float,
) -> dict:
    """Organize sampled points into spatial hash buckets."""

    spatial_index = {}

    for point in samples:

        cell = spatial_cell(
            point,
            cell_size,
        )

        spatial_index.setdefault(
            cell,
            [],
        ).append(point)

    return spatial_index


# ============================================================
# Sampled route distinctness
# ============================================================

def has_separated_point(
    source_samples: Sequence[Point],
    target_index: dict,
    threshold: float,
    budget: _SelectionWorkBudget | None = None,
) -> bool:
    """
    Determine whether at least one sampled source point
    is at least threshold metres from every sampled
    target point.

    Spatial hashing avoids unnecessary comparisons with
    distant target points.
    """

    if budget is None:
        budget = _SelectionWorkBudget()

    threshold_squared = threshold * threshold

    for source in source_samples:

        budget.consume(1 + len(NEIGHBOUR_OFFSETS))

        cell = spatial_cell(
            source,
            threshold,
        )

        nearby_point_found = False

        for dx, dy, dz in NEIGHBOUR_OFFSETS:

            neighbour = (
                cell[0] + dx,
                cell[1] + dy,
                cell[2] + dz,
            )

            target_points = target_index.get(
                neighbour,
                (),
            )

            for target in target_points:

                budget.consume()

                distance_squared = (
                    (source[0] - target[0]) ** 2
                    + (source[1] - target[1]) ** 2
                    + (source[2] - target[2]) ** 2
                )

                # Exactly the threshold is considered distinct.
                if distance_squared < threshold_squared:

                    nearby_point_found = True

                    break

            if nearby_point_found:
                break

        if not nearby_point_found:

            return True

    return False


def are_routes_distinct(
    route_a: Sequence[Point],
    route_b: Sequence[Point],
    threshold: float = DISTINCTNESS_THRESHOLD,
    interval: float = SAMPLING_INTERVAL,
) -> bool:
    """
    Compare two routes using the assignment's sampled
    bidirectional distinctness criterion.

    Routes are distinct if at least one sampled point
    on either route is at least threshold metres away
    from every sampled point of the other route.
    """

    if not math.isfinite(threshold) or threshold <= 0:

        raise ValueError(
            "Distinctness threshold must be finite "
            "and greater than zero."
        )

    if not route_a or not route_b:

        return False

    samples_a = sample_route(
        route_a,
        interval,
    )

    samples_b = sample_route(
        route_b,
        interval,
    )

    index_a = build_spatial_index(
        samples_a,
        threshold,
    )

    index_b = build_spatial_index(
        samples_b,
        threshold,
    )

    budget = _SelectionWorkBudget()

    a_to_b = has_separated_point(
        samples_a,
        index_b,
        threshold,
        budget,
    )

    b_to_a = has_separated_point(
        samples_b,
        index_a,
        threshold,
        budget,
    )

    return a_to_b or b_to_a


# ============================================================
# Ranking utilities
# ============================================================

def primary_metric(
    route: RouteValidation,
    preference: str,
) -> float:
    """
    Return the primary metric using ascending sort order.

    Greatest-clearance preference is converted into
    ascending order by negating the clearance.
    """

    if preference == "shortest":

        return route.length_m

    return -route.min_clearance_m


def secondary_sort_key(
    route: RouteValidation,
    preference: str,
) -> tuple:
    """Return the exact secondary ranking criteria."""

    if preference == "shortest":

        secondary_metric = -route.min_clearance_m

    else:

        secondary_metric = route.length_m

    return (
        secondary_metric,
        len(route.waypoints),
        route.waypoints,
    )


def metrics_are_tied(
    first: float,
    second: float,
) -> bool:
    """
    Determine whether two primary metric values are tied.

    Equal infinite clearance values are also supported
    for scenes without obstacles.
    """

    if first == second:

        return True

    return (
        abs(first - second)
        <= RANKING_TOLERANCE
    )


# ============================================================
# Deterministic route ranking
# ============================================================

def rank_routes(
    routes: Sequence[RouteValidation],
    preference: str,
) -> list[RouteValidation]:
    """
    Rank only valid routes according to the assignment.

    Shortest:
        1. Minimum length.
        2. Greater minimum clearance.
        3. Fewer waypoints.
        4. Lexicographical waypoint order.

    Clearance:
        1. Greater minimum clearance.
        2. Shorter length.
        3. Fewer waypoints.
        4. Lexicographical waypoint order.

    Nearly equal primary metrics are grouped using
    the best primary metric in each group as its anchor.
    """

    if preference not in VALID_PREFERENCES:

        raise ValueError(
            f"Unsupported route preference: {preference}"
        )

    valid_routes = [
        route
        for route in routes
        if route.valid
    ]

    ordered = sorted(
        valid_routes,
        key=lambda route: (
            primary_metric(
                route,
                preference,
            ),
            route.waypoints,
        ),
    )

    ranked = []

    index = 0

    while index < len(ordered):

        anchor = primary_metric(
            ordered[index],
            preference,
        )

        tied_group = [ordered[index]]

        index += 1

        while index < len(ordered):

            current_metric = primary_metric(
                ordered[index],
                preference,
            )

            if not metrics_are_tied(
                anchor,
                current_metric,
            ):
                break

            tied_group.append(
                ordered[index]
            )

            index += 1

        tied_group.sort(
            key=lambda route: secondary_sort_key(
                route,
                preference,
            )
        )

        ranked.extend(tied_group)

    return ranked


# ============================================================
# Select pairwise-distinct valid routes
# ============================================================

def select_distinct_routes(
    routes: Sequence[RouteValidation],
    preference: str,
    max_routes: int = MAX_ROUTES,
) -> list[RouteValidation]:
    """
    Select the largest possible pairwise-distinct route
    set, up to the assignment's maximum of three routes.

    Among equally sized feasible route sets, prefer
    better-ranked routes.

    Sampling and pairwise distinctness results are cached
    during the selection operation.
    """

    if (
        isinstance(max_routes, bool)
        or not isinstance(max_routes, int)
        or not 1 <= max_routes <= MAX_ROUTES
    ):

        raise ValueError(
            f"max_routes must be between 1 and {MAX_ROUTES}."
        )


    if len(routes) > MAX_SELECTION_CANDIDATES:
        raise RouteSelectionLimitError(
            f"Route selection supports at most "
            f"{MAX_SELECTION_CANDIDATES} candidates."
        )

    ranked = rank_routes(
        routes,
        preference,
    )

    unique_routes = []

    seen_waypoints = set()

    # Remove exact duplicate waypoint sequences first.
    for route in ranked:

        if route.waypoints in seen_waypoints:
            continue

        seen_waypoints.add(route.waypoints)

        unique_routes.append(route)

    if not unique_routes:

        return []

    sample_cache = {}

    spatial_index_cache = {}

    comparison_cache = {}

    cached_sample_count = 0

    budget = _SelectionWorkBudget()

    def get_route_samples(index: int):

        nonlocal cached_sample_count

        if index not in sample_cache:

            samples = sample_route(
                unique_routes[index].waypoints
            )

            if (
                cached_sample_count + len(samples)
                > MAX_CACHED_ROUTE_SAMPLES
            ):
                raise RouteSelectionLimitError(
                    "Route selection exceeded its aggregate sample budget."
                )

            cached_sample_count += len(samples)

            sample_cache[index] = samples

            spatial_index_cache[index] = (
                build_spatial_index(
                    samples,
                    DISTINCTNESS_THRESHOLD,
                )
            )

        return sample_cache[index]

    def pair_is_distinct(
        first: int,
        second: int,
    ) -> bool:

        key = (
            min(first, second),
            max(first, second),
        )

        if key in comparison_cache:

            return comparison_cache[key]

        samples_a = get_route_samples(first)

        samples_b = get_route_samples(second)

        a_to_b = has_separated_point(
            samples_a,
            spatial_index_cache[second],
            DISTINCTNESS_THRESHOLD,
            budget,
        )

        b_to_a = has_separated_point(
            samples_b,
            spatial_index_cache[first],
            DISTINCTNESS_THRESHOLD,
            budget,
        )

        distinct = a_to_b or b_to_a

        comparison_cache[key] = distinct

        return distinct

    largest_size = min(
        max_routes,
        len(unique_routes),
    )

    # First search for a distinct set of three.
    # If none exists, search for two, then one.
    for size in range(largest_size, 0, -1):

        for selected_indices in combinations(
            range(len(unique_routes)),
            size,
        ):

            budget.consume()

            all_distinct = all(
                pair_is_distinct(first, second)
                for first, second in combinations(
                    selected_indices,
                    2,
                )
            )

            if all_distinct:

                selected = [
                    unique_routes[index]
                    for index in selected_indices
                ]

                return rank_routes(
                    selected,
                    preference,
                )

    return []