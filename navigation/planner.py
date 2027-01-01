"""
Deterministic 3D route generation.

Combines geometry-aware A* search, obstacle-aware corridor
generation, alternative waypoint routing, and path simplification.

The planner generates candidates. Final acceptance remains
the responsibility of the independent route validator.
"""

import math
import heapq

from itertools import product
from typing import Sequence

from .scene import Scene, Point, EPSILON

from .geometry import (
    euclidean_distance,
    segment_min_clearance,
)

from .validator import (
    MAX_WAYPOINTS,
    RouteValidation,
    segment_is_traversable,
    validate_route,
)

from .route_selection import rank_routes


# ============================================================
# Planner configuration
# ============================================================

PLANNING_STRATEGIES = (
    "direct",
    "shortest",
    "clearance",
    "diverse",
    "refined",
)

MAX_AXIS_POINTS = 18

MAX_SEARCH_NODES = 5000

MAX_RETURNED_CANDIDATES = 24

MAX_PLANNING_ATTEMPTS = 12

NEIGHBOUR_OFFSETS = tuple(
    offset
    for offset in product((-1, 0, 1), repeat=3)
    if offset != (0, 0, 0)
)

Node = tuple[int, int, int]

Route = tuple[Point, ...]

NavigationAxes = tuple[
    tuple[float, ...],
    tuple[float, ...],
    tuple[float, ...],
]


# ============================================================
# Utility functions
# ============================================================

