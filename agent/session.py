"""
Persistent session and per-request task-state management.

Preserves navigation constraints between requests,
revalidates previously accepted routes, and maintains
planning progress independently of the LLM.
"""

import os
import json
import math
import tempfile
import sys

from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime, timezone
from typing import Iterable

from navigation.scene import (
    Scene,
    Point,
    SceneError,
    scene_to_dict,
    scene_from_dict,
    constraints_applied,
    apply_constraint_updates,
)

from navigation.geometry import euclidean_distance

from navigation.validator import (
    RouteValidation,
    validate_waypoints,
    validate_route,
)

from navigation.route_selection import (
    select_distinct_routes,
)

from navigation.infeasibility import (
    InfeasibilityProof,
)

from navigation.planner import (
    MAX_PLANNING_ATTEMPTS,
)


# ============================================================
# Session configuration
# ============================================================

SESSION_VERSION = "1.0"

MAX_PERSISTED_JSON_BYTES = 16 * 1024 * 1024


class SessionError(SceneError):
    """Raised when persistent session data cannot be processed."""


# ============================================================
# Metric serialization
# ============================================================

def reported_clearance(
    scene: Scene,
    value: float | None,
) -> float | None:
    """
    Convert internal clearance into a JSON-compatible value.

    For obstacle-free scenes, clearance is mathematically
    unbounded. Use the larger of the scene diagonal and
    the required clearance as a finite reporting convention.
    """

    if value is None:

        return None

    if math.isfinite(value):

        return value

    if not scene.obstacles and value == math.inf:

        diagonal = euclidean_distance(
            scene.bounds.minimum,
            scene.bounds.maximum,
        )

        if not math.isfinite(diagonal):

            diagonal = sys.float_info.max

        return max(
            diagonal,
            scene.clearance,
        )

    raise SessionError(
        "Invalid non-finite clearance value."
    )


def serialize_validation(
    scene: Scene,
    result: RouteValidation,
) -> dict:
    """
    Represent a validation outcome using JSON-compatible
    data for task feedback, logging, and history.
    """

    clearance = reported_clearance(
        scene,
        result.min_clearance_m,
    )

    return {
        "waypoints": [
            list(point)
            for point in result.waypoints
        ],
        "length_m": (
            round(result.length_m, 3)
            if result.length_m is not None
            else None
        ),
        "min_clearance_m": (
            round(clearance, 3)
            if clearance is not None
            else None
        ),
        "clearance_unbounded": (
            result.min_clearance_m == math.inf
            and not scene.obstacles
        ),
        "valid": result.valid,
        "checks": dict(result.checks),
        "failed_checks": list(
            result.failed_checks
        ),
        "structural_errors": list(
            result.structural_errors
        ),
    }


# ============================================================
# Persistent session model
# ============================================================

@dataclass(frozen=True, slots=True)
class SessionState:
    """
    Persistent information retained between separate
    navigation requests.
    """

    scene: Scene

    routes: tuple[
        tuple[Point, ...], ...
    ] = ()

    history: list[dict] = field(
        default_factory=list
    )


# ============================================================
# Active per-request task state
# ============================================================

