"""
Scene models, input validation, and constraint management.

This module is independent of the LLM and provides the
shared data structures used by the navigation engine.
"""

import json
import math
import re

from dataclasses import dataclass
from pathlib import Path
from typing import Any


# Shared data types
Point = tuple[float, float, float]

VALID_PREFERENCES = ("shortest", "clearance")

EPSILON = 1e-6

MAX_SCENE_OBSTACLES = 25

MAX_SCENE_VALUE_MAGNITUDE = 1_000_000.0

MAX_IDENTIFIER_LENGTH = 128


class SceneError(ValueError):
    """Raised when scene data or constraint updates are malformed."""


class SceneLimitError(SceneError):
    """Raised when a scene exceeds configured resource limits."""


@dataclass(frozen=True, slots=True)
class Bounds:
    minimum: Point
    maximum: Point


@dataclass(frozen=True, slots=True)
class Obstacle:
    id: str
    minimum: Point
    maximum: Point


@dataclass(frozen=True, slots=True)
class Scene:
    id: str
    bounds: Bounds
    start: Point
    goal: Point
    max_altitude: float
    max_distance: float
    clearance: float
    obstacles: tuple[Obstacle, ...]
    preference: str


# ============================================================
# Basic input validation
# ============================================================

def validate_number(value: Any, field_name: str) -> float:
    """Validate and convert a finite numerical value."""

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise SceneError(f"{field_name} must be a number.")

    try:
        number = float(value)
    except (ValueError, OverflowError, TypeError) as exc:
        raise SceneError(
            f"{field_name} contains an invalid numerical value."
        ) from exc

    if not math.isfinite(number):
        raise SceneError(f"{field_name} must be finite.")

    return number


def validate_scene_number(
    value: Any,
    field_name: str,
) -> float:
    """Validate a finite number within the supported scene range."""

    number = validate_number(value, field_name)

    if abs(number) > MAX_SCENE_VALUE_MAGNITUDE:
        raise SceneLimitError(
            f"{field_name} exceeds the supported magnitude of "
            f"{MAX_SCENE_VALUE_MAGNITUDE:g}."
        )

    return number

def validate_point(value: Any, field_name: str) -> Point:
    """Validate a three-dimensional coordinate."""

    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise SceneError(
            f"{field_name} must contain exactly three coordinates."
        )

    return (
        validate_scene_number(value[0], f"{field_name}[0]"),
        validate_scene_number(value[1], f"{field_name}[1]"),
        validate_scene_number(value[2], f"{field_name}[2]"),
    )


def validate_identifier(value: Any, field_name: str) -> str:
    """Validate a non-empty identifier of supported length."""

    if not isinstance(value, str) or not value.strip():
        raise SceneError(
            f"{field_name} must be a non-empty string."
        )

    if len(value) > MAX_IDENTIFIER_LENGTH:
        raise SceneLimitError(
            f"{field_name} must not exceed "
            f"{MAX_IDENTIFIER_LENGTH} characters."
        )

    return value


def validate_box(
    minimum: Point,
    maximum: Point,
    field_name: str,
) -> None:
    """Ensure minimum coordinates do not exceed maximum coordinates."""

    for axis in range(3):
        if minimum[axis] > maximum[axis]:
            raise SceneError(
                f"{field_name}: minimum exceeds maximum "
                f"on axis {axis}."
            )


# ============================================================
# Bounds and obstacle parsing
# ============================================================

def parse_bounds(data: Any) -> Bounds:
    """Create a validated Bounds object."""

    if not isinstance(data, dict):
        raise SceneError("bounds must be an object.")

    if "min" not in data or "max" not in data:
        raise SceneError("bounds requires min and max coordinates.")

    minimum = validate_point(data["min"], "bounds.min")
    maximum = validate_point(data["max"], "bounds.max")

    validate_box(minimum, maximum, "bounds")

    return Bounds(
        minimum=minimum,
        maximum=maximum,
    )


def parse_obstacles(data: Any) -> tuple[Obstacle, ...]:
    """Create validated obstacle objects."""

    if not isinstance(data, list):
        raise SceneError("obstacles must be a list.")

    if len(data) > MAX_SCENE_OBSTACLES:
        raise SceneLimitError(
            f"Scenes support a maximum of "
            f"{MAX_SCENE_OBSTACLES} obstacles."
        )

    obstacles = []
    obstacle_ids = set()

    for index, item in enumerate(data):

        field_name = f"obstacles[{index}]"

        if not isinstance(item, dict):
            raise SceneError(f"{field_name} must be an object.")

        required_fields = ("id", "min", "max")

        for field in required_fields:
            if field not in item:
                raise SceneError(
                    f"{field_name} is missing '{field}'."
                )

        obstacle_id = validate_identifier(
            item["id"],
            f"{field_name}.id",
        )

        if obstacle_id in obstacle_ids:
            raise SceneError(
                f"Duplicate obstacle ID at {field_name}.id."
            )

        minimum = validate_point(
            item["min"],
            f"{field_name}.min",
        )

        maximum = validate_point(
            item["max"],
            f"{field_name}.max",
        )

        validate_box(minimum, maximum, field_name)

        obstacle = Obstacle(
            id=obstacle_id,
            minimum=minimum,
            maximum=maximum,
        )

        obstacles.append(obstacle)
        obstacle_ids.add(obstacle_id)

    return tuple(obstacles)


# ============================================================
# Scene construction and loading
# ============================================================

