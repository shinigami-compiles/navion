"""
Native function-calling tools for the autonomous
3D navigation agent.

Connects LLM-selected actions to deterministic navigation
functions while enforcing validation, planning budgets,
bounded retries, and finalization requirements.
"""

import json

from copy import deepcopy
from typing import Callable

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from navigation.scene import (
    SceneError,
    MAX_SCENE_OBSTACLES,
)

from navigation.route_selection import RouteSelectionLimitError

from navigation.planner import (
    PLANNING_STRATEGIES,
    MAX_PLANNING_ATTEMPTS,
    generate_routes,
)

from navigation.infeasibility import (
    check_infeasibility,
)

from .session import (
    TaskState,
    serialize_validation,
)

from .explanation import build_evidence_explanation


# ============================================================
# Tool execution configuration
# ============================================================

MAX_TOOL_RETRIES = 3

MAX_TOOL_ARGUMENT_BYTES = 64 * 1024

MAX_TOOL_ARGUMENT_DEPTH = 16

MAX_TOOL_ARGUMENT_NODES = 4_096


SCHEMA_VERSION = "1.0"


class ToolRequestError(ValueError):
    """Raised when a requested tool action is invalid."""


class ToolExecutionError(RuntimeError):
    """Raised when tool execution fails after bounded retries."""


# ============================================================
# Reusable function argument schemas
# ============================================================

POINT_SCHEMA = {
    "type": "array",
    "items": {
        "type": "number",
    },
    "minItems": 3,
    "maxItems": 3,
}


BOUNDS_SCHEMA = {
    "type": "object",
    "properties": {
        "min": POINT_SCHEMA,
        "max": POINT_SCHEMA,
    },
    "required": [
        "min",
        "max",
    ],
    "additionalProperties": False,
}


OBSTACLE_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {
            "type": "string",
            "minLength": 1,
        },
        "min": POINT_SCHEMA,
        "max": POINT_SCHEMA,
    },
    "required": [
        "id",
        "min",
        "max",
    ],
    "additionalProperties": False,
}


EMPTY_PARAMETERS = {
    "type": "object",
    "properties": {},
    "required": [],
    "additionalProperties": False,
}


UPDATES_SCHEMA = {
    "type": "object",
    "properties": {
        "bounds": BOUNDS_SCHEMA,
        "start": POINT_SCHEMA,
        "goal": POINT_SCHEMA,
        "max_altitude": {
            "type": "number",
        },
        "max_distance": {
            "type": "number",
            "exclusiveMinimum": 0,
        },
        "clearance": {
            "type": "number",
            "minimum": 0,
        },
        "preference": {
            "type": "string",
            "enum": [
                "shortest",
                "clearance",
            ],
        },
        "obstacles": {
            "type": "array",
            "items": OBSTACLE_SCHEMA,
            "maxItems": MAX_SCENE_OBSTACLES,
        },
        "obstacle_case": {
            "type": "string",
            "minLength": 1,
        },
    },
    "additionalProperties": False,
}


# ============================================================
# Native LLM tool definitions
# ============================================================

TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "get_task_state",
            "description": (
                "Inspect the current navigation constraints, "
                "planning progress, selected routes, previous "
                "outcomes, and remaining planning budget."
            ),
            "parameters": EMPTY_PARAMETERS,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_constraints",
            "description": (
                "Apply explicitly requested scene changes while "
                "preserving unchanged constraints. Call before "
                "planning. Use an empty updates object when no "
                "changes are requested."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "updates": UPDATES_SCHEMA,
                },
                "required": [
                    "updates",
                ],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_infeasibility",
            "description": (
                "Check whether navigation is mathematically "
                "impossible under the active constraints."
            ),
            "parameters": EMPTY_PARAMETERS,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "generate_routes",
            "description": (
                "Generate and independently validate candidate "
                "routes using a selected deterministic strategy. "
                "Consumes one planning attempt per generator "
                "invocation."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "strategy": {
                        "type": "string",
                        "enum": list(
                            PLANNING_STRATEGIES
                        ),
                        "description": (
                            "Select a strategy based on the "
                            "active preference and previous "
                            "validation outcomes."
                        ),
                    },
                },
                "required": [
                    "strategy",
                ],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rank_routes",
            "description": (
                "Select and rank up to three pairwise-distinct "
                "valid routes according to the current preference."
            ),
            "parameters": EMPTY_PARAMETERS,
        },
    },
    {
        "type": "function",
        "function": {
            "name": "finalize_result",
            "description": (
                "Finalize the request when sufficient valid "
                "distinct routes exist, infeasibility is proven, "
                "or the planning budget is exhausted."
            ),
            "parameters": EMPTY_PARAMETERS,
        },
    },
]