@dataclass(slots=True)
class TaskState:
    """
    Mutable navigation state for one user request.

    Planning attempts and termination state are reset
    whenever a new TaskState is created.
    """

    scene: Scene

    request: str

    scene_dir: Path

    attempts: int = 0

    valid_routes: list[RouteValidation] = field(
        default_factory=list
    )

    rejected_routes: list[RouteValidation] = field(
        default_factory=list
    )

    attempt_history: list[dict] = field(
        default_factory=list
    )

    prior_history: list[dict] = field(
        default_factory=list
    )

    proof: InfeasibilityProof | None = None

    constraints_updated: bool = False

    clearance_searched: bool = False

    finalized: bool = False

    _selected_routes_cache: (
        tuple[RouteValidation, ...] | None
    ) = field(
        default=None,
        init=False,
        repr=False,
    )

    # --------------------------------------------------------
    # Planning budget
    # --------------------------------------------------------

    @property
    def remaining_attempts(self) -> int:
        """Return the number of remaining planning attempts."""

        return max(
            0,
            MAX_PLANNING_ATTEMPTS - self.attempts,
        )

    @property
    def budget_exhausted(self) -> bool:
        """Determine whether the planning budget is exhausted."""

        return self.remaining_attempts == 0

    def begin_attempt(self) -> int:
        """
        Register a new logical route-generation attempt.

        Tool-call retries are managed separately by
        the orchestration layer.
        """

        if self.finalized:

            raise SessionError(
                "Cannot start planning after finalization."
            )

        if not self.constraints_updated:

            raise SessionError(
                "Constraints must be processed before planning."
            )

        if self.budget_exhausted:

            raise SessionError(
                "Planning attempt budget exhausted."
            )

        self.attempts += 1

        return self.attempts

    # --------------------------------------------------------
    # Candidate route validation
    # --------------------------------------------------------

    def record_candidates(
        self,
        candidates: Iterable,
    ) -> list[RouteValidation]:
        """
        Independently validate every candidate returned
        by a route generator.

        Valid routes enter the candidate pool.
        Invalid routes are retained as rejection evidence.
        """

        validation_results = []

        existing_waypoints = {
            route.waypoints
            for route in self.valid_routes
        }

        for candidate in candidates:

            result = validate_route(
                self.scene,
                candidate,
            )

            validation_results.append(
                result
            )

            if result.valid:

                if result.waypoints not in existing_waypoints:

                    self.valid_routes.append(
                        result
                    )

                    existing_waypoints.add(
                        result.waypoints
                    )

            else:

                self.rejected_routes.append(
                    result
                )

        self._selected_routes_cache = None

        return validation_results

    # --------------------------------------------------------
    # Route revalidation and constraint updates
    # --------------------------------------------------------

    def apply_updates(
        self,
        updates: dict,
    ) -> list[RouteValidation]:
        """
        Apply explicitly requested constraint changes.

        Previously accepted routes are independently
        revalidated against the updated scene.
        """

        if self.finalized:

            raise SessionError(
                "Cannot update a finalized navigation task."
            )

        if self.attempts > 0:

            raise SessionError(
                "Constraints cannot be changed after "
                "planning has started for this request."
            )

        # First validate the complete proposed scene.
        # The existing state remains unchanged if this fails.
        updated_scene = apply_constraint_updates(
            self.scene,
            updates,
            self.scene_dir,
        )

        previous_waypoints = [
            route.waypoints
            for route in self.valid_routes
        ]

        self.scene = updated_scene

        self.valid_routes = []

        self.proof = None

        self.clearance_searched = False

        self._selected_routes_cache = None

        revalidated = self.record_candidates(
            previous_waypoints
        )

        self.constraints_updated = True

        return revalidated

    # --------------------------------------------------------
    # Pairwise-distinct route selection
    # --------------------------------------------------------

    def selected_routes(
        self,
    ) -> tuple[RouteValidation, ...]:
        """
        Return valid, pairwise-distinct routes ranked
        according to the current preference.

        Results are cached until the route pool or
        active constraints change.
        """

        if self._selected_routes_cache is None:

            self._selected_routes_cache = tuple(
                select_distinct_routes(
                    self.valid_routes,
                    self.scene.preference,
                )
            )

        return self._selected_routes_cache

    # --------------------------------------------------------
    # Strategy and planning history
    # --------------------------------------------------------

    def record_attempt_outcome(
        self,
        strategy: str,
        results: Iterable[RouteValidation],
    ) -> dict:
        """Record the outcome of a completed planning attempt."""

        results = list(results)

        if strategy == "clearance":

            self.clearance_searched = True

        entry = {
            "attempt": self.attempts,
            "strategy": strategy,
            "generated": len(results),
            "valid": sum(
                result.valid
                for result in results
            ),
            "rejected": sum(
                not result.valid
                for result in results
            ),
            "distinct_routes": len(
                self.selected_routes()
            ),
            "validation_results": [
                serialize_validation(
                    self.scene,
                    result,
                )
                for result in results
            ],
        }

        self.attempt_history.append(
            entry
        )

        return deepcopy(entry)

    # --------------------------------------------------------
    # Task summary for the LLM
    # --------------------------------------------------------

    def summary(self) -> dict:
        """
        Produce a concise JSON-compatible task-state summary.

        Full validation evidence remains in task history.
        Only recent attempt summaries and selected routes
        are included in this LLM-facing representation.
        """

        selected = self.selected_routes()

        recent_attempts = [
            {
                key: value
                for key, value in entry.items()
                if key != "validation_results"
            }
            for entry in self.attempt_history[-3:]
        ]

        return {
            "scene_id": self.scene.id,
            "preference": self.scene.preference,
            "constraints_applied": constraints_applied(
                self.scene
            ),
            "constraints_updated": (
                self.constraints_updated
            ),
            "attempts": self.attempts,
            "max_attempts": MAX_PLANNING_ATTEMPTS,
            "remaining_attempts": (
                self.remaining_attempts
            ),
            "budget_exhausted": (
                self.budget_exhausted
            ),
            "valid_candidates": len(
                self.valid_routes
            ),
            "rejected_candidates": len(
                self.rejected_routes
            ),
            "distinct_routes": len(selected),
            "selected_routes": [
                {
                    "rank": index + 1,
                    **serialize_validation(
                        self.scene,
                        route,
                    ),
                }
                for index, route in enumerate(selected)
            ],
            "clearance_searched": (
                self.clearance_searched
            ),
            "infeasibility_proof": (
                self.proof.to_shortfall()
                if self.proof is not None
                else None
            ),
            "recent_attempts": recent_attempts,
            "finalized": self.finalized,
        }


# ============================================================
# Persistent session serialization
# ============================================================

def session_to_dict(
    session: SessionState,
) -> dict:
    """Convert persistent session state to JSON-compatible data."""

    return {
        "session_version": SESSION_VERSION,
        "scene": scene_to_dict(
            session.scene
        ),
        "routes": [
            [
                list(point)
                for point in route
            ]
            for route in session.routes
        ],
        "history": deepcopy(
            session.history
        ),
    }