def scene_from_dict(data: dict) -> Scene:
    """Construct a validated Scene from JSON-compatible data."""

    if not isinstance(data, dict):
        raise SceneError("Scene must be a JSON object.")

    required_fields = (
        "id",
        "bounds",
        "start",
        "goal",
        "max_altitude",
        "max_distance",
        "clearance",
        "obstacles",
    )

    for field in required_fields:
        if field not in data:
            raise SceneError(
                f"Missing required scene field: {field}"
            )

    scene_id = validate_identifier(data["id"], "id")

    bounds = parse_bounds(data["bounds"])

    start = validate_point(data["start"], "start")
    goal = validate_point(data["goal"], "goal")

    max_altitude = validate_scene_number(
        data["max_altitude"],
        "max_altitude",
    )

    max_distance = validate_scene_number(
        data["max_distance"],
        "max_distance",
    )

    clearance = validate_scene_number(
        data["clearance"],
        "clearance",
    )

    if max_distance <= 0:
        raise SceneError(
            "max_distance must be greater than zero."
        )

    if clearance < 0:
        raise SceneError(
            "clearance must be non-negative."
        )

    preference = data.get("preference", "shortest")

    if preference not in VALID_PREFERENCES:
        raise SceneError(
            "preference must be 'shortest' or 'clearance'."
        )

    obstacles = parse_obstacles(data["obstacles"])

    return Scene(
        id=scene_id,
        bounds=bounds,
        start=start,
        goal=goal,
        max_altitude=max_altitude,
        max_distance=max_distance,
        clearance=clearance,
        obstacles=obstacles,
        preference=preference,
    )


def load_scene(file_path: str | Path) -> Scene:
    """Load and validate a scene JSON file."""

    path = Path(file_path)

    try:
        with path.open("r", encoding="utf-8") as file:
            data = json.load(file)

    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise SceneError(
            f"Unable to load scene '{path}': {exc}"
        ) from exc

    return scene_from_dict(data)


# ============================================================
# Scene serialization
# ============================================================

def scene_to_dict(scene: Scene) -> dict:
    """Convert a Scene into a JSON-compatible dictionary."""

    return {
        "id": scene.id,
        "bounds": {
            "min": list(scene.bounds.minimum),
            "max": list(scene.bounds.maximum),
        },
        "start": list(scene.start),
        "goal": list(scene.goal),
        "max_altitude": scene.max_altitude,
        "max_distance": scene.max_distance,
        "clearance": scene.clearance,
        "obstacles": [
            {
                "id": obstacle.id,
                "min": list(obstacle.minimum),
                "max": list(obstacle.maximum),
            }
            for obstacle in scene.obstacles
        ],
        "preference": scene.preference,
    }


def constraints_applied(scene: Scene) -> dict:
    """Return effective constraints required by the result schema."""

    return {
        "start": list(scene.start),
        "goal": list(scene.goal),
        "max_altitude": scene.max_altitude,
        "max_distance": scene.max_distance,
        "clearance": scene.clearance,
        "obstacle_ids": [
            obstacle.id for obstacle in scene.obstacles
        ],
    }


# ============================================================
# Dynamic constraint updates
# ============================================================

def resolve_obstacle_case(
    case_name: str,
    scene_dir: str | Path,
) -> Scene:
    """Resolve a named obstacle source within the scene directory."""

    case_name = validate_identifier(
        case_name,
        "obstacle_case",
    ).strip().lower()

    match = re.fullmatch(
        r"(?:case[\s_-]+)?([a-z0-9]+(?:[_-][a-z0-9]+)*)",
        case_name,
    )

    if not match:
        raise SceneError(
            "Invalid obstacle case name. "
            "Use a supported case identifier."
        )

    case_id = match.group(1)

    file_path = Path(scene_dir) / f"case_{case_id}.json"

    try:

        return load_scene(file_path)

    except SceneError as exc:

        raise SceneError(
            "Unable to load the requested obstacle case."
        ) from exc


def apply_constraint_updates(
    scene: Scene,
    updates: dict,
    scene_dir: str | Path,
) -> Scene:
    """
    Apply explicitly requested changes to an existing scene.

    Unchanged constraints are preserved.
    The original Scene object is never modified.
    """

    if not isinstance(updates, dict):
        raise SceneError("Constraint updates must be an object.")

    allowed_fields = {
        "bounds",
        "start",
        "goal",
        "max_altitude",
        "max_distance",
        "clearance",
        "preference",
        "obstacles",
        "obstacle_case",
    }

    unknown_fields = set(updates) - allowed_fields

    if unknown_fields:
        unknown = ", ".join(sorted(map(str, unknown_fields)))

        raise SceneError(
            f"Unsupported constraint update fields: {unknown}"
        )

    if "obstacles" in updates and "obstacle_case" in updates:
        raise SceneError(
            "Specify either obstacles or obstacle_case, not both."
        )

    data = scene_to_dict(scene)

    if "obstacle_case" in updates:

        obstacle_scene = resolve_obstacle_case(
            updates["obstacle_case"],
            scene_dir,
        )

        obstacle_data = scene_to_dict(obstacle_scene)

        data["obstacles"] = obstacle_data["obstacles"]

        # Identify the active named obstacle environment.
        data["id"] = obstacle_scene.id

    for field, value in updates.items():

        if field == "obstacle_case":
            continue

        data[field] = value

    # Revalidate the complete updated scene.
    return scene_from_dict(data)