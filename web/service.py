"""
Web integration service for NavAgent.

Connects the existing navigation engine with the web
application without duplicating core navigation logic.
"""

import json
import re
import time
import math
import os
import stat

from collections import deque

from pathlib import Path
from threading import Lock
from uuid import uuid4
from datetime import datetime, timezone

from navigation.scene import (
    SceneError,
    SceneLimitError,
    MAX_SCENE_OBSTACLES,
    load_scene,
    scene_from_dict,
    scene_to_dict,
    constraints_applied,
)

from agent.session import (
    SessionState,
    session_from_dict,
    load_session,
    save_session,
    serialize_validation,
    MAX_PERSISTED_JSON_BYTES,
)

from run import (
    main as execute_navigation,
    load_result_validator,
    validate_result,
    write_result,
)

from jsonschema.exceptions import ValidationError
from navigation.validator import validate_route

# ============================================================
# Configuration
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATASETS_DIR = PROJECT_ROOT / "datasets"

SESSIONS_DIR = PROJECT_ROOT / "sessions"

MAX_REQUEST_LENGTH = 2000

MAX_EXECUTION_STARTS = 5

EXECUTION_RATE_WINDOW_SECONDS = 60

MAX_SESSION_CREATIONS = 15

SESSION_CREATION_RATE_WINDOW_SECONDS = 60

MAX_CUSTOM_OBSTACLES = MAX_SCENE_OBSTACLES

MAX_EXECUTION_LOG_BYTES = 16 * 1024 * 1024

MAX_EXECUTION_EVENT_BYTES = 1024 * 1024

MAX_EXECUTION_EVENTS = 20_000


MAX_STORED_SESSIONS = 100

MAX_STORED_RUNS_PER_SESSION = 100

MAX_SESSION_STORAGE_BYTES = 512 * 1024 * 1024

MAX_STORAGE_ENTRIES = 20_000

SESSION_STORAGE_HEADROOM = 1024 * 1024

EXECUTION_STORAGE_HEADROOM = 64 * 1024 * 1024

DATASET_FILES = {
    "case_a": "case_a.json",
    "case_b": "case_b.json",
    "case_c": "case_c.json",
}

IDENTIFIER_PATTERN = re.compile(r"[a-f0-9]{32}")


# ============================================================
# Service exceptions
# ============================================================

class ServiceError(Exception):
    """Represent a web service operation failure."""

    def __init__(
        self,
        message: str,
        code: str = "SERVICE_ERROR",
        status_code: int = 400,
        retry_after: int | None = None,
    ):
        super().__init__(message)

        self.message = message
        self.code = code
        self.status_code = status_code
        self.retry_after = retry_after


# ============================================================
# Utility functions
# ============================================================

def current_timestamp() -> str:
    """Return a timezone-aware UTC timestamp."""

    return datetime.now(timezone.utc).isoformat()


def _reject_duplicate_storage_keys(pairs):
    """Reject duplicate keys in persistent JSON data."""

    result = {}

    for key, value in pairs:

        if key in result:

            raise ValueError(
                "Duplicate stored JSON key."
            )

        result[key] = value

    return result


