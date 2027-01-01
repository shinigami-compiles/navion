"""
Autonomous navigation agent orchestration.

Connects native LLM function calling with deterministic
navigation tools, maintains conversation state, handles
bounded execution, and records structured execution logs.
"""

import json

from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
from typing import Callable

from navigation.scene import (
    SceneError,
    constraints_applied,
)

from navigation.route_selection import RouteSelectionLimitError

from navigation.planner import (
    MAX_PLANNING_ATTEMPTS,
)

from .llm_client import (
    LLMClient,
    LLMError,
)

from .prompts import (
    build_initial_messages,
    TOOL_CALL_REMINDER,
)

from .session import TaskState

from .tools import (
    NavigationTools,
    ToolRequestError,
    ToolExecutionError,
    get_tool_definitions,
    finalization_status,
    authorize_tool,
)


# ============================================================
# Agent execution constants
# ============================================================

MAX_AGENT_STEPS = 64

MAX_AGENT_TOOL_CALLS = 128

MAX_CORRECTION_RETRIES = 3

VALID_ERROR_CODES = (
    "MALFORMED_INPUT",
    "TOOL_FAILURE",
    "LLM_FAILURE",
    "OTHER",
)


# ============================================================
# Structured JSONL execution logger
# ============================================================

class JsonlLogger:
    """
    Append structured execution events to a JSONL file.

    Every event contains a timestamp and run identifier.
    Separate requests can share the same log file.
    """

    def __init__(
        self,
        file_path: str | Path,
    ):

        self.file_path = Path(
            file_path
        )

        self.file_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.run_id = uuid4().hex

    def __call__(
        self,
        event: dict,
    ) -> None:

        record = {
            "timestamp": datetime.now(
                timezone.utc
            ).isoformat(),
            "run_id": self.run_id,
            **event,
        }

        line = json.dumps(
            record,
            ensure_ascii=False,
            allow_nan=False,
        )

        with self.file_path.open(
            "a",
            encoding="utf-8",
        ) as file:

            file.write(line + "\n")


# ============================================================
# Schema-compatible error result
# ============================================================

def build_error_result(
    request: str,
    code: str,
    message: str,
    task: TaskState | None = None,
    scene_id: str = "unknown",
) -> dict:
    """
    Construct an assignment-compatible error result.

    Supports failures occurring both before and after
    navigation task initialization.
    """

    if code not in VALID_ERROR_CODES:

        code = "OTHER"

    if task is not None:

        scene_id = task.scene.id

        preference = task.scene.preference

        constraints = constraints_applied(
            task.scene
        )

        attempts = task.attempts

    else:

        preference = None

        constraints = None

        attempts = 0

    if (
        not isinstance(scene_id, str)
        or not scene_id.strip()
    ):

        scene_id = "unknown"

    if not isinstance(request, str):

        request = str(request)

    if (
        not isinstance(message, str)
        or not message.strip()
    ):

        message = (
            "Navigation execution failed."
        )

    return {
        "schema_version": "1.0",
        "scene_id": scene_id,
        "request": request,
        "status": "error",
        "preference": preference,
        "constraints_applied": constraints,
        "routes": [],
        "recommended_route_id": None,
        "attempts": min(
            MAX_PLANNING_ATTEMPTS,
            max(0, attempts),
        ),
        "max_attempts": MAX_PLANNING_ATTEMPTS,
        "error": {
            "code": code,
            "message": message,
        },
        "explanation": message,
    }


# ============================================================
# LLM context management
# ============================================================

MAX_CONTEXT_TURNS = 3

MAX_CONTEXT_ATTEMPT_HISTORY = 4


def compact_route(route: dict) -> dict:
    """Expose route metrics without unnecessary geometry."""

    keys = (
        "id",
        "rank",
        "length_m",
        "min_clearance_m",
        "clearance_unbounded",
        "valid",
        "failed_checks",
        "structural_errors",
    )

    compact = {
        key: route[key]
        for key in keys
        if key in route
    }

    if "waypoints" in route:
        compact["waypoint_count"] = len(
            route["waypoints"]
        )

    if "validation" in route:
        compact["validation_status"] = (
            route["validation"].get("status")
        )

    return compact


