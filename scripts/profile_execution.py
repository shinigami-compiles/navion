
"""
NAVION execution performance profiler.

Analyzes recorded execution events exported from the
Execution Inspector without modifying navigation state.

Uses only the Python standard library.
"""

import argparse
import json

from collections import defaultdict
from datetime import datetime
from pathlib import Path


def parse_timestamp(value):

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def profile_execution(execution):

    events = execution.get("events", [])

    if not events:

        raise ValueError(
            "No execution events found."
        )

    durations = defaultdict(list)

    pending_llm = {}

    pending_tool = None

    unmatched_events = 0

    timestamps = []

    tool_sequence = []

    for event in events:

        timestamp = event.get("timestamp")

        if not timestamp:

            unmatched_events += 1
            continue

        current_time = parse_timestamp(
            timestamp
        )

        timestamps.append(
            current_time
        )

        event_name = event.get("event")


        # ------------------------------------------------
        # LLM call timing
        # ------------------------------------------------

        if event_name == "llm_call":

            pending_llm[
                event.get("step")
            ] = current_time

        elif event_name == "llm_response":

            step = event.get("step")

            started_at = pending_llm.pop(
                step,
                None,
            )

            if started_at is not None:

                elapsed = (
                    current_time - started_at
                ).total_seconds()

                if elapsed >= 0:

                    durations["LLM calls"].append(
                        elapsed
                    )

                else:

                    unmatched_events += 1


        # ------------------------------------------------
        # Tool execution timing
        # ------------------------------------------------

        elif event_name == "tool_call":

            if pending_tool is not None:

                unmatched_events += 1

            tool_name = event.get(
                "tool",
                "unknown",
            )

            pending_tool = (
                tool_name,
                current_time,
            )

            tool_sequence.append(
                tool_name
            )

        elif event_name in (
            "tool_result",
            "tool_failure",
            "tool_rejected",
        ):

            if pending_tool is None:

                continue

            tool_name, started_at = pending_tool

            if event.get("tool") != tool_name:

                continue

            elapsed = (
                current_time - started_at
            ).total_seconds()

            if elapsed >= 0:

                durations[tool_name].append(
                    elapsed
                )

            else:

                unmatched_events += 1

            pending_tool = None


    # ----------------------------------------------------
    # Calculate recorded execution span
    # ----------------------------------------------------

    if not timestamps:

        raise ValueError(
            "No usable event timestamps found."
        )

    total_span = (
        max(timestamps) - min(timestamps)
    ).total_seconds()

    unmatched_events += len(
        pending_llm
    )

    if pending_tool is not None:

        unmatched_events += 1

    result = execution.get(
        "result",
        {},
    )


    # ----------------------------------------------------
    # Display profiling report
    # ----------------------------------------------------

    print("\n" + "=" * 64)

    print("NAVION EXECUTION PERFORMANCE REPORT")

    print("=" * 64)

    print(
        "Status:",
        result.get("status", "Unknown"),
    )

    print(
        "Planning attempts:",
        result.get("attempts", "Unknown"),
    )

    print(
        "Recorded events:",
        len(events),
    )

    print(
        f"Recorded time span: {total_span:.3f} s"
    )

    print("\n" + "-" * 64)

    print(
        f"{'Operation':<27}"
        f"{'Calls':>7}"
        f"{'Total (s)':>14}"
        f"{'Avg (s)':>14}"
    )

    print("-" * 64)


    ranked_operations = sorted(
        durations.items(),
        key=lambda item: sum(item[1]),
        reverse=True,
    )

    for operation, measurements in ranked_operations:

        count = len(measurements)

        total = sum(measurements)

        average = total / count

        print(
            f"{operation:<27}"
            f"{count:>7}"
            f"{total:>14.3f}"
            f"{average:>14.3f}"
        )


    print("\n" + "-" * 64)

    print("TOOL EXECUTION SEQUENCE")

    print("-" * 64)

    for index, tool in enumerate(
        tool_sequence,
        start=1,
    ):

        print(
            f"{index:02d}. {tool}"
        )


    print("\n" + "-" * 64)

    print(
        "Unmatched timing records:",
        unmatched_events,
    )

    if ranked_operations:

        print(
            "Largest measured time consumer:",
            ranked_operations[0][0],
        )

    print("=" * 64)
    # API token usage report
    print_api_usage_report(events)


# ============================================================
# API token usage and request accounting
# ============================================================

def print_api_usage_report(
    events: list[dict],
) -> None:
    """
    Print provider-reported API token usage.

    Missing usage remains unknown rather than being
    incorrectly treated as zero token consumption.
    """

    recorded = [
        event
        for event in events
        if isinstance(event, dict)
    ]

    def by_type(name):

        return [
            event
            for event in recorded
            if event.get("event") == name
        ]

    def valid_count(value):

        return (
            type(value) is int
            and value >= 0
        )

    def token_summary(rows, field):

        values = [
            row[field]
            for row in rows
            if valid_count(
                row.get(field)
            )
        ]

        if not values:
            return "N/A"

        return (
            f"{sum(values):,} "
            f"({len(values)}/{len(rows)} records)"
        )

    def attempt_key(event):

        attempt_id = event.get(
            "http_attempt_id"
        )

        if (
            not valid_count(attempt_id)
            or attempt_id == 0
        ):
            return None

        return (
            event.get("step"),
            attempt_id,
        )

    # --------------------------------------------------------
    # Event categorization
    # --------------------------------------------------------

    logical_calls = by_type(
        "llm_call"
    )

    attempts = by_type(
        "llm_http_attempt"
    )

    usage = by_type(
        "llm_usage"
    )

    failures = by_type(
        "llm_attempt_failed"
    )

    retries = by_type(
        "llm_retry"
    )

    print()
    print("=" * 64)
    print("API TOKEN USAGE AND REQUEST ACCOUNTING")
    print("=" * 64)

    print(
        f"Logical LLM calls: {len(logical_calls)}"
    )

    print(
        f"Recorded retry events: {len(retries)}"
    )

    # --------------------------------------------------------
    # Backward compatibility for older execution exports
    # --------------------------------------------------------

    if not (
        attempts
        or usage
        or failures
    ):

        print(
            "API telemetry: unavailable in this execution."
        )

        print(
            "Older exports and offline clients "
            "may not record usage."
        )

        return

    # --------------------------------------------------------
    # Usage completeness
    # --------------------------------------------------------

    full_fields = (
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
    )

    complete_usage = [
        event
        for event in usage
        if all(
            valid_count(
                event.get(field)
            )
            for field in full_fields
        )
    ]

    complete_keys = {
        attempt_key(event)
        for event in complete_usage
        if attempt_key(event) is not None
    }

    incomplete_attempts = sum(
        attempt_key(event) not in complete_keys
        for event in attempts
    )

    print(
        f"Recorded HTTP attempts: {len(attempts)}"
    )

    print(
        f"Recorded failure events: {len(failures)}"
    )

    print(
        "HTTP 429 failures: "
        f"{sum(event.get('status_code') == 429 for event in failures)}"
    )

    print(
        f"Usage records: {len(usage)}"
    )

    print(
        f"Complete usage records: {len(complete_usage)}"
    )

    print(
        "Recorded HTTP attempts without complete usage: "
        f"{incomplete_attempts}"
    )

    # --------------------------------------------------------
    # Aggregate token consumption
    # --------------------------------------------------------

    print()
    print("REPORTED TOKEN TOTALS")

    for label, field in (
        ("Input tokens", "prompt_tokens"),
        ("Output tokens", "completion_tokens"),
        ("Total tokens", "total_tokens"),
        ("Cached tokens", "cached_tokens"),
        ("Reasoning tokens", "reasoning_tokens"),
    ):

        print(
            f"{label:<20} "
            f"{token_summary(usage, field)}"
        )

    # --------------------------------------------------------
    # Token usage by autonomous agent step
    # --------------------------------------------------------

    print()
    print("TOKEN USAGE BY AGENT STEP")
    print("-" * 64)

    print(
        f"{'Step':<8}"
        f"{'HTTP':>7}"
        f"{'Input':>14}"
        f"{'Output':>14}"
        f"{'Total':>14}"
    )

    print("-" * 64)

    steps = sorted({
        event["step"]
        for event in (
            logical_calls
            + attempts
            + usage
            + failures
        )
        if valid_count(
            event.get("step")
        )
    })

    def known_total(rows, field):

        values = [
            row[field]
            for row in rows
            if valid_count(
                row.get(field)
            )
        ]

        return (
            f"{sum(values):,}"
            if values
            else "N/A"
        )

    for step in steps:

        step_usage = [
            event
            for event in usage
            if event.get("step") == step
        ]

        step_attempts = [
            event
            for event in attempts
            if event.get("step") == step
        ]

        print(
            f"{step:<8}"
            f"{len(step_attempts):>7}"
            f"{known_total(step_usage, 'prompt_tokens'):>14}"
            f"{known_total(step_usage, 'completion_tokens'):>14}"
            f"{known_total(step_usage, 'total_tokens'):>14}"
        )

    if not steps:

        print(
            "No step attribution recorded."
        )

    print("-" * 64)

    print(
        "Totals include only reported values; "
        "unknown usage is not zero."
    )

    print(
        "Cached/reasoning counts are not "
        "added to total tokens."
    )

    print(
        "Provider rate-limit accounting "
        "may differ from usage totals."
    )


def main():

    parser = argparse.ArgumentParser(
        description=(
            "Profile a NAVION execution JSON export."
        )
    )

    parser.add_argument(
        "execution",
        type=Path,
        help="Path to exported execution JSON.",
    )

    args = parser.parse_args()

    try:

        execution = json.loads(
            args.execution.read_text(
                encoding="utf-8-sig"
            )
        )

        profile_execution(
            execution
        )

    except (
        OSError,
        ValueError,
        TypeError,
        AttributeError,
    ) as error:

        parser.exit(
            1,
            f"Profiling failed: {error}\n",
        )


if __name__ == "__main__":

    main()