TOOL_SCHEMAS = {
    tool["function"]["name"]:
        tool["function"]["parameters"]
    for tool in TOOL_DEFINITIONS
}


def get_tool_definitions() -> list[dict]:
    """Return independent copies of the registered tool schemas."""

    return deepcopy(
        TOOL_DEFINITIONS
    )


# ============================================================
# Tool argument parsing
# ============================================================


def _reject_duplicate_tool_keys(pairs):
    """Reject duplicate keys in LLM-generated JSON."""

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError(
                "Duplicate tool argument key."
            )

        result[key] = value

    return result


def _validate_tool_argument_structure(data):
    """Reject excessive nesting and non-JSON-compatible values."""

    stack = [(data, 1)]

    node_count = 0

    while stack:

        value, depth = stack.pop()

        node_count += 1

        if (
            depth > MAX_TOOL_ARGUMENT_DEPTH
            or node_count > MAX_TOOL_ARGUMENT_NODES
        ):
            raise ValueError(
                "Tool argument structure limit exceeded."
            )

        if isinstance(value, dict):

            for key, child in value.items():

                if not isinstance(key, str):
                    raise ValueError(
                        "Tool argument keys must be strings."
                    )

                stack.append(
                    (child, depth + 1)
                )

        elif isinstance(value, list):

            stack.extend(
                (child, depth + 1)
                for child in value
            )

        elif value is not None and not isinstance(
            value,
            (str, bool, int, float),
        ):
            raise ValueError(
                "Non-JSON-compatible tool argument."
            )