def session_from_dict(
    data: dict,
) -> SessionState:
    """Restore and structurally validate saved session data."""

    if not isinstance(data, dict):

        raise SessionError(
            "Session must be a JSON object."
        )

    if data.get("session_version") != SESSION_VERSION:

        raise SessionError(
            "Unsupported or missing session version."
        )

    if "scene" not in data:

        raise SessionError(
            "Session is missing its stored scene."
        )

    scene = scene_from_dict(
        data["scene"]
    )

    raw_routes = data.get(
        "routes",
        [],
    )

    history = data.get(
        "history",
        [],
    )

    if not isinstance(raw_routes, list):

        raise SessionError(
            "Session routes must be a list."
        )

    if (
        not isinstance(history, list)
        or not all(
            isinstance(entry, dict)
            for entry in history
        )
    ):

        raise SessionError(
            "Session history must contain JSON objects."
        )

    routes = tuple(
        validate_waypoints(route)
        for route in raw_routes
    )

    return SessionState(
        scene=scene,
        routes=routes,
        history=deepcopy(history),
    )


def _reject_duplicate_session_keys(pairs):
    """Reject ambiguous keys in saved session JSON."""

    data = {}

    for key, value in pairs:

        if key in data:
            raise ValueError(
                "Duplicate stored session key."
            )

        data[key] = value

    return data


# ============================================================
# Session loading
# ============================================================

def load_session(
    session_path: str | Path | None,
    fallback_scene: Scene,
) -> SessionState:
    """
    Load an existing session.

    If no session path is supplied, or the specified
    session does not exist, initialize a fresh session
    using the input scene.
    """

    if session_path is None:

        return SessionState(
            scene=fallback_scene
        )

    path = Path(session_path)

    if not path.exists():

        return SessionState(
            scene=fallback_scene
        )

    try:

        with path.open("rb") as file:

            raw_data = file.read(
                MAX_PERSISTED_JSON_BYTES + 1
            )

        if len(raw_data) > MAX_PERSISTED_JSON_BYTES:

            raise ValueError(
                "Stored session exceeds its size limit."
            )

        data = json.loads(
            raw_data.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_session_keys,
        )

        json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

    except (
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ) as exc:

        raise SessionError(
            "Unable to load session: stored JSON is missing or invalid."
        ) from exc

    return session_from_dict(
        data
    )


# ============================================================
# Atomic session saving
# ============================================================

def save_session(
    session_path: str | Path | None,
    session: SessionState,
) -> None:
    """
    Save a session atomically.

    The previous session is replaced only after the
    complete new JSON file has been written successfully.
    """

    if session_path is None:

        return

    path = Path(session_path)

    temporary_path = None

    try:

        path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(path.parent),
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:

            temporary_path = Path(
                temporary_file.name
            )

            json.dump(
                session_to_dict(session),
                temporary_file,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )

            temporary_file.write("\n")

            temporary_file.flush()

            os.fsync(
                temporary_file.fileno()
            )

        os.replace(
            temporary_path,
            path,
        )

        temporary_path = None

    except (
        OSError,
        ValueError,
        TypeError,
    ) as exc:

        raise SessionError(
            f"Unable to save session '{path}': {exc}"
        ) from exc

    finally:

        if temporary_path is not None:

            try:

                temporary_path.unlink(
                    missing_ok=True
                )

            except OSError:

                pass


# ============================================================
# Initialize a new task
# ============================================================

def create_task_state(
    session: SessionState,
    request: str,
    scene_dir: str | Path,
) -> TaskState:
    """
    Create fresh per-request task state from a session.

    Stored routes are revalidated instead of trusting
    historical validation results.
    """

    if not isinstance(request, str) or not request.strip():

        raise SessionError(
            "Navigation request must be a non-empty string."
        )

    task = TaskState(
        scene=session.scene,
        request=request,
        scene_dir=Path(scene_dir),
        prior_history=deepcopy(
            session.history
        ),
    )

    # Revalidate previous session routes.
    task.record_candidates(
        session.routes
    )

    return task


# ============================================================
# Build the next persistent session
# ============================================================

def session_from_task(
    task: TaskState,
    status: str,
) -> SessionState:
    """
    Convert completed task state into persistent session
    state for the next user request.
    """

    history = deepcopy(
        task.prior_history
    )

    history.append(
        {
            "timestamp": datetime.now(
                timezone.utc
            ).isoformat(),
            "request": task.request,
            "scene_id": task.scene.id,
            "status": status,
            "preference": task.scene.preference,
            "constraints_applied": constraints_applied(
                task.scene
            ),
            "attempts": task.attempts,
            "distinct_routes": len(
                task.selected_routes()
            ),
            "valid_candidates": len(
                task.valid_routes
            ),
            "rejected_candidates": len(
                task.rejected_routes
            ),
            "attempt_history": deepcopy(
                task.attempt_history
            ),
            "infeasibility_proof": (
                task.proof.to_shortfall()
                if task.proof is not None
                else None
            ),
        }
    )

    return SessionState(
        scene=task.scene,
        routes=tuple(
            route.waypoints
            for route in task.valid_routes
        ),
        history=history,
    )