def compact_task_state(state: dict) -> dict:
    """Create a concise, non-mutating task-state snapshot."""

    compact = dict(state)

    if "selected_routes" in compact:

        compact["selected_routes"] = [
            compact_route(route)
            for route in compact["selected_routes"]
        ]

    if "recent_attempts" in compact:

        compact["recent_attempts"] = (
            compact["recent_attempts"][
                -MAX_CONTEXT_ATTEMPT_HISTORY:
            ]
        )

    return compact


def compact_tool_response(result: dict) -> dict:
    """Reduce tool responses only for LLM consumption."""

    compact = dict(result)

    for key in (
        "routes",
        "rejected_examples",
    ):

        if key in compact:

            compact[key] = [
                compact_route(route)
                for route in compact[key]
            ]

    if isinstance(
        compact.get("state"),
        dict,
    ):

        compact["state"] = compact_task_state(
            compact["state"]
        )

        # rank_routes already supplies the ranked-route
        # metrics at the top level. Avoid duplicating them.
        if "routes" in compact:

            compact["state"].pop(
                "selected_routes",
                None,
            )

    return compact



def deduplicate_tool_context(
    conversation: list[dict],
    current_state: dict,
) -> tuple[list[dict], int]:
    """
    Remove only repeated state fields from outgoing
    tool history.

    Original conversation messages and deterministic
    task state remain unchanged.
    """
    projected = []
    saved_bytes = 0

    repeatable_fields = (
        "constraints_applied",
        "selected_routes",
        "recent_attempts",
    )

    def canonical(value):
        return json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )

    for message in conversation:

        if message.get("role") != "tool":
            projected.append(message)
            continue

        original = message.get("content")

        if not isinstance(original, str):
            projected.append(message)
            continue

        try:
            payload = json.loads(original)

        except (TypeError, ValueError):
            projected.append(message)
            continue

        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("state"), dict)
            or "state_equal_to_current" in payload
        ):
            projected.append(message)
            continue

        state = payload["state"]

        try:
            matching = [
                key
                for key in repeatable_fields
                if key in state
                and key in current_state
                and canonical(state[key])
                == canonical(current_state[key])
            ]

            if not matching:
                projected.append(message)
                continue

            reduced = dict(payload)

            reduced["state"] = {
                key: value
                for key, value in state.items()
                if key not in matching
            }

            reduced["state_equal_to_current"] = matching

            content = json.dumps(
                reduced,
                ensure_ascii=False,
                allow_nan=False,
                separators=(",", ":"),
            )

        except (TypeError, ValueError):
            projected.append(message)
            continue

        difference = (
            len(original.encode("utf-8"))
            - len(content.encode("utf-8"))
        )

        if difference > 0:

            projected.append({
                **message,
                "content": content,
            })

            saved_bytes += difference

        else:
            projected.append(message)

    return projected, saved_bytes


def build_bounded_llm_messages(
    task: TaskState,
    messages: list[dict],
) -> list[dict]:
    """
    Supply the current authoritative state together with
    a bounded number of complete conversation turns.

    Assistant tool calls and their associated tool responses
    are retained together.
    """

    current_state = compact_task_state(
        task.summary()
    )

    initial_messages = build_initial_messages(
        scene=task.scene,
        request=task.request,
        task_state=current_state,
    )

    initial_messages[0]["content"] += (
        "\n\nThe supplied task_state is the current "
        "authoritative state. If constraints_updated is "
        "true, the constraint-update phase for this "
        "request has already been completed. Do not "
        "repeat successful updates unnecessarily. "
        "Submit all explicitly requested constraint changes "
        "together in a single update_constraints call. "
        "Do not split related constraint changes across "
        "multiple tool calls. The controller may perform "
        "a deterministic infeasibility check immediately "
        "after a successful constraint update. "
        "Continue from the current planning state. "
        "Tool responses may contain summarized route "
        "metrics instead of full waypoint coordinates."
    )

    conversation = messages[2:]

    assistant_indices = [
        index
        for index, message in enumerate(conversation)
        if message.get("role") == "assistant"
    ]

    if len(assistant_indices) > MAX_CONTEXT_TURNS:

        start_index = assistant_indices[
            -MAX_CONTEXT_TURNS
        ]

        conversation = conversation[start_index:]

    compact_conversation, saved_bytes = (
        deduplicate_tool_context(
            conversation=conversation,
            current_state=current_state,
        )
    )

    context_note = (
        "\n\nIn historical tool results, state_equal_to_current "
        "lists fields omitted from state because they exactly "
        "match current task_state. Other state fields retain "
        "their original historical values."
    )

    context_note_bytes = len(
        context_note.encode("utf-8")
    )

    if saved_bytes > context_note_bytes:

        initial_messages[0]["content"] += (
            context_note
        )

        conversation = compact_conversation

    return initial_messages + conversation




