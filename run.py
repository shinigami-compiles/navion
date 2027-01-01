"""Command-line entry point for the navigation agent."""

import argparse
import json
import os
import sys
import tempfile

from pathlib import Path

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

from navigation.scene import SceneError, load_scene

from agent.session import (
    load_session,
    save_session,
    create_task_state,
    session_from_task,
)

from agent.orchestrator import (
    JsonlLogger,
    build_error_result,
    run_agent,
)


PROJECT_ROOT = Path(__file__).resolve().parent

RESULT_SCHEMA_PATH = (
    PROJECT_ROOT / "schema" / "result.schema.json"
)

DEFAULT_LOG_PATH = (
    PROJECT_ROOT / "logs" / "sample_run.jsonl"
)


def parse_arguments(argv=None):
    """Parse command-line arguments."""

    parser = argparse.ArgumentParser(
        description=(
            "LLM-assisted, constraint-aware 3D navigation agent."
        )
    )

    parser.add_argument(
        "--scene",
        required=True,
        help="Path to the input scene JSON file.",
    )

    parser.add_argument(
        "--request",
        required=True,
        help="Natural-language navigation request.",
    )

    parser.add_argument(
        "--out",
        required=True,
        help="Path to the output result JSON file.",
    )

    parser.add_argument(
        "--session",
        default=None,
        help="Optional path to a persistent session JSON file.",
    )

    return parser.parse_args(argv)


def load_result_validator():
    """Load the original assignment result schema."""

    with RESULT_SCHEMA_PATH.open(
        "r",
        encoding="utf-8",
    ) as file:
        schema = json.load(file)

    Draft202012Validator.check_schema(schema)

    return Draft202012Validator(schema)


def validate_result(result, validator):
    """Validate the result against the assignment schema."""

    validator.validate(result)

    # Ensure the result contains only valid JSON values.
    json.dumps(result, allow_nan=False)


def write_result(output_path, result):
    """Atomically write the final result as JSON."""

    output_path = Path(output_path)

    output_path.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=output_path.parent,
            prefix=".result_",
            suffix=".tmp",
            delete=False,
        ) as file:

            temporary_path = Path(file.name)

            json.dump(
                result,
                file,
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )

            file.write("\n")

        os.replace(
            temporary_path,
            output_path,
        )

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def emit_event(logger, event):
    """Record a CLI event without masking the final result."""

    if logger is not None:
        try:
            logger(event)

        except (OSError, ValueError) as error:
            print(
                f"Warning: unable to record log: {error}",
                file=sys.stderr,
            )


def main(
    argv=None,
    *,
    llm_client=None,
    generator=None,
    log_path=None,
):
    """Execute a navigation request."""

    args = parse_arguments(argv)

    scene_path = Path(args.scene)
    output_path = Path(args.out)

    session_path = (
        Path(args.session)
        if args.session is not None
        else None
    )

    log_path = (
        Path(log_path)
        if log_path is not None
        else DEFAULT_LOG_PATH
    )

    request = args.request
    scene_id = scene_path.stem or "unknown"

    task = None
    logger = None
    validator = None

    # Prevent accidental overwriting of important input files.
    protected_paths = [
        scene_path,
        RESULT_SCHEMA_PATH,
        log_path,
    ]

    if session_path is not None:
        protected_paths.append(session_path)

        if session_path.resolve() in {
            scene_path.resolve(),
            RESULT_SCHEMA_PATH.resolve(),
            log_path.resolve(),
        }:
            print(
                "Error: session path conflicts with another file.",
                file=sys.stderr,
            )
            return 1

    if any(
        output_path.resolve() == path.resolve()
        for path in protected_paths
    ):
        print(
            "Error: output path conflicts with an input, "
            "session, schema, or log file.",
            file=sys.stderr,
        )
        return 1

    try:
        validator = load_result_validator()

        logger = JsonlLogger(log_path)

        emit_event(
            logger,
            {
                "event": "cli_started",
                "scene_path": str(scene_path),
                "request": request,
                "session_path": (
                    str(session_path)
                    if session_path is not None
                    else None
                ),
            },
        )

        if not request.strip():
            raise SceneError(
                "Navigation request cannot be empty."
            )

        # Load the supplied base scene.
        scene = load_scene(scene_path)

        scene_id = scene.id

        # Restore an existing session or create a fresh one.
        session = load_session(
            session_path,
            scene,
        )

        scene_id = session.scene.id

        # Initialize the current navigation task.
        task = create_task_state(
            session,
            request,
            scene_path.resolve().parent,
        )

        # Execute the LLM-controlled navigation workflow.
        result = run_agent(
            task,
            llm_client=llm_client,
            event_sink=logger,
            generator=generator,
        )

    except (SceneError, json.JSONDecodeError) as error:
        result = build_error_result(
            request=request,
            code="MALFORMED_INPUT",
            message=str(error),
            task=task,
            scene_id=scene_id,
        )

    except FileNotFoundError as error:
        code = (
            "OTHER"
            if validator is None
            else "MALFORMED_INPUT"
        )

        result = build_error_result(
            request=request,
            code=code,
            message=str(error),
            task=task,
            scene_id=scene_id,
        )

    except Exception as error:
        result = build_error_result(
            request=request,
            code="OTHER",
            message=(
                f"{type(error).__name__}: {error}"
            ),
            task=task,
            scene_id=scene_id,
        )

    # Validate the generated result before persistence.
    if validator is not None:
        try:
            validate_result(result, validator)

        except (ValidationError, ValueError, TypeError):
            result = build_error_result(
                request=request,
                code="OTHER",
                message=(
                    "Generated result failed JSON schema "
                    "validation."
                ),
                scene_id=scene_id,
            )

    # Update the persistent session only for non-error results.
    if (
        session_path is not None
        and task is not None
        and result["status"] != "error"
    ):
        try:
            updated_session = session_from_task(
                task,
                result["status"],
            )

            save_session(
                session_path,
                updated_session,
            )

        except Exception as error:
            result = build_error_result(
                request=request,
                code="OTHER",
                message=(
                    f"Unable to save session: {error}"
                ),
                task=task,
                scene_id=scene_id,
            )

    try:
        # Validate once more immediately before writing.
        if validator is not None:
            validate_result(result, validator)

        else:
            print(
                "Warning: result schema unavailable. "
                "Schema validation could not be performed.",
                file=sys.stderr,
            )

        write_result(
            output_path,
            result,
        )

    except Exception as error:
        print(
            f"Error: unable to write result: {error}",
            file=sys.stderr,
        )
        return 1

    emit_event(
        logger,
        {
            "event": "cli_result_written",
            "scene_id": result["scene_id"],
            "status": result["status"],
            "attempts": result["attempts"],
            "route_count": len(result["routes"]),
            "output_path": str(output_path),
            "schema_validated": validator is not None,
        },
    )

    print(f"Scene: {result['scene_id']}")
    print(f"Status: {result['status']}")
    print(f"Routes: {len(result['routes'])}")
    print(
        f"Attempts: {result['attempts']}"
        f"/{result['max_attempts']}"
    )

    if result["recommended_route_id"] is not None:
        print(
            "Recommended route: "
            f"{result['recommended_route_id']}"
        )

    print(f"Result written to: {output_path}")

    return 0


if __name__ == "__main__":
    sys.exit(main())