def read_json(file_path: Path) -> dict:
    """Read a bounded and strictly validated JSON object."""

    try:

        with file_path.open("rb") as file:

            raw_data = file.read(
                MAX_PERSISTED_JSON_BYTES + 1
            )

        if len(raw_data) > MAX_PERSISTED_JSON_BYTES:

            raise ValueError(
                "Stored JSON exceeds its size limit."
            )

        data = json.loads(
            raw_data.decode("utf-8"),
            object_pairs_hook=_reject_duplicate_storage_keys,
        )

        if not isinstance(data, dict):

            raise ValueError(
                "Expected a JSON object."
            )

        json.dumps(
            data,
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")

        return data

    except (
        OSError,
        ValueError,
        TypeError,
        RecursionError,
        OverflowError,
    ) as exc:

        raise ServiceError(
            "Stored navigation data is missing or invalid.",
            code="STORED_DATA_INVALID",
            status_code=409,
        ) from exc


def validate_identifier(
    value: str,
    field_name: str,
) -> str:
    """Validate a server-generated session or run ID."""

    if (
        not isinstance(value, str)
        or IDENTIFIER_PATTERN.fullmatch(value) is None
    ):

        raise ServiceError(
            f"Invalid {field_name}.",
            code="INVALID_IDENTIFIER",
            status_code=400,
        )

    return value


# ============================================================
# Navigation web service
# ============================================================

class NavigationService:
    """
    Manage navigation scenes, sessions, executions,
    and result retrieval for the web application.
    """

    def __init__(
        self,
        project_root: str | Path | None = None,
        storage_root: str | Path | None = None,
    ):

        self.project_root = (
            Path(project_root).resolve()
            if project_root is not None
            else PROJECT_ROOT
        )

        self.datasets_dir = (
            self.project_root / "datasets"
        )

        self.sessions_dir = (
            Path(storage_root).resolve()
            if storage_root is not None
            else self.project_root / "sessions"
        )

        self.sessions_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.execution_lock = Lock()

        self.storage_admission_lock = Lock()

        self.execution_start_times = deque()

        self.session_creation_lock = Lock()

        self.session_creation_times = deque()

    # ========================================================
    # Dataset management
    # ========================================================

    def get_dataset_path(
        self,
        dataset_id: str,
    ) -> Path:
        """Resolve a supported dataset safely."""

        if (
            not isinstance(dataset_id, str)
            or dataset_id not in DATASET_FILES
        ):

            raise ServiceError(
                "Unknown dataset.",
                code="DATASET_NOT_FOUND",
                status_code=404,
            )

        file_path = (
            self.datasets_dir
            / DATASET_FILES[dataset_id]
        )

        if not file_path.is_file():

            raise ServiceError(
                "Dataset file is unavailable.",
                code="DATASET_NOT_FOUND",
                status_code=404,
            )

        return file_path

    def get_dataset(
        self,
        dataset_id: str,
    ) -> dict:
        """Return complete geometry for a dataset."""

        file_path = self.get_dataset_path(
            dataset_id
        )

        try:

            scene = load_scene(file_path)

            return scene_to_dict(scene)

        except SceneError as error:

            raise ServiceError(
                str(error),
                code="INVALID_SCENE",
                status_code=422,
            ) from error

    def list_datasets(self) -> list[dict]:
        """List available predefined environments."""

        datasets = []

        for dataset_id in DATASET_FILES:

            file_path = (
                self.datasets_dir
                / DATASET_FILES[dataset_id]
            )

            if not file_path.is_file():
                continue

            scene = self.get_dataset(
                dataset_id
            )

            datasets.append(
                {
                    "dataset_id": dataset_id,
                    "scene_id": scene["id"],
                    "obstacle_count": len(
                        scene["obstacles"]
                    ),
                    "preference": scene["preference"],
                    "scene": scene,
                }
            )

        return datasets

    # ========================================================
    # Custom scene validation
    # ========================================================

    def validate_custom_scene(
        self,
        scene_data: dict,
    ) -> dict:
        """Validate a custom scene using the core engine."""

        try:

            scene = scene_from_dict(
                scene_data
            )

        except SceneLimitError as error:

            raise ServiceError(
                str(error),
                code="SCENE_LIMIT_EXCEEDED",
                status_code=422,
            ) from error

        except SceneError as error:

            raise ServiceError(
                str(error),
                code="INVALID_SCENE",
                status_code=422,
            ) from error

        return scene_to_dict(scene)

    # ========================================================
    # Session path management
    # ========================================================


    def _require_storage_path(
        self,
        path: Path,
    ) -> Path:
        """Reject storage paths outside the root or through links."""

        try:

            relative = path.relative_to(
                self.sessions_dir
            )

            if ".." in relative.parts:

                raise ValueError(
                    "Parent traversal is not allowed."
                )

            current = self.sessions_dir

            for part in (None, *relative.parts):

                if part is not None:

                    current = current / part

                if (
                    current.is_symlink()
                    or current.is_junction()
                ):

                    raise ValueError(
                        "Storage links are not allowed."
                    )

            resolved = path.resolve(
                strict=False
            )

            if (
                resolved != path
                or not resolved.is_relative_to(
                    self.sessions_dir
                )
            ):

                raise ValueError(
                    "Storage path escapes "
                    "its expected location."
                )

        except (
            OSError,
            RuntimeError,
            ValueError,
        ) as exc:

            raise ServiceError(
                "Stored session or execution path is unsafe.",
                code="UNSAFE_STORAGE_PATH",
                status_code=409,
            ) from exc

        return path

    def get_session_directory(
        self,
        session_id: str,
    ) -> Path:

        validate_identifier(
            session_id,
            "session ID",
        )

        session_dir = (
            self.sessions_dir / session_id
        )

        self._require_storage_path(
            session_dir
        )

        for filename in (
            "state.json",
            "metadata.json",
            "latest.json",
            "runs",
        ):

            self._require_storage_path(
                session_dir / filename
            )

        if not (
            session_dir / "state.json"
        ).is_file():

            raise ServiceError(
                "Navigation session was not found.",
                code="SESSION_NOT_FOUND",
                status_code=404,
            )

        return session_dir

    def get_run_directory(
        self,
        session_id: str,
        run_id: str,
    ) -> Path:

        session_dir = (
            self.get_session_directory(
                session_id
            )
        )

        validate_identifier(
            run_id,
            "run ID",
        )

        run_dir = (
            session_dir / "runs" / run_id
        )

        self._require_storage_path(
            run_dir
        )

        for filename in (
            "record.json",
            "result.json",
            "events.jsonl",
        ):

            self._require_storage_path(
                run_dir / filename
            )

        if not (
            run_dir / "record.json"
        ).is_file():

            raise ServiceError(
                "Navigation execution was not found.",
                code="RUN_NOT_FOUND",
                status_code=404,
            )

        return run_dir


    def _reserve_session_creation_slot(self) -> None:
        """Limit persistent session creation within a rolling window."""

        with self.session_creation_lock:

            now = time.monotonic()

            cutoff = now - SESSION_CREATION_RATE_WINDOW_SECONDS

            while (
                self.session_creation_times
                and self.session_creation_times[0] <= cutoff
            ):
                self.session_creation_times.popleft()

            if (
                len(self.session_creation_times)
                >= MAX_SESSION_CREATIONS
            ):

                retry_after = max(
                    1,
                    math.ceil(
                        self.session_creation_times[0]
                        + SESSION_CREATION_RATE_WINDOW_SECONDS
                        - now
                    ),
                )

                raise ServiceError(
                    f"Session creation rate limit reached. "
                    f"Please retry after {retry_after} seconds.",
                    code="SESSION_CREATION_RATE_LIMIT",
                    status_code=429,
                    retry_after=retry_after,
                )

            self.session_creation_times.append(now)


    def _check_storage_admission(
        self,
        session_dir: Path | None = None,
    ) -> None:
        """Verify bounded storage capacity before new work."""

        self._require_storage_path(
            self.sessions_dir
        )

        total_bytes = 0
        total_entries = 0
        session_count = 0
        run_count = 0

        target_runs = (
            session_dir / "runs"
            if session_dir is not None
            else None
        )

        pending = [
            (self.sessions_dir, 0)
        ]

        def storage_limit(message):

            return ServiceError(
                message,
                code="STORAGE_LIMIT_REACHED",
                status_code=507,
            )

        try:

            while pending:

                directory, depth = pending.pop()

                with os.scandir(directory) as entries:

                    for entry in entries:

                        total_entries += 1

                        if total_entries > MAX_STORAGE_ENTRIES:

                            raise storage_limit(
                                "Navigation storage contains too many entries."
                            )

                        try:

                            info = entry.stat(
                                follow_symlinks=False
                            )

                        except FileNotFoundError:

                            # An atomic temporary file may
                            # have been replaced concurrently.
                            continue

                        if (
                            stat.S_ISLNK(info.st_mode)

                            or getattr(
                                info,
                                "st_file_attributes",
                                0,
                            )
                            & stat.FILE_ATTRIBUTE_REPARSE_POINT
                        ):

                            raise ServiceError(
                                "Unsafe redirected storage entry.",
                                code="UNSAFE_STORAGE_PATH",
                                status_code=409,
                            )

                        path = Path(entry.path)

                        if stat.S_ISDIR(info.st_mode):

                            if depth >= 3:

                                raise storage_limit(
                                    "Unexpected nested storage directory."
                                )

                            if depth == 0:

                                session_count += 1

                            if (
                                target_runs is not None
                                and directory == target_runs
                            ):

                                run_count += 1

                            pending.append(
                                (path, depth + 1)
                            )

                        elif stat.S_ISREG(info.st_mode):

                            total_bytes += info.st_size

                            if (
                                total_bytes
                                > MAX_SESSION_STORAGE_BYTES
                            ):

                                raise storage_limit(
                                    "Navigation storage capacity is exhausted."
                                )

                        else:

                            raise ServiceError(
                                "Unsupported storage entry.",
                                code="UNSAFE_STORAGE_PATH",
                                status_code=409,
                            )

        except OSError as exc:

            raise ServiceError(
                "Unable to verify navigation storage.",
                code="STORAGE_UNAVAILABLE",
                status_code=503,
            ) from exc

        if session_dir is None:

            if session_count >= MAX_STORED_SESSIONS:

                raise storage_limit(
                    "Maximum stored session limit reached."
                )

            required_headroom = (
                SESSION_STORAGE_HEADROOM
            )

        else:

            if run_count >= MAX_STORED_RUNS_PER_SESSION:

                raise storage_limit(
                    "Maximum stored executions for this session reached."
                )

            required_headroom = (
                EXECUTION_STORAGE_HEADROOM
            )

        if (
            total_bytes + required_headroom
            > MAX_SESSION_STORAGE_BYTES
        ):

            raise storage_limit(
                "Insufficient navigation storage capacity."
            )


    # ========================================================
    # Session creation
    # ========================================================

    def create_session(
        self,
        dataset_id: str | None = None,
        scene_data: dict | None = None,
    ) -> dict:
        """
        Create a session from either a predefined
        dataset or a custom environment.
        """

        if (
            (dataset_id is None)
            == (scene_data is None)
        ):

            raise ServiceError(
                "Provide either a dataset or a custom scene.",
                code="INVALID_SESSION_INPUT",
                status_code=400,
            )

        if scene_data is not None:

            validated_scene = (
                self.validate_custom_scene(
                    scene_data
                )
            )

        else:

            validated_scene = (
                self.get_dataset(
                    dataset_id
                )
            )

        scene = scene_from_dict(
            validated_scene
        )

        self._reserve_session_creation_slot()

        with self.storage_admission_lock:

            self._check_storage_admission()

            session_id = uuid4().hex

            session_dir = (
                self.sessions_dir / session_id
            )

            self._require_storage_path(
                session_dir
            )

            session_dir.mkdir(
                parents=True,
                exist_ok=False,
            )

            (session_dir / "runs").mkdir()

        session = SessionState(
            scene=scene
        )

        save_session(
            session_dir / "state.json",
            session,
        )

        write_result(
            session_dir / "metadata.json",
            {
                "session_id": session_id,
                "dataset_id": dataset_id,
                "created_at": current_timestamp(),
            },
        )

        return self.get_session(
            session_id
        )


    def _read_session_metadata(
        self,
        session_id: str,
        session_dir: Path,
    ) -> dict:
        """Validate metadata against the requested session."""

        metadata = read_json(
            session_dir / "metadata.json"
        )

        dataset_id = metadata.get(
            "dataset_id"
        )

        created_at = metadata.get(
            "created_at"
        )

        if (
            metadata.get("session_id") != session_id

            or "dataset_id" not in metadata

            or (
                dataset_id is not None
                and (
                    not isinstance(dataset_id, str)
                    or dataset_id not in DATASET_FILES
                )
            )

            or not isinstance(created_at, str)
        ):

            raise ServiceError(
                "Stored session metadata is invalid.",
                code="STORED_DATA_INVALID",
                status_code=409,
            )

        try:

            timestamp = datetime.fromisoformat(
                created_at
            )

            if timestamp.utcoffset() is None:

                raise ValueError(
                    "Timestamp must include a timezone."
                )

        except (
            ValueError,
            OverflowError,
        ) as exc:

            raise ServiceError(
                "Stored session timestamp is invalid.",
                code="STORED_DATA_INVALID",
                status_code=409,
            ) from exc

        return metadata



    def _read_latest_run_id(
        self,
        session_id: str,
        session_dir: Path,
    ) -> str | None:
        """Verify the latest execution belongs to the session."""

        latest_path = (
            session_dir / "latest.json"
        )

        if not latest_path.exists():

            return None

        latest = read_json(
            latest_path
        )

        run_id = latest.get(
            "run_id"
        )

        if (
            not isinstance(run_id, str)
            or IDENTIFIER_PATTERN.fullmatch(run_id) is None
        ):

            raise ServiceError(
                "Stored latest execution identifier is invalid.",
                code="STORED_DATA_INVALID",
                status_code=409,
            )

        try:

            self.get_run_directory(
                session_id,
                run_id,
            )

        except ServiceError as exc:

            if exc.code != "RUN_NOT_FOUND":

                raise

            raise ServiceError(
                "Stored latest execution reference is invalid.",
                code="STORED_DATA_INVALID",
                status_code=409,
            ) from exc

        return run_id

    # ========================================================
    # Session retrieval
    # ========================================================

    def get_session(
        self,
        session_id: str,
    ) -> dict:
        """Retrieve the current persistent session state."""

        session_dir = (
            self.get_session_directory(
                session_id
            )
        )

        metadata = self._read_session_metadata(
            session_id,
            session_dir,
        )

        try:

            session = session_from_dict(
                read_json(
                    session_dir / "state.json"
                )
            )

        except (
            ValueError,
            TypeError,
            RecursionError,
            OverflowError,
        ) as exc:

            raise ServiceError(
                "Stored session state is invalid.",
                code="STORED_DATA_INVALID",
                status_code=409,
            ) from exc

        latest_run_id = self._read_latest_run_id(
            session_id,
            session_dir,
        )

        history = [
            {
                "timestamp": entry.get("timestamp"),
                "request": entry.get("request"),
                "scene_id": entry.get("scene_id"),
                "status": entry.get("status"),
                "preference": entry.get("preference"),
                "attempts": entry.get("attempts"),
                "distinct_routes": entry.get(
                    "distinct_routes"
                ),
            }
            for entry in session.history
        ]

        return {
            "session_id": session_id,
            "dataset_id": metadata.get("dataset_id"),
            "created_at": metadata["created_at"],
            "scene": scene_to_dict(session.scene),
            "latest_run_id": latest_run_id,
            "history": history,
        }

    # ========================================================
    # Natural-language request validation
    # ========================================================

    def validate_request(
        self,
        request: str,
    ) -> str:

        if (
            not isinstance(request, str)
            or not request.strip()
        ):

            raise ServiceError(
                "Navigation instruction cannot be empty.",
                code="INVALID_REQUEST",
                status_code=400,
            )

        if len(request) > MAX_REQUEST_LENGTH:

            raise ServiceError(
                (
                    "Navigation instruction exceeds "
                    f"{MAX_REQUEST_LENGTH} characters."
                ),
                code="REQUEST_TOO_LONG",
                status_code=400,
            )

        return request


    def _reserve_execution_slot(self) -> None:
        """Enforce the rolling limit while holding execution_lock."""

        now = time.monotonic()

        cutoff = now - EXECUTION_RATE_WINDOW_SECONDS

        while (
            self.execution_start_times
            and self.execution_start_times[0] <= cutoff
        ):
            self.execution_start_times.popleft()

        if len(self.execution_start_times) >= MAX_EXECUTION_STARTS:

            retry_after = max(
                1,
                math.ceil(
                    self.execution_start_times[0]
                    + EXECUTION_RATE_WINDOW_SECONDS
                    - now
                ),
            )

            raise ServiceError(
                f"Execution rate limit reached. "
                f"Please retry after {retry_after} seconds.",
                code="EXECUTION_RATE_LIMIT",
                status_code=429,
                retry_after=retry_after,
            )

        self.execution_start_times.append(now)

    # ========================================================
    # Navigation execution
    # ========================================================

    def execute(
        self,
        session_id: str,
        request: str,
        *,
        llm_client=None,
        generator=None,
    ) -> dict:
        """
        Execute a navigation instruction using the
        existing command-line entry point.

        Optional dependency injection is retained
        for offline automated testing.
        """

        request = self.validate_request(
            request
        )

        session_dir = (
            self.get_session_directory(
                session_id
            )
        )

        # Restrict the application to one active
        # navigation execution per service instance.

        if not self.execution_lock.acquire(
            blocking=False
        ):

            raise ServiceError(
                "Another navigation execution is running.",
                code="AGENT_BUSY",
                status_code=409,
            )

        try:

            self._read_session_metadata(
                session_id,
                session_dir,
            )

            self._read_latest_run_id(
                session_id,
                session_dir,
            )


            with self.storage_admission_lock:

                self._check_storage_admission(
                    session_dir=session_dir,
                )

            self._reserve_execution_slot()

            return self._execute_request(
                session_id,
                session_dir,
                request,
                llm_client=llm_client,
                generator=generator,
            )

        finally:

            self.execution_lock.release()

    def _execute_request(
        self,
        session_id: str,
        session_dir: Path,
        request: str,
        *,
        llm_client=None,
        generator=None,
    ) -> dict:

        run_id = uuid4().hex

        run_dir = (
            session_dir / "runs" / run_id
        )

        self._require_storage_path(
            run_dir
        )

        run_dir.mkdir(
            parents=True,
            exist_ok=False,
        )

        result_path = run_dir / "result.json"

        log_path = run_dir / "events.jsonl"

        session_path = (
            session_dir / "state.json"
        )

        # The persisted session contains the actual
        # active environment, including custom scenes.
        #
        # The base dataset path also allows the
        # original engine to resolve named obstacle
        # cases from the datasets directory.

        base_scene_path = (
            self.get_dataset_path("case_a")
        )

        started_at = current_timestamp()

        started_time = time.perf_counter()

        exit_code = execute_navigation(
            [
                "--scene",
                str(base_scene_path),
                "--request",
                request,
                "--out",
                str(result_path),
                "--session",
                str(session_path),
            ],
            llm_client=llm_client,
            generator=generator,
            log_path=log_path,
        )

        duration_seconds = round(
            time.perf_counter() - started_time,
            3,
        )

        if (
            exit_code != 0
            or not result_path.is_file()
        ):

            raise ServiceError(
                "The agent could not persist its result.",
                code="EXECUTION_FAILURE",
                status_code=500,
            )

        result = read_json(
            result_path
        )

        validator = load_result_validator()

        validate_result(
            result,
            validator,
        )

        # Retrieve the actual persisted scene after
        # execution, not the original base dataset.

        fallback_scene = load_scene(
            base_scene_path
        )

        session = load_session(
            session_path,
            fallback_scene,
        )

        record = {
            "session_id": session_id,
            "run_id": run_id,
            "request": request,
            "started_at": started_at,
            "completed_at": current_timestamp(),
            "duration_seconds": duration_seconds,
            "scene": scene_to_dict(session.scene),
            "scene_matches_result": (
                result["status"] != "error"
            ),
            "result": result,
        }

        write_result(
            run_dir / "record.json",
            record,
        )

        write_result(
            session_dir / "latest.json",
            {
                "run_id": run_id,
            },
        )

        return self.get_run(
            session_id,
            run_id,
        )

    # ========================================================
    # Execution log retrieval
    # ========================================================

    def read_execution_events(
        self,
        log_path: Path,
    ) -> list[dict]:
        """Read and validate bounded execution logs."""

        self._require_storage_path(log_path)

        events = []
        total_bytes = 0
        expected_run_id = None

        try:

            if not log_path.is_file():
                raise ValueError(
                    "Execution log is missing."
                )

            if (
                log_path.stat().st_size
                > MAX_EXECUTION_LOG_BYTES
            ):
                raise ValueError(
                    "Execution log exceeds its size limit."
                )

            with log_path.open("rb") as file:

                while True:

                    raw_line = file.readline(
                        MAX_EXECUTION_EVENT_BYTES + 1
                    )

                    if not raw_line:
                        break

                    total_bytes += len(raw_line)

                    if (
                        total_bytes
                        > MAX_EXECUTION_LOG_BYTES
                    ):
                        raise ValueError(
                            "Execution log exceeds its size limit."
                        )

                    if (
                        len(raw_line)
                        > MAX_EXECUTION_EVENT_BYTES
                    ):
                        raise ValueError(
                            "Execution event exceeds its size limit."
                        )

                    line = raw_line.decode(
                        "utf-8"
                    ).strip()

                    if not line:
                        continue

                    if (
                        len(events)
                        >= MAX_EXECUTION_EVENTS
                    ):
                        raise ValueError(
                            "Execution event limit exceeded."
                        )

                    event = json.loads(
                        line,
                        object_pairs_hook=(
                            _reject_duplicate_storage_keys
                        ),
                    )

                    if not isinstance(event, dict):
                        raise ValueError(
                            "Execution event must be an object."
                        )

                    json.dumps(
                        event,
                        ensure_ascii=False,
                        allow_nan=False,
                    ).encode("utf-8")

                    event_name = event.get("event")

                    if (
                        not isinstance(event_name, str)
                        or not event_name.strip()
                    ):
                        raise ValueError(
                            "Invalid execution event name."
                        )

                    run_id = event.get("run_id")

                    if (
                        not isinstance(run_id, str)
                        or IDENTIFIER_PATTERN.fullmatch(
                            run_id
                        ) is None
                    ):
                        raise ValueError(
                            "Invalid log execution identifier."
                        )

                    if expected_run_id is None:
                        expected_run_id = run_id

                    elif run_id != expected_run_id:
                        raise ValueError(
                            "Mixed execution identifiers."
                        )

                    timestamp = datetime.fromisoformat(
                        event["timestamp"]
                    )

                    if timestamp.utcoffset() is None:
                        raise ValueError(
                            "Invalid execution timestamp."
                        )

                    for field in (
                        "scene_path",
                        "session_path",
                        "output_path",
                    ):
                        event.pop(
                            field,
                            None,
                        )

                    events.append(event)

            if not events:
                raise ValueError(
                    "Execution log is empty."
                )

        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
            OverflowError,
        ) as exc:

            raise ServiceError(
                "Stored execution log is missing or invalid.",
                code="STORED_DATA_INVALID",
                status_code=409,
            ) from exc

        return events


    def _validate_execution_record(
        self,
        session_id: str,
        run_id: str,
        record: dict,
        result: dict,
    ) -> None:
        """Verify stored execution identity and result consistency."""

        validator = load_result_validator()

        try:
            validate_result(result, validator)

            if (
                record.get("session_id") != session_id
                or record.get("run_id") != run_id
                or record.get("result") != result
                or record.get("request") != result["request"]
            ):
                raise ValueError(
                    "Execution identity or result mismatch."
                )

            duration = record.get("duration_seconds")

            if (
                isinstance(duration, bool)
                or not isinstance(duration, (int, float))
                or not math.isfinite(duration)
                or duration < 0
            ):
                raise ValueError(
                    "Invalid execution duration."
                )

            for field in (
                "started_at",
                "completed_at",
            ):
                timestamp = datetime.fromisoformat(
                    record[field]
                )

                if timestamp.utcoffset() is None:
                    raise ValueError(
                        "Execution timestamp lacks timezone."
                    )

            scene = scene_from_dict(
                record["scene"]
            )

            scene_matches = (
                result["status"] != "error"
            )

            if (
                record.get("scene_matches_result")
                is not scene_matches
            ):
                raise ValueError(
                    "Invalid scene consistency flag."
                )

            if scene_matches:

                if (
                    result["scene_id"] != scene.id
                    or result["preference"] != scene.preference
                    or result["constraints_applied"]
                    != constraints_applied(scene)
                ):
                    raise ValueError(
                        "Result scene or constraint mismatch."
                    )

                for index, route in enumerate(
                    result["routes"],
                    start=1,
                ):
                    validation = validate_route(
                        scene,
                        route["waypoints"],
                    )

                    if not validation.valid:
                        raise ValueError(
                            "Stored route failed revalidation."
                        )

                    metrics = serialize_validation(
                        scene,
                        validation,
                    )

                    if (
                        route["id"] != f"R{index}"
                        or route["rank"] != index
                        or route["length_m"]
                        != metrics["length_m"]
                        or route["min_clearance_m"]
                        != metrics["min_clearance_m"]
                        or route["validation"]["checks"]
                        != metrics["checks"]
                    ):
                        raise ValueError(
                            "Stored route metrics mismatch."
                        )

            routes = result["routes"]

            expected_recommendation = (
                routes[0]["id"]
                if routes
                else None
            )

            if (
                result["recommended_route_id"]
                != expected_recommendation
            ):
                raise ValueError(
                    "Invalid recommended route reference."
                )

        except (
            ValidationError,
            ValueError,
            TypeError,
            KeyError,
            RecursionError,
            OverflowError,
        ) as exc:

            raise ServiceError(
                "Stored execution record failed integrity validation.",
                code="STORED_DATA_INVALID",
                status_code=409,
            ) from exc



    def _validate_execution_log(
        self,
        events: list[dict],
        result: dict,
    ) -> None:
        """Verify execution log boundaries and final outcome."""

        try:

            if not events:
                raise ValueError(
                    "Execution log is empty."
                )

            first = events[0]
            last = events[-1]

            if first.get("event") != "cli_started":
                raise ValueError(
                    "Execution start event is missing."
                )

            if last.get("event") != "cli_result_written":
                raise ValueError(
                    "Execution completion event is missing."
                )

            if (
                first.get("request")
                != result["request"]
            ):
                raise ValueError(
                    "Execution request mismatch."
                )

            if (
                last.get("scene_id")
                != result["scene_id"]

                or last.get("status")
                != result["status"]

                or type(last.get("attempts")) is not int

                or last.get("attempts")
                != result["attempts"]

                or type(last.get("route_count")) is not int

                or last.get("route_count")
                != len(result["routes"])
            ):
                raise ValueError(
                    "Execution completion data mismatch."
                )

        except (
            ValueError,
            TypeError,
            KeyError,
        ) as exc:

            raise ServiceError(
                "Stored execution log failed consistency validation.",
                code="STORED_DATA_INVALID",
                status_code=409,
            ) from exc

    # ========================================================
    # Execution result retrieval
    # ========================================================

    def get_run(
        self,
        session_id: str,
        run_id: str,
    ) -> dict:
        """Retrieve an execution and its actual event log."""

        run_dir = (
            self.get_run_directory(
                session_id,
                run_id,
            )
        )

        record = read_json(
            run_dir / "record.json"
        )

        result = read_json(
            run_dir / "result.json"
        )

        self._validate_execution_record(
            session_id,
            run_id,
            record,
            result,
        )

        record["events"] = (
            self.read_execution_events(
                run_dir / "events.jsonl"
            )
        )

        self._validate_execution_log(
            record["events"],
            result,
        )

        record["event_count"] = len(
            record["events"]
        )

        return record