# ============================================================
# State-aware LLM tool availability
# ============================================================

def get_available_tools(
    task: TaskState,
) -> list[dict]:
    """
    Expose only tools permitted by the shared authorization
    policy and relevant to the current navigation phase.

    Before constraint processing, the LLM already receives
    the authoritative scene and task state. Therefore, expose
    only update_constraints during this initial phase.

    Preserve state inspection and other authorized tools
    during subsequent planning phases.
    """

    available_tools = []

    for tool in get_tool_definitions():

        name = tool["function"]["name"]

        # ------------------------------------------------
        # Initial constraint interpretation phase
        # ------------------------------------------------

        if (
            not task.constraints_updated
            and name != "update_constraints"
        ):

            continue

        # ------------------------------------------------
        # Preserve shared security authorization
        # ------------------------------------------------

        try:

            authorize_tool(
                task,
                name,
            )

        except ToolRequestError:

            continue

        available_tools.append(tool)

    return available_tools


# ============================================================
# Autonomous navigation agent
# ============================================================

class NavigationAgent:
    """
    Autonomous tool-calling navigation agent.

    The LLM chooses actions.
    Deterministic tools execute and validate those actions.
    """

    def __init__(
        self,
        llm_client=None,
        event_sink: Callable[[dict], None] | None = None,
        generator: Callable | None = None,
        max_agent_steps: int = MAX_AGENT_STEPS,
    ):

        if (
            isinstance(max_agent_steps, bool)
            or not isinstance(max_agent_steps, int)
            or not 1 <= max_agent_steps <= MAX_AGENT_STEPS
        ):

            raise ValueError(
                f"max_agent_steps must be between 1 and "
                f"{MAX_AGENT_STEPS}."
            )

        self.llm_client = llm_client

        self.event_sink = event_sink

        self.generator = generator

        self.max_agent_steps = max_agent_steps

        self.messages = []

        self.tools = None

    # --------------------------------------------------------
    # Event logging
    # --------------------------------------------------------

    def emit_event(
        self,
        event: dict,
    ) -> None:

        if self.event_sink is not None:

            self.event_sink(event)

    def emit(
        self,
        event: str,
        **details,
    ) -> None:

        self.emit_event(
            {
                "event": event,
                **details,
            }
        )

    # --------------------------------------------------------
    # LLM client initialization
    # --------------------------------------------------------

    def initialize_llm(self):

        if self.llm_client is None:

            self.llm_client = LLMClient(
                on_retry=self.emit_event
            )

        elif isinstance(
            self.llm_client,
            LLMClient,
        ):

            # Preserve an existing retry callback if configured.
            if self.llm_client.on_retry is None:

                self.llm_client.on_retry = (
                    self.emit_event
                )

        return self.llm_client


    # --------------------------------------------------------
    # Telemetry-aware LLM execution
    # --------------------------------------------------------

    def chat_with_telemetry(
        self,
        llm,
        messages: list[dict],
        tools: list[dict],
        step: int,
    ) -> dict:
        """
        Associate provider telemetry with the current
        autonomous agent decision.

        Preserve the original LLM response and existing
        callback configuration.
        """

        # Offline and custom clients remain compatible.
        if not isinstance(llm, LLMClient):

            return llm.chat(
                messages=messages,
                tools=tools,
            )

        previous_callback = llm.on_telemetry

        def forward_telemetry(event: dict) -> None:

            # Associate the event with the current
            # autonomous planning step.
            try:

                self.emit_event(
                    {
                        **event,
                        "step": step,
                    }
                )

            except Exception:

                pass

            # Preserve independently configured callbacks
            # without duplicating the execution log.
            if (
                previous_callback is not None
                and previous_callback != self.emit_event
                and previous_callback != self.event_sink
            ):

                try:

                    previous_callback(event)

                except Exception:

                    pass

        # Attach telemetry for this LLM operation only.
        llm.on_telemetry = forward_telemetry

        try:

            return llm.chat(
                messages=messages,
                tools=tools,
            )

        finally:

            # Restore the previous callback even when
            # API execution fails.
            llm.on_telemetry = previous_callback

    # --------------------------------------------------------
    # Tool response construction
    # --------------------------------------------------------

    def append_tool_response(
        self,
        tool_call_id: str,
        result: dict,
    ) -> None:
        """
        Append compact execution feedback while preserving
        the original native tool-call identifier.
        """

        compact_result = compact_tool_response(
            result
        )

        self.messages.append(
            {
                "role": "tool",
                "tool_call_id": tool_call_id,
                "content": json.dumps(
                    compact_result,
                    ensure_ascii=False,
                    allow_nan=False,
                    separators=(",", ":"),
                ),
            }
        )

    # --------------------------------------------------------
    # Agent correction feedback
    # --------------------------------------------------------

    def append_correction(
        self,
        reason: str,
    ) -> None:

        self.messages.append(
            {
                "role": "user",
                "content": (
                    f"Navigation controller feedback: "
                    f"{reason}\n\n"
                    f"{TOOL_CALL_REMINDER}"
                ),
            }
        )

    # --------------------------------------------------------
    # Successful task completion
    # --------------------------------------------------------

    def complete(
        self,
        result: dict,
    ) -> dict:

        self.emit(
            "request_completed",
            status=result["status"],
            attempts=result["attempts"],
            routes_count=len(
                result["routes"]
            ),
            recommended_route_id=(
                result["recommended_route_id"]
            ),
            explanation=result["explanation"],
        )

        return result

    # --------------------------------------------------------
    # Graceful failure handling
    # --------------------------------------------------------

    def fail(
        self,
        task: TaskState,
        code: str,
        message: str,
    ) -> dict:

        task.finalized = True

        result = build_error_result(
            request=task.request,
            code=code,
            message=message,
            task=task,
        )

        # A logging failure must not prevent construction
        # of the mandatory error result.
        try:

            self.emit(
                "request_failed",
                status="error",
                error_code=code,
                message=message,
                attempts=task.attempts,
            )

        except Exception:

            pass

        return result

    # --------------------------------------------------------
    # Deterministic safety finalization
    # --------------------------------------------------------

    def finalize_if_ready(
        self,
        reason: str,
    ) -> dict | None:
        """
        Finalize only when deterministic termination
        conditions already permit completion.

        This does not generate additional routes or
        choose a navigation strategy on behalf of the LLM.
        """

        try:

            finalization_status(
                self.tools.task
            )

        except ToolRequestError:

            return None

        self.emit(
            "controller_finalization",
            reason=reason,
        )

        response = self.tools.execute(
            "finalize_result",
            {},
        )

        if (
            response.get("ok")
            and self.tools.final_result is not None
        ):

            return self.complete(
                self.tools.final_result
            )

        return None

    # ========================================================
    # Main agent loop
    # ========================================================

    def run(
        self,
        task: TaskState,
    ) -> dict:
        """
        Execute one complete navigation request.

        Each iteration allows the LLM to inspect the
        conversation, choose tools, receive feedback,
        and decide its next action.
        """

        try:

            llm = self.initialize_llm()

            self.tools = NavigationTools(
                task=task,
                event_sink=self.emit_event,
                generator=self.generator,
            )

            self.messages = (
                build_initial_messages(
                    scene=task.scene,
                    request=task.request,
                    task_state=task.summary(),
                )
            )

            correction_count = 0

            total_tool_calls = 0

            self.emit(
                "request_started",
                scene_id=task.scene.id,
                request=task.request,
                preference=task.scene.preference,
                maximum_planning_attempts=(
                    MAX_PLANNING_ATTEMPTS
                ),
                maximum_agent_steps=(
                    self.max_agent_steps
                ),
            )

            # ------------------------------------------------
            # Autonomous LLM decision loop
            # ------------------------------------------------

            for step in range(
                1,
                self.max_agent_steps + 1,
            ):

                # Stop deterministically when the planning
                # budget is exhausted.
                if task.budget_exhausted:

                    result = self.finalize_if_ready(
                        "Planning attempt budget exhausted."
                    )

                    if result is not None:

                        return result

                # Construct a bounded, current-state context.
                llm_messages = build_bounded_llm_messages(
                    task,
                    self.messages,
                )

                # Select the tools permitted by the
                # current deterministic task state.

                available_tools = (
                    get_available_tools(task)
                )

                # Record the exact tools offered to the LLM.

                available_tool_names = [
                    tool["function"]["name"]
                    for tool in available_tools
                ]

                tool_schema_bytes = len(
                    json.dumps(
                        available_tools,
                        ensure_ascii=False,
                        allow_nan=False,
                    ).encode("utf-8")
                )


                context_bytes = len(
                    json.dumps(
                        llm_messages,
                        ensure_ascii=False,
                        allow_nan=False,
                    ).encode("utf-8")
                )

                self.emit(
                    "llm_call",
                    step=step,
                    planning_attempts=task.attempts,
                    remaining_attempts=(
                        task.remaining_attempts
                    ),
                    message_count=len(
                        llm_messages
                    ),
                    original_message_count=len(
                        self.messages
                    ),
                    context_bytes=context_bytes,
                    available_tools=(
                        available_tool_names
                    ),
                    available_tool_count=len(
                        available_tools
                    ),
                    tool_schema_bytes=(
                        tool_schema_bytes
                    ),
                )

                # Ask the LLM to choose its next action
                # while recording actual API telemetry.

                assistant_message = self.chat_with_telemetry(
                    llm=llm,
                    messages=llm_messages,
                    tools=available_tools,
                    step=step,
                )

                self.messages.append(
                    assistant_message
                )

                tool_calls = (
                    assistant_message.get(
                        "tool_calls"
                    ) or []
                )

                self.emit(
                    "llm_response",
                    step=step,
                    tool_count=len(
                        tool_calls
                    ),
                    selected_tools=[
                        call["function"]["name"]
                        for call in tool_calls
                    ],
                )

                # --------------------------------------------
                # Handle responses without native tool calls
                # --------------------------------------------

                if not tool_calls:

                    # The agent may produce a natural-language
                    # answer after all deterministic work is done.
                    # Finalize only if the current state permits.
                    result = self.finalize_if_ready(
                        "Agent returned text after reaching "
                        "a valid termination condition."
                    )

                    if result is not None:

                        return result

                    correction_count += 1

                    if (
                        correction_count
                        > MAX_CORRECTION_RETRIES
                    ):

                        return self.fail(
                            task,
                            "LLM_FAILURE",
                            "The LLM repeatedly failed to "
                            "select a required navigation tool.",
                        )

                    self.emit(
                        "agent_retry",
                        step=step,
                        retry=correction_count,
                        reason="Missing native tool call.",
                    )

                    self.append_correction(
                        "The task is incomplete. "
                        "Use a registered navigation tool."
                    )

                    continue

                # --------------------------------------------
                # Execute LLM-selected tool calls
                # --------------------------------------------

                for call in tool_calls:

                    total_tool_calls += 1

                    if (
                        total_tool_calls
                        > MAX_AGENT_TOOL_CALLS
                    ):

                        result = self.finalize_if_ready(
                            "Agent tool-call safety "
                            "limit reached."
                        )

                        if result is not None:

                            return result

                        return self.fail(
                            task,
                            "LLM_FAILURE",
                            "Agent tool-call safety limit "
                            "was reached before navigation "
                            "could be completed.",
                        )

                    tool_call_id = call["id"]

                    function = call["function"]

                    tool_name = function["name"]

                    tool_arguments = function[
                        "arguments"
                    ]

                    # Execute the actual selected function.
                    tool_result = (
                        self.tools.execute(
                            tool_name,
                            tool_arguments,
                            offered_tools=set(
                                available_tool_names
                            ),
                        )
                    )

                    # Return real execution feedback.
                    self.append_tool_response(
                        tool_call_id,
                        tool_result,
                    )

                    # ----------------------------------------
                    # Recover from rejected tool requests
                    # ----------------------------------------

                    if not tool_result.get(
                        "ok",
                        False,
                    ):

                        correction_count += 1

                        self.emit(
                            "agent_correction",
                            step=step,
                            tool=tool_name,
                            correction=correction_count,
                            reason=tool_result.get(
                                "error",
                                "Tool request rejected.",
                            ),
                        )

                        if (
                            correction_count
                            > MAX_CORRECTION_RETRIES
                        ):

                            result = (
                                self.finalize_if_ready(
                                    "Agent correction "
                                    "budget exhausted."
                                )
                            )

                            if result is not None:

                                return result

                            return self.fail(
                                task,
                                "LLM_FAILURE",
                                "The agent repeatedly "
                                "requested invalid or "
                                "unsupported tool actions.",
                            )

                    
                    else:

                        # A successful tool execution resets
                        # the consecutive correction counter.
                        correction_count = 0

                        # ====================================
                        # Early mathematical infeasibility
                        # ====================================

                        if (
                            tool_name == "update_constraints"
                            and task.constraints_updated
                            and task.attempts == 0
                            and len(tool_calls) == 1
                        ):

                            self.emit(
                                "controller_precheck",
                                reason=(
                                    "Checking mathematical "
                                    "feasibility before route "
                                    "generation."
                                ),
                                attempts=task.attempts,
                            )

                            precheck_result = (
                                self.tools.execute(
                                    "check_infeasibility",
                                    {},
                                )
                            )

                            # A completed precheck does not
                            # necessarily establish feasibility.
                            # Finalize only when the existing
                            # deterministic checker proves
                            # mathematical infeasibility.

                            if (
                                precheck_result.get(
                                    "ok",
                                    False,
                                )
                                and precheck_result.get(
                                    "proven_infeasible",
                                    False,
                                )
                                and task.proof is not None
                            ):

                                result = (
                                    self.finalize_if_ready(
                                        "Mathematical "
                                        "infeasibility proven "
                                        "before route generation."
                                    )
                                )

                                if result is not None:

                                    return result

                    # ----------------------------------------
                    # Normal agent-requested finalization
                    # ----------------------------------------


                    # ----------------------------------------
                    # Normal agent-requested finalization
                    # ----------------------------------------

                    if (
                        task.finalized
                        and self.tools.final_result
                        is not None
                    ):

                        return self.complete(
                            self.tools.final_result
                        )


                    # ----------------------------------------
                    # Intelligent controller finalization
                    # ----------------------------------------

                    # Avoid an additional LLM round trip
                    # when a successful deterministic
                    # operation has already satisfied the
                    # navigation termination conditions.

                    if (
                        len(tool_calls) == 1
                        and tool_result.get("ok", False)
                        and not task.finalized
                        and not task.budget_exhausted
                        and (
                            tool_name == "generate_routes"
                            or (
                                tool_name
                                == "check_infeasibility"
                                and task.proof is not None
                            )
                        )
                    ):

                        result = self.finalize_if_ready(
                            "Deterministic termination "
                            "conditions satisfied after "
                            f"successful {tool_name}."
                        )

                        if result is not None:
                            return result


                    # Stop immediately after consuming
                    # the last planning attempt.
                    if task.budget_exhausted:

                        result = self.finalize_if_ready(
                            "Planning attempt limit reached."
                        )

                        if result is not None:

                            return result

                # The conversation now contains the
                # tool results. The next LLM turn can
                # inspect them and decide another action.

            # ------------------------------------------------
            # Agent step safety limit
            # ------------------------------------------------

            result = self.finalize_if_ready(
                "Agent-step safety limit reached."
            )

            if result is not None:

                return result

            return self.fail(
                task,
                "LLM_FAILURE",
                "The autonomous agent reached its execution "
                "step limit before satisfying the navigation "
                "termination conditions.",
            )

        # ====================================================
        # Exception handling
        # ====================================================

        except LLMError as exc:

            return self.fail(
                task,
                "LLM_FAILURE",
                str(exc),
            )

        except (
            ToolExecutionError,
            RouteSelectionLimitError,
        ) as exc:

            return self.fail(
                task,
                "TOOL_FAILURE",
                str(exc),
            )

        except SceneError as exc:

            return self.fail(
                task,
                "MALFORMED_INPUT",
                str(exc),
            )

        except Exception:

            # Do not expose unnecessary exception internals,
            # provider credentials, or confidential data.
            return self.fail(
                task,
                "OTHER",
                "An unexpected navigation execution "
                "failure occurred.",
            )


# ============================================================
# Convenience execution interface
# ============================================================

def run_agent(
    task: TaskState,
    llm_client=None,
    event_sink: Callable[[dict], None] | None = None,
    generator: Callable | None = None,
) -> dict:
    """Execute a navigation task through the autonomous agent."""

    agent = NavigationAgent(
        llm_client=llm_client,
        event_sink=event_sink,
        generator=generator,
    )

    return agent.run(task)