def evenly_spaced(
    values: Sequence,
    limit: int,
) -> list:
    """Select representative values without random sampling."""

    if limit <= 0:

        return []

    if len(values) <= limit:

        return list(values)

    if limit == 1:

        return [values[len(values) // 2]]

    return [
        values[
            round(
                index * (len(values) - 1)
                / (limit - 1)
            )
        ]
        for index in range(limit)
    ]


def normalize_route(
    waypoints: Sequence[Point],
) -> Route:
    """Remove consecutive duplicate waypoints."""

    normalized = []

    for point in waypoints:

        point = tuple(point)

        if not normalized or point != normalized[-1]:

            normalized.append(point)

    # A zero-distance route still requires two waypoints.
    if len(normalized) == 1:

        normalized.append(normalized[0])

    return tuple(normalized)


# ============================================================
# Geometry-aware navigation coordinates
# ============================================================

def build_axis_coordinates(
    scene: Scene,
    axis: int,
    required_clearance: float,
    refinement: int = 0,
) -> tuple[float, ...]:
    """
    Construct navigation coordinates for a single axis.

    Important coordinates include:
    - Scene boundaries.
    - Start and goal.
    - Clearance-adjusted obstacle faces.
    - Additional interior navigation coordinates.
    """

    lower = scene.bounds.minimum[axis]

    upper = scene.bounds.maximum[axis]

    if axis == 2:

        upper = min(
            upper,
            scene.max_altitude,
        )

    if lower > upper:

        return ()

    mandatory = {
        lower,
        upper,
        scene.start[axis],
        scene.goal[axis],
    }

    critical = set()

    supplementary = set()

    # Clearance-adjusted obstacle boundaries.
    for obstacle in scene.obstacles:

        obstacle_lower = obstacle.minimum[axis]

        obstacle_upper = obstacle.maximum[axis]

        candidates = (
            obstacle_lower - required_clearance,
            obstacle_upper + required_clearance,
        )

        for coordinate in candidates:

            if lower <= coordinate <= upper:

                critical.add(coordinate)

    # Add uniformly distributed interior coordinates.
    divisions = (
        4 if refinement == 0
        else 6 if refinement == 1
        else 8
    )

    extent = upper - lower

    if extent > 0:

        for index in range(1, divisions):

            coordinate = (
                lower
                + extent * index / divisions
            )

            supplementary.add(coordinate)

    # Additional points around important boundaries.
    if refinement > 0:

        offset = extent / (
            12 if refinement == 1 else 16
        )

        for coordinate in critical:

            for value in (
                coordinate - offset,
                coordinate + offset,
            ):

                if lower <= value <= upper:

                    supplementary.add(value)

    # Preserve mandatory coordinates.
    selected = set(mandatory)

    critical = sorted(
        critical - selected
    )

    remaining = (
        MAX_AXIS_POINTS - len(selected)
    )

    selected.update(
        evenly_spaced(
            critical,
            remaining,
        )
    )

    supplementary = sorted(
        supplementary - selected
    )

    remaining = (
        MAX_AXIS_POINTS - len(selected)
    )

    selected.update(
        evenly_spaced(
            supplementary,
            remaining,
        )
    )

    return tuple(sorted(selected))


def build_navigation_axes(
    scene: Scene,
    required_clearance: float,
    refinement: int = 0,
) -> NavigationAxes:
    """Build the implicit three-dimensional search graph."""

    return tuple(
        build_axis_coordinates(
            scene,
            axis,
            required_clearance,
            refinement,
        )
        for axis in range(3)
    )


def node_to_point(
    node: Node,
    axes: NavigationAxes,
) -> Point:
    """Convert graph indices into physical 3D coordinates."""

    return (
        axes[0][node[0]],
        axes[1][node[1]],
        axes[2][node[2]],
    )


def point_to_node(
    point: Point,
    axes: NavigationAxes,
) -> Node:
    """Convert a physical navigation point into graph indices."""

    return (
        axes[0].index(point[0]),
        axes[1].index(point[1]),
        axes[2].index(point[2]),
    )


# ============================================================
# Graph neighbour generation
# ============================================================

def generate_neighbours(
    node: Node,
    axes: NavigationAxes,
):
    """Yield valid neighbouring graph indices."""

    for dx, dy, dz in NEIGHBOUR_OFFSETS:

        neighbour = (
            node[0] + dx,
            node[1] + dy,
            node[2] + dz,
        )

        if all(
            0 <= neighbour[axis] < len(axes[axis])
            for axis in range(3)
        ):

            yield neighbour


# ============================================================
# A* path reconstruction
# ============================================================

def reconstruct_path(
    parents: dict[Node, Node],
    current: Node,
    axes: NavigationAxes,
) -> Route:
    """Reconstruct a route after reaching the goal."""

    path = [
        node_to_point(
            current,
            axes,
        )
    ]

    while current in parents:

        current = parents[current]

        path.append(
            node_to_point(
                current,
                axes,
            )
        )

    path.reverse()

    return normalize_route(path)


# ============================================================
# Three-dimensional A* search
# ============================================================

def astar_path(
    scene: Scene,
    axes: NavigationAxes,
    start: Point,
    goal: Point,
    required_clearance: float,
    max_search_nodes: int = MAX_SEARCH_NODES,
) -> Route | None:
    """
    Perform bounded geometry-aware A* pathfinding.

    Every explored graph connection is checked using
    continuous segment validation.
    """

    if not all(axes):

        return None

    if not segment_is_traversable(
        scene,
        start,
        start,
        required_clearance,
    ):

        return None

    if not segment_is_traversable(
        scene,
        goal,
        goal,
        required_clearance,
    ):

        return None

    direct_distance = euclidean_distance(
        start,
        goal,
    )

    if direct_distance > scene.max_distance + EPSILON:

        return None

    # Direct movement is optimal when it is valid.
    if segment_is_traversable(
        scene,
        start,
        goal,
        required_clearance,
    ):

        return normalize_route(
            (start, goal)
        )

    start_node = point_to_node(
        start,
        axes,
    )

    goal_node = point_to_node(
        goal,
        axes,
    )

    open_heap = [
        (
            direct_distance,
            direct_distance,
            0.0,
            start_node,
        )
    ]

    costs = {
        start_node: 0.0
    }

    parents = {}

    closed = set()

    edge_cache = {}

    expanded_nodes = 0

    while (
        open_heap
        and expanded_nodes < max_search_nodes
    ):

        _, _, current_cost, current = heapq.heappop(
            open_heap
        )

        if current in closed:

            continue

        if current_cost != costs.get(current):

            continue

        if current == goal_node:

            return reconstruct_path(
                parents,
                current,
                axes,
            )

        closed.add(current)

        expanded_nodes += 1

        current_point = node_to_point(
            current,
            axes,
        )

        for neighbour in generate_neighbours(
            current,
            axes,
        ):

            if neighbour in closed:

                continue

            neighbour_point = node_to_point(
                neighbour,
                axes,
            )

            edge_length = euclidean_distance(
                current_point,
                neighbour_point,
            )

            new_cost = current_cost + edge_length

            if new_cost >= costs.get(
                neighbour,
                math.inf,
            ):

                continue

            heuristic = euclidean_distance(
                neighbour_point,
                goal,
            )

            # Lower-bound distance pruning.
            if (
                new_cost + heuristic
                > scene.max_distance + EPSILON
            ):

                continue

            edge_key = (
                min(current, neighbour),
                max(current, neighbour),
            )

            if edge_key not in edge_cache:

                edge_cache[edge_key] = (
                    segment_is_traversable(
                        scene,
                        current_point,
                        neighbour_point,
                        required_clearance,
                    )
                )

            if not edge_cache[edge_key]:

                continue

            costs[neighbour] = new_cost

            parents[neighbour] = current

            estimated_cost = (
                new_cost + heuristic
            )

            heapq.heappush(
                open_heap,
                (
                    estimated_cost,
                    heuristic,
                    new_cost,
                    neighbour,
                ),
            )

    return None


# ============================================================
# Validated path simplification
# ============================================================

def simplify_path(
    scene: Scene,
    waypoints: Route,
    required_clearance: float,
) -> Route:
    """
    Remove unnecessary intermediate waypoints.

    Every shortcut is independently checked for continuous
    spatial validity before it is accepted.
    """

    if len(waypoints) <= 2:

        return normalize_route(waypoints)

    simplified = [
        waypoints[0]
    ]

    current_index = 0

    last_index = len(waypoints) - 1

    while current_index < last_index:

        next_index = current_index + 1

        # Find the furthest reachable waypoint.
        for candidate_index in range(
            last_index,
            current_index,
            -1,
        ):

            if segment_is_traversable(
                scene,
                waypoints[current_index],
                waypoints[candidate_index],
                required_clearance,
            ):

                next_index = candidate_index

                break

        simplified.append(
            waypoints[next_index]
        )

        current_index = next_index

    return normalize_route(simplified)


# ============================================================
# Main direction and obstacle-aware corridors
# ============================================================

def dominant_axis(
    scene: Scene,
) -> int:
    """Find the axis with the greatest start-to-goal movement."""

    return max(
        range(3),
        key=lambda axis: abs(
            scene.goal[axis]
            - scene.start[axis]
        ),
    )


def corridor_positions(
    scene: Scene,
    axis: int,
) -> tuple[float, float]:
    """
    Calculate entry and exit positions around obstacles
    along the dominant travel direction.
    """

    start_position = scene.start[axis]

    goal_position = scene.goal[axis]

    lower = min(
        start_position,
        goal_position,
    )

    upper = max(
        start_position,
        goal_position,
    )

    relevant_obstacles = [
        obstacle
        for obstacle in scene.obstacles
        if (
            obstacle.maximum[axis] >= lower
            and obstacle.minimum[axis] <= upper
        )
    ]

    if relevant_obstacles:

        entry = max(
            lower,
            min(
                obstacle.minimum[axis]
                for obstacle in relevant_obstacles
            ) - scene.clearance,
        )

        exit_position = min(
            upper,
            max(
                obstacle.maximum[axis]
                for obstacle in relevant_obstacles
            ) + scene.clearance,
        )

    else:

        extent = upper - lower

        entry = lower + extent / 3.0

        exit_position = (
            lower + 2.0 * extent / 3.0
        )

    if start_position > goal_position:

        return exit_position, entry

    return entry, exit_position


def generate_corridor_routes(
    scene: Scene,
    axes: NavigationAxes,
) -> list[Route]:
    """
    Generate alternative piecewise-linear corridors
    through different regions of the operating space.

    This produces horizontal, vertical, and combined
    three-dimensional detours without hard-coded scenes.
    """

    if not all(axes):

        return []

    axis = dominant_axis(scene)

    transverse_axes = [
        index
        for index in range(3)
        if index != axis
    ]

    first_axis = transverse_axes[0]

    second_axis = transverse_axes[1]

    entry, exit_position = corridor_positions(
        scene,
        axis,
    )

    corridor_styles = (
        (
            scene.start[axis],
            scene.goal[axis],
        ),
        (
            entry,
            exit_position,
        ),
    )

    routes = []

    seen = set()

    for first_value, second_value in product(
        axes[first_axis],
        axes[second_axis],
    ):

        for entry_position, leave_position in corridor_styles:

            first_waypoint = list(
                scene.start
            )

            second_waypoint = list(
                scene.goal
            )

            first_waypoint[axis] = entry_position

            second_waypoint[axis] = leave_position

            first_waypoint[first_axis] = first_value
            second_waypoint[first_axis] = first_value

            first_waypoint[second_axis] = second_value
            second_waypoint[second_axis] = second_value

            route = normalize_route(
                (
                    scene.start,
                    tuple(first_waypoint),
                    tuple(second_waypoint),
                    scene.goal,
                )
            )

            if route in seen:

                continue

            seen.add(route)

            routes.append(route)

    return routes


# ============================================================
# Clearance-oriented search
# ============================================================

def clearance_search_target(
    scene: Scene,
    attempt: int,
) -> float:
    """
    Select a stricter clearance target for clearance-oriented
    A* exploration.

    Endpoint clearance provides an upper bound on the
    achievable minimum clearance of any complete route.
    """

    start_clearance = segment_min_clearance(
        scene.start,
        scene.start,
        scene.obstacles,
    )

    goal_clearance = segment_min_clearance(
        scene.goal,
        scene.goal,
        scene.obstacles,
    )

    upper_bound = min(
        start_clearance,
        goal_clearance,
    )

    if not math.isfinite(upper_bound):

        return scene.clearance

    if upper_bound <= scene.clearance:

        return scene.clearance

    fractions = (
        0.50,
        0.75,
        0.90,
        0.25,
    )

    fraction = fractions[
        (attempt - 1) % len(fractions)
    ]

    return (
        scene.clearance
        + fraction
        * (upper_bound - scene.clearance)
    )


# ============================================================
# Alternative routes through forced navigation points
# ============================================================

def generate_via_routes(
    scene: Scene,
    axes: NavigationAxes,
    attempt: int,
    limit: int = 2,
) -> list[Route]:
    """
    Explore routes passing through alternative intermediate
    navigation points.

    Separate A* searches preserve the selected intermediate
    point even during path simplification.
    """

    if not all(axes):

        return []

    axis = dominant_axis(scene)

    midpoint = tuple(
        scene.start[index]
        + (
            scene.goal[index]
            - scene.start[index]
        ) / 2.0
        for index in range(3)
    )

    middle_coordinate = min(
        axes[axis],
        key=lambda value: abs(
            value - midpoint[axis]
        ),
    )

    transverse_axes = [
        index
        for index in range(3)
        if index != axis
    ]

    first_axis = transverse_axes[0]

    second_axis = transverse_axes[1]

    via_points = []

    for first_value, second_value in product(
        axes[first_axis],
        axes[second_axis],
    ):

        point = list(midpoint)

        point[axis] = middle_coordinate

        point[first_axis] = first_value

        point[second_axis] = second_value

        via = tuple(point)

        if via in (
            scene.start,
            scene.goal,
        ):

            continue

        lower_bound = (
            euclidean_distance(
                scene.start,
                via,
            )
            + euclidean_distance(
                via,
                scene.goal,
            )
        )

        if lower_bound > scene.max_distance + EPSILON:

            continue

        if not segment_is_traversable(
            scene,
            via,
            via,
        ):

            continue

        via_points.append(via)

    # Prefer points farther from the central trajectory.
    via_points.sort(
        key=lambda point: (
            -euclidean_distance(
                point,
                midpoint,
            ),
            point,
        )
    )

    if not via_points:

        return []

    offset = (
        (attempt - 1) * limit
    ) % len(via_points)

    selected_points = (
        via_points[offset:]
        + via_points[:offset]
    )[:limit]

    routes = []

    for via in selected_points:

        first_path = astar_path(
            scene,
            axes,
            scene.start,
            via,
            scene.clearance,
        )

        if first_path is None:

            continue

        second_path = astar_path(
            scene,
            axes,
            via,
            scene.goal,
            scene.clearance,
        )

        if second_path is None:

            continue

        first_path = simplify_path(
            scene,
            first_path,
            scene.clearance,
        )

        second_path = simplify_path(
            scene,
            second_path,
            scene.clearance,
        )

        combined = normalize_route(
            first_path
            + second_path[1:]
        )

        if len(combined) <= MAX_WAYPOINTS:

            routes.append(combined)

    return routes


# ============================================================
# Candidate pool management
# ============================================================

def prepare_candidate_pool(
    scene: Scene,
    candidates: Sequence[Route],
    preference: str,
) -> list[Route]:
    """
    Screen internally generated candidates and retain a
    bounded, quality-oriented and diverse candidate pool.

    The agent will independently validate every candidate
    returned by the planner before accepting it.
    """

    seen = set()

    valid_candidates: list[RouteValidation] = []

    for candidate in candidates:

        candidate = normalize_route(candidate)

        if candidate in seen:

            continue

        seen.add(candidate)

        result = validate_route(
            scene,
            candidate,
        )

        if result.valid:

            valid_candidates.append(result)

    ranked = rank_routes(
        valid_candidates,
        preference,
    )

    if not ranked:

        return []

    selected = {}

    def add_candidate(
        route: RouteValidation,
    ) -> None:

        if len(selected) < MAX_RETURNED_CANDIDATES:

            selected.setdefault(
                route.waypoints,
                route,
            )

    # Preserve the highest-ranked candidates.
    for route in ranked[:8]:

        add_candidate(route)

    # Preserve geometric extremes on every axis.
    for axis in range(3):

        lowest = min(
            ranked,
            key=lambda route: min(
                point[axis]
                for point in route.waypoints
            ),
        )

        highest = max(
            ranked,
            key=lambda route: max(
                point[axis]
                for point in route.waypoints
            ),
        )

        add_candidate(lowest)

        add_candidate(highest)

    # Preserve representative alternatives across
    # the complete ranked candidate pool.
    for route in evenly_spaced(
        ranked,
        MAX_RETURNED_CANDIDATES,
    ):

        add_candidate(route)

    # Fill unused capacity with remaining candidates.
    for route in ranked:

        add_candidate(route)

        if len(selected) >= MAX_RETURNED_CANDIDATES:

            break

    return list(selected.keys())


# ============================================================
# Main route generator
# ============================================================

def generate_routes(
    scene: Scene,
    strategy: str = "shortest",
    attempt: int = 1,
) -> list[Route]:
    """
    Generate deterministic candidate routes for one
    agent-controlled planning attempt.

    Supported strategies:
        direct
        shortest
        clearance
        diverse
        refined

    Planning budgets and final acceptance are controlled
    by the agent orchestration layer.
    """

    if strategy not in PLANNING_STRATEGIES:

        raise ValueError(
            f"Unsupported planning strategy: {strategy}"
        )

    if (
        isinstance(attempt, bool)
        or not isinstance(attempt, int)
        or not 1 <= attempt <= MAX_PLANNING_ATTEMPTS
    ):

        raise ValueError(
            f"attempt must be between 1 and "
            f"{MAX_PLANNING_ATTEMPTS}."
        )

    # The direct strategy intentionally returns a candidate
    # even if an obstacle may invalidate it.
    # The independent validator reports the failure.
    if strategy == "direct":

        return [
            normalize_route(
                (
                    scene.start,
                    scene.goal,
                )
            )
        ]

    # Prevent expensive searches from invalid endpoints.
    if not segment_is_traversable(
        scene,
        scene.start,
        scene.start,
    ):

        return []

    if not segment_is_traversable(
        scene,
        scene.goal,
        scene.goal,
    ):

        return []

    refinement = min(
        2,
        (attempt - 1) // 4,
    )

    if strategy == "diverse":

        refinement = max(
            refinement,
            1,
        )

    elif strategy == "refined":

        refinement = 2

    required_clearance = scene.clearance

    if strategy == "clearance":

        required_clearance = (
            clearance_search_target(
                scene,
                attempt,
            )
        )

    axes = build_navigation_axes(
        scene,
        required_clearance,
        refinement,
    )

    candidates = []

    # Primary A* route.
    primary_path = astar_path(
        scene,
        axes,
        scene.start,
        scene.goal,
        required_clearance,
    )

    if primary_path is not None:

        candidates.append(
            simplify_path(
                scene,
                primary_path,
                required_clearance,
            )
        )

    # Always generate alternative corridors using
    # the actual scene requirements.
    base_axes = build_navigation_axes(
        scene,
        scene.clearance,
        refinement,
    )

    candidates.extend(
        generate_corridor_routes(
            scene,
            base_axes,
        )
    )

    # Additional searches for diverse route shapes.
    if strategy in (
        "diverse",
        "refined",
    ):

        candidates.extend(
            generate_via_routes(
                scene,
                base_axes,
                attempt,
            )
        )

    preference = (
        "clearance"
        if strategy == "clearance"
        else scene.preference
    )

    return prepare_candidate_pool(
        scene,
        candidates,
        preference,
    )