def parse_tool_arguments(
    name: str,
    arguments: str | dict,
) -> dict:
    """Parse and validate an LLM-generated function call."""

    if not isinstance(name, str) or name not in TOOL_SCHEMAS:

        raise ToolRequestError(
            "Requested tool is not registered."
        )

    try:

        if isinstance(arguments, str):

            if (
                len(arguments) > MAX_TOOL_ARGUMENT_BYTES
                or len(arguments.encode("utf-8"))
                > MAX_TOOL_ARGUMENT_BYTES
            ):
                raise ValueError(
                    "Tool argument size limit exceeded."
                )

            parsed = json.loads(
                arguments,
                object_pairs_hook=_reject_duplicate_tool_keys,
            )

        elif isinstance(arguments, dict):

            parsed = arguments

        else:

            raise ToolRequestError(
                "Tool arguments must be a JSON object."
            )

        _validate_tool_argument_structure(parsed)

        encoded = json.dumps(
            parsed,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

        if len(encoded) > MAX_TOOL_ARGUMENT_BYTES:

            raise ValueError(
                "Tool argument size limit exceeded."
            )

        parsed = deepcopy(parsed)

    except (
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ) as exc:

        raise ToolRequestError(
            "Tool arguments contain invalid JSON data."
        ) from exc

    try:

        Draft202012Validator(
            TOOL_SCHEMAS[name]
        ).validate(parsed)

    except ValidationError as exc:

        schema_path = "/" + "/".join(
            str(part)
            for part in exc.absolute_schema_path
        )

        raise ToolRequestError(
            f"Invalid arguments for '{name}': "
            f"schema rule '{exc.validator}' failed "
            f"at {schema_path}. "
            "Use only fields and values from "
            "the registered tool schema."
        ) from exc

    return parsed


# ============================================================
# Final result construction
# ============================================================

def build_result_routes(
    task: TaskState,
) -> list[dict]:
    """Serialize selected, valid, ranked routes."""

    routes = []

    for index, route in enumerate(
        task.selected_routes(),
        start=1,
    ):

        data = serialize_validation(
            task.scene,
            route,
        )

        routes.append(
            {
                "id": f"R{index}",
                "rank": index,
                "waypoints": data["waypoints"],
                "length_m": data["length_m"],
                "min_clearance_m": data[
                    "min_clearance_m"
                ],
                "validation": {
                    "status": "valid",
                    "checks": data["checks"],
                },
            }
        )

    return routes


def build_rejected_routes(
    task: TaskState,
) -> list[dict]:
    """
    Serialize rejected routes compatible with the result schema.

    Structural errors remain in execution logs rather than
    being forced into unsupported failed-check categories.
    """

    rejected = []

    seen = set()

    for route in task.rejected_routes:

        if route.structural_errors:

            continue

        if not 2 <= len(route.waypoints) <= 30:

            continue

        if not route.failed_checks:

            continue

        key = (
            route.waypoints,
            route.failed_checks,
        )

        if key in seen:

            continue

        seen.add(key)

        rejected.append(
            {
                "id": f"X{len(rejected) + 1}",
                "waypoints": [
                    list(point)
                    for point in route.waypoints
                ],
                "failed_checks": list(
                    route.failed_checks
                ),
            }
        )

    return rejected


# ============================================================
# Deterministic termination rules
# ============================================================

def finalization_status(
    task: TaskState,
) -> str:
    """Determine the result status without relying on the LLM."""

    if not task.constraints_updated:

        raise ToolRequestError(
            "Process the user constraints before finalization."
        )

    selected = task.selected_routes()

    count = len(selected)

    if task.proof is not None:

        if count > 0:

            raise ToolExecutionError(
                "Infeasibility proof conflicts with "
                "existing validated routes."
            )

        return "infeasible"

    if task.budget_exhausted:

        if count == 3:

            return "ok"

        if count > 0:

            return "partial"

        return "not_found"

    if count == 3:

        # Ensure a new planning operation has occurred for
        # this request, rather than relying exclusively on
        # previously stored session routes.
        if task.attempts == 0:

            raise ToolRequestError(
                "Perform at least one planning attempt "
                "for the current request before finalization."
            )

        if (
            task.scene.preference == "clearance"
            and not task.clearance_searched
        ):

            raise ToolRequestError(
                "Perform a clearance-oriented planning "
                "attempt before successful finalization."
            )

        return "ok"

    raise ToolRequestError(
        f"Only {count} distinct valid route(s) available. "
        f"{task.remaining_attempts} planning attempt(s) remain. "
        f"Continue planning or obtain an infeasibility proof."
    )


def authorize_tool(
    task: TaskState,
    name: str,
) -> None:
    """Enforce registered tool and current-state authorization."""

    if (
        not isinstance(name, str)
        or name not in TOOL_SCHEMAS
    ):
        raise ToolRequestError(
            "Requested tool is not registered."
        )

    if task.finalized:

        raise ToolRequestError(
            "The navigation task is already finalized."
        )

    if name == "get_task_state":

        return

    if name == "update_constraints":

        if task.attempts > 0:

            raise ToolRequestError(
                "Constraints cannot be changed after "
                "planning has started for this request."
            )

        return

    if not task.constraints_updated:

        raise ToolRequestError(
            "Call update_constraints before "
            "performing this operation."
        )

    if name == "generate_routes":

        if task.proof is not None:

            raise ToolRequestError(
                "Infeasibility has already been proven. "
                "Request finalization."
            )

        if task.budget_exhausted:

            raise ToolRequestError(
                "Planning attempt budget exhausted."
            )

    if name == "finalize_result":

        finalization_status(task)



# ============================================================
# Deterministic recommendation explanation
# ============================================================


# ============================================================
# Evidence-grounded recommendation explanation
# ============================================================

def build_explanation(
    task: TaskState,
    status: str,
    routes: list[dict],
) -> str:
    """
    Generate an evidence-grounded explanation with
    a deterministic fallback.

    Explanation generation must never modify navigation
    results, validation outcomes, ranking, or task status.
    """

    # --------------------------------------------------------
    # Primary evidence-grounded explanation engine
    # --------------------------------------------------------

    try:

        explanation = build_evidence_explanation(
            task,
            status,
            routes,
        )

        if (
            isinstance(explanation, str)
            and explanation.strip()
        ):

            return explanation

    except Exception:

        # Explanation failures must never invalidate
        # an otherwise finalized navigation result.
        #
        # Continue with the original deterministic
        # explanation mechanism below.

        pass

    # --------------------------------------------------------
    # Deterministic fallback: proven infeasibility
    # --------------------------------------------------------

    if status == "infeasible":

        return task.proof.reason

    # --------------------------------------------------------
    # Deterministic fallback: search budget exhausted
    # --------------------------------------------------------

    if status == "not_found":

        return (
            "No valid route was found after exhausting all "
            f"{MAX_PLANNING_ATTEMPTS} planning attempts. "
            "Mathematical infeasibility was not established."
        )

    # --------------------------------------------------------
    # Deterministic fallback: route recommendation
    # --------------------------------------------------------

    recommended = routes[0]

    metric_explanation = (
        f"R1 has a computed length of "
        f"{recommended['length_m']:.3f} m and "
        f"minimum obstacle clearance of "
        f"{recommended['min_clearance_m']:.3f} m."
    )

    if task.scene.preference == "shortest":

        recommendation = (
            "R1 is recommended as the best-ranked route "
            "under the shortest-distance preference."
        )

    else:

        recommendation = (
            "R1 is recommended as the best-ranked route "
            "under the greatest-clearance preference."
        )

    explanation = (
        f"{recommendation} "
        f"{metric_explanation} "
        f"{len(routes)} pairwise-distinct valid route(s) "
        "were selected."
    )

    # --------------------------------------------------------
    # Deterministic fallback: obstacle-free environment
    # --------------------------------------------------------

    if not task.scene.obstacles:

        explanation += (
            " The scene contains no obstacles, so actual "
            "obstacle clearance is unbounded. The reported "
            "clearance uses the documented finite convention."
        )

    # --------------------------------------------------------
    # Deterministic fallback: partial success
    # --------------------------------------------------------

    if status == "partial":

        explanation += (
            " The planning budget was exhausted before "
            "three distinct valid routes were found."
        )

    return explanation



# ============================================================
# Build the assignment result
# ============================================================

def build_navigation_result(
    task: TaskState,
) -> dict:
    """Construct a deterministic assignment result object."""

    status = finalization_status(
        task
    )

    routes = build_result_routes(
        task
    )

    result = {
        "schema_version": SCHEMA_VERSION,
        "scene_id": task.scene.id,
        "request": task.request,
        "status": status,
        "preference": task.scene.preference,
        "constraints_applied": {
            "start": list(
                task.scene.start
            ),
            "goal": list(
                task.scene.goal
            ),
            "max_altitude": (
                task.scene.max_altitude
            ),
            "max_distance": (
                task.scene.max_distance
            ),
            "clearance": (
                task.scene.clearance
            ),
            "obstacle_ids": [
                obstacle.id
                for obstacle in task.scene.obstacles
            ],
        },
        "routes": routes,
        "recommended_route_id": (
            routes[0]["id"]
            if routes
            else None
        ),
        "attempts": task.attempts,
        "max_attempts": MAX_PLANNING_ATTEMPTS,
        "explanation": build_explanation(
            task,
            status,
            routes,
        ),
    }

    rejected = build_rejected_routes(
        task
    )

    if rejected:

        result["rejected_routes"] = rejected

    if status == "infeasible":

        result["shortfall"] = (
            task.proof.to_shortfall()
        )

    elif status in (
        "partial",
        "not_found",
    ):

        result["shortfall"] = {
            "kind": "budget_exhausted",
            "code": "SEARCH_BUDGET_EXHAUSTED",
            "reason": (
                f"All {MAX_PLANNING_ATTEMPTS} planning "
                f"attempts were consumed. Only "
                f"{len(routes)} distinct valid route(s) "
                f"were found."
            ),
        }

    return result


# ============================================================
# Navigation tool executor
# ============================================================

class NavigationTools:
    """
    Execute registered navigation tools against an active task.

    The LLM chooses tool names and arguments. This class
    enforces the actual computational and execution rules.
    """

    def __init__(
        self,
        task: TaskState,
        event_sink: Callable[[dict], None] | None = None,
        generator: Callable | None = None,
    ):

        self.task = task

        self.event_sink = event_sink

        self.generator = (
            generator
            if generator is not None
            else generate_routes
        )

        self.final_result = None

    # --------------------------------------------------------
    # Structured event logging
    # --------------------------------------------------------

    def emit(
        self,
        event: str,
        **details,
    ) -> None:

        if self.event_sink is not None:

            self.event_sink(
                {
                    "event": event,
                    **details,
                }
            )

    # --------------------------------------------------------
    # Shared precondition
    # --------------------------------------------------------

    def require_constraints(self) -> None:

        if not self.task.constraints_updated:

            raise ToolRequestError(
                "Call update_constraints before "
                "performing this operation."
            )

    # --------------------------------------------------------
    # Tool 1: Get task state
    # --------------------------------------------------------

    def get_task_state(self) -> dict:

        return {
            "state": self.task.summary(),
        }

    # --------------------------------------------------------
    # Tool 2: Update constraints
    # --------------------------------------------------------

    def update_constraints(
        self,
        updates: dict,
    ) -> dict:

        revalidated = (
            self.task.apply_updates(updates)
        )

        for result in revalidated:

            self.emit(
                "validation",
                source="session_revalidation",
                result=serialize_validation(
                    self.task.scene,
                    result,
                ),
            )

        return {
            "message": (
                "Constraint updates applied successfully. "
                "Previously stored routes were revalidated."
            ),
            "revalidated_routes": len(
                revalidated
            ),
            "state": self.task.summary(),
        }

    # --------------------------------------------------------
    # Tool 3: Check infeasibility
    # --------------------------------------------------------

    def check_infeasibility(self) -> dict:

        self.require_constraints()

        proof = check_infeasibility(
            self.task.scene
        )

        if (
            proof is not None
            and self.task.valid_routes
        ):

            raise ToolExecutionError(
                "Infeasibility proof conflicts with "
                "validated route evidence."
            )

        self.task.proof = proof

        self.emit(
            "infeasibility_check",
            proven=proof is not None,
            proof=(
                proof.to_shortfall()
                if proof is not None
                else None
            ),
        )

        return {
            "proven_infeasible": (
                proof is not None
            ),
            "proof": (
                proof.to_shortfall()
                if proof is not None
                else None
            ),
            "state": self.task.summary(),
        }

    # --------------------------------------------------------
    # Tool 4: Generate and validate routes
    # --------------------------------------------------------

    def generate_routes(
        self,
        strategy: str,
    ) -> dict:

        self.require_constraints()

        if self.task.proof is not None:

            raise ToolRequestError(
                "Infeasibility has already been proven. "
                "Request finalization."
            )

        attempt = self.task.begin_attempt()

        # Preserve state in case the operation fails
        # before completing validation.
        previous_valid = list(
            self.task.valid_routes
        )

        previous_rejected = list(
            self.task.rejected_routes
        )

        previous_history = list(
            self.task.attempt_history
        )

        previous_clearance_state = (
            self.task.clearance_searched
        )

        try:

            candidates = self.generator(
                self.task.scene,
                strategy,
                attempt,
            )

            results = (
                self.task.record_candidates(
                    candidates
                )
            )

            outcome = (
                self.task.record_attempt_outcome(
                    strategy,
                    results,
                )
            )

            state = self.task.summary()

        except Exception as exc:

            # Roll back incomplete candidate-pool mutations.
            self.task.valid_routes = previous_valid

            self.task.rejected_routes = (
                previous_rejected
            )

            self.task.attempt_history = (
                previous_history
            )

            self.task.clearance_searched = (
                previous_clearance_state
            )

            self.task._selected_routes_cache = None

            self.task.attempt_history.append(
                {
                    "attempt": attempt,
                    "strategy": strategy,
                    "generated": 0,
                    "valid": 0,
                    "rejected": 0,
                    "error": type(exc).__name__,
                    "validation_results": [],
                }
            )

            if isinstance(exc, RouteSelectionLimitError):
                raise

            # The consumed planning attempt is not reset.
            raise RuntimeError(
                "Route generation or validation failed."
            ) from exc

        for result in results:

            self.emit(
                "validation",
                source="route_generation",
                attempt=attempt,
                strategy=strategy,
                result=serialize_validation(
                    self.task.scene,
                    result,
                ),
            )

        rejected_examples = [
            serialize_validation(
                self.task.scene,
                result,
            )
            for result in results
            if not result.valid
        ][:3]

        decision_summary = (
            f"Strategy '{strategy}' generated "
            f"{outcome['generated']} candidate(s). "
            f"{outcome['valid']} passed validation, "
            f"{outcome['rejected']} were rejected, and "
            f"{outcome['distinct_routes']} distinct "
            "valid route(s) are currently available."
        )

        self.emit(
            "decision_summary",
            attempt=attempt,
            summary=decision_summary,
        )

        return {
            "attempt": attempt,
            "strategy": strategy,
            "generated_candidates": (
                outcome["generated"]
            ),
            "valid_candidates": (
                outcome["valid"]
            ),
            "rejected_candidates": (
                outcome["rejected"]
            ),
            "rejected_examples": (
                rejected_examples
            ),
            "decision_summary": (
                decision_summary
            ),
            "state": state,
        }

    # --------------------------------------------------------
    # Tool 5: Rank routes
    # --------------------------------------------------------

    def rank_routes(self) -> dict:

        self.require_constraints()

        routes = build_result_routes(
            self.task
        )

        return {
            "preference": (
                self.task.scene.preference
            ),
            "distinct_routes": len(routes),
            "routes": routes,
            "recommended_route_id": (
                routes[0]["id"]
                if routes
                else None
            ),
            "state": self.task.summary(),
        }

    # --------------------------------------------------------
    # Tool 6: Finalize result
    # --------------------------------------------------------

    def finalize_result(self) -> dict:

        result = build_navigation_result(
            self.task
        )

        self.final_result = result

        self.task.finalized = True

        self.emit(
            "decision_summary",
            status=result["status"],
            summary=result["explanation"],
        )

        return {
            "message": (
                "Navigation result finalized successfully."
            ),
            "status": result["status"],
            "recommended_route_id": (
                result["recommended_route_id"]
            ),
            "routes_count": len(
                result["routes"]
            ),
            "finalized": True,
        }

    # --------------------------------------------------------
    # Registered tool dispatch
    # --------------------------------------------------------

    def execute(
        self,
        name: str,
        arguments: str | dict,
        *,
        offered_tools: set[str] | None = None,
    ) -> dict:
        """
        Execute a registered tool with schema validation
        and bounded retries.

        Invalid arguments or illegal actions are reported
        to the LLM for correction.

        Unrecovered execution failures raise ToolExecutionError.
        """

        handlers = {
            "get_task_state": self.get_task_state,
            "update_constraints": (
                self.update_constraints
            ),
            "check_infeasibility": (
                self.check_infeasibility
            ),
            "generate_routes": self.generate_routes,
            "rank_routes": self.rank_routes,
            "finalize_result": (
                self.finalize_result
            ),
        }

        try:

            parsed = parse_tool_arguments(
                name,
                arguments,
            )

        except ToolRequestError as exc:

            self.emit(
                "tool_call",
                tool=name,
                arguments_valid=False,
            )

            self.emit(
                "tool_rejected",
                tool=name,
                reason=str(exc),
            )

            return {
                "ok": False,
                "tool": name,
                "error": str(exc),
                "state": self.task.summary(),
            }

        if self.task.finalized:

            return {
                "ok": False,
                "tool": name,
                "error": (
                    "The navigation task is already finalized."
                ),
            }

        try:

            if (
                offered_tools is not None
                and name not in offered_tools
            ):
                raise ToolRequestError(
                    "The requested tool was not offered "
                    "for this agent step."
                )

            authorize_tool(
                self.task,
                name,
            )

        except ToolRequestError as exc:

            self.emit(
                "tool_call",
                tool=name,
                arguments_valid=True,
                authorization_valid=False,
            )

            self.emit(
                "tool_rejected",
                tool=name,
                reason=str(exc),
            )

            return {
                "ok": False,
                "tool": name,
                "error": str(exc),
                "state": self.task.summary(),
            }

        for retry in range(
            MAX_TOOL_RETRIES + 1
        ):

            self.emit(
                "tool_call",
                tool=name,
                arguments=parsed,
                retry=retry,
                attempts=self.task.attempts,
            )

            try:

                result = handlers[name](
                    **parsed
                )

            except (
                ToolRequestError,
                SceneError,
            ) as exc:

                self.emit(
                    "tool_rejected",
                    tool=name,
                    reason=str(exc),
                )

                return {
                    "ok": False,
                    "tool": name,
                    "error": str(exc),
                    "state": self.task.summary(),
                }

            except RouteSelectionLimitError as exc:

                self.emit(
                    "tool_failure",
                    tool=name,
                    retry=retry,
                    error_type=type(exc).__name__,
                )

                raise ToolExecutionError(str(exc)) from exc

            except ToolExecutionError:

                raise

            except Exception as exc:

                self.emit(
                    "tool_failure",
                    tool=name,
                    retry=retry,
                    error_type=type(exc).__name__,
                )

                retry_budget_exhausted = (
                    retry >= MAX_TOOL_RETRIES
                )

                planning_budget_exhausted = (
                    name == "generate_routes"
                    and self.task.budget_exhausted
                )

                if (
                    retry_budget_exhausted
                    or planning_budget_exhausted
                ):

                    raise ToolExecutionError(
                        f"Tool '{name}' failed and "
                        "its execution budget was exhausted."
                    ) from exc

                self.emit(
                    "tool_retry",
                    tool=name,
                    retry=retry + 1,
                    max_retries=MAX_TOOL_RETRIES,
                    remaining_attempts=(
                        self.task.remaining_attempts
                    ),
                )

                continue

            response = {
                "ok": True,
                "tool": name,
                **result,
            }

            self.emit(
                "tool_result",
                tool=name,
                result=response,
            )

            return response

        raise ToolExecutionError(
            "Tool retry budget exhausted."
        )