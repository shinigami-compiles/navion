"""
HTTP API endpoints for NavAgent.

Provides structured communication between the
web frontend and the navigation integration service.
"""

import json
import math

from flask import (
    Blueprint,
    jsonify,
    request,
    current_app,
)

from werkzeug.exceptions import (
    BadRequest,
    HTTPException,
)

from .service import (
    NavigationService,
    ServiceError,
)


# ============================================================
# Standard API responses
# ============================================================

def success_response(
    data=None,
    status_code: int = 200,
):
    """Return a standardized successful response."""

    return jsonify(
        {
            "success": True,
            "data": data,
        }
    ), status_code


def error_response(
    message: str,
    code: str,
    status_code: int = 400,
):
    """Return a standardized API error response."""

    return jsonify(
        {
            "success": False,
            "error": {
                "code": code,
                "message": message,
            },
        }
    ), status_code


def _reject_duplicate_keys(pairs):
    """Reject repeated JSON object member names."""

    result = {}

    for key, value in pairs:

        if key in result:
            raise ValueError(
                "Duplicate JSON object key."
            )

        result[key] = value

    return result


def _reject_json_constant(value):
    """Reject NaN and Infinity JSON extensions."""

    raise ValueError(
        "Non-finite JSON constant."
    )


def _parse_finite_float(value):
    """Reject numbers exceeding floating-point range."""

    number = float(value)

    if not math.isfinite(number):
        raise ValueError(
            "Non-finite JSON number."
        )

    return number


def _validate_json_structure(data):
    """Bound parsed structure size and verify Unicode strings."""

    stack = [(data, 1)]

    node_count = 0

    while stack:

        value, depth = stack.pop()

        node_count += 1

        if (
            depth > MAX_JSON_DEPTH
            or node_count > MAX_JSON_NODES
        ):
            raise ValueError(
                "JSON structure limit exceeded."
            )

        if isinstance(value, dict):

            for key, child in value.items():

                key.encode("utf-8")

                stack.append(
                    (child, depth + 1)
                )

        elif isinstance(value, list):

            stack.extend(
                (child, depth + 1)
                for child in value
            )

        elif isinstance(value, str):

            value.encode("utf-8")


def _parse_request_json(raw_body):
    """Decode strict UTF-8 JSON with bounded structure."""

    data = json.loads(
        raw_body.decode("utf-8-sig"),
        object_pairs_hook=_reject_duplicate_keys,
        parse_constant=_reject_json_constant,
        parse_float=_parse_finite_float,
    )

    _validate_json_structure(data)

    return data


# ============================================================
# Request validation
# ============================================================


MAX_JSON_DEPTH = 16

MAX_JSON_NODES = 4_096

def get_json_body(
    allowed_fields: set[str] | None = None,
    required_fields: set[str] | None = None,
) -> dict:
    """Read and validate a JSON request body."""

    if not request.is_json:

        raise ServiceError(
            "Content-Type must be application/json.",
            code="UNSUPPORTED_CONTENT_TYPE",
            status_code=415,
        )

    try:

        data = _parse_request_json(
            request.get_data(cache=False)
        )

    except (
        BadRequest,
        ValueError,
        RecursionError,
    ) as error:

        raise ServiceError(
            "Request contains malformed or unsupported JSON.",
            code="INVALID_JSON",
            status_code=400,
        ) from error

    if not isinstance(data, dict):

        raise ServiceError(
            "Request body must be a JSON object.",
            code="INVALID_REQUEST_BODY",
            status_code=400,
        )

    if allowed_fields is not None:

        unknown_fields = (
            set(data) - allowed_fields
        )

        if unknown_fields:

            fields = ", ".join(
                sorted(unknown_fields)
            )

            raise ServiceError(
                f"Unsupported request fields: {fields}",
                code="UNKNOWN_FIELDS",
                status_code=400,
            )

    if required_fields is not None:

        missing_fields = (
            required_fields - set(data)
        )

        if missing_fields:

            fields = ", ".join(
                sorted(missing_fields)
            )

            raise ServiceError(
                f"Missing required fields: {fields}",
                code="MISSING_FIELDS",
                status_code=400,
            )

    return data


# ============================================================
# API blueprint factory
# ============================================================

def create_api_blueprint(
    service: NavigationService,
) -> Blueprint:
    """
    Create the navigation API blueprint.

    The service instance is supplied by the
    Flask application factory.
    """

    api = Blueprint(
        "navigation_api",
        __name__,
        url_prefix="/api",
    )

    # ========================================================
    # Error handling
    # ========================================================

    @api.errorhandler(ServiceError)
    def handle_service_error(error):

        response, status_code = error_response(
            message=error.message,
            code=error.code,
            status_code=error.status_code,
        )

        if error.retry_after is not None:

            response.headers["Retry-After"] = str(
                error.retry_after
            )

        return response, status_code

    @api.errorhandler(HTTPException)
    def handle_http_error(error):

        return error_response(
            message=error.description,
            code=f"HTTP_{error.code}",
            status_code=error.code or 500,
        )

    @api.errorhandler(Exception)
    def handle_unexpected_error(error):

        current_app.logger.exception(
            "Unexpected navigation API failure."
        )

        return error_response(
            message=(
                "An unexpected internal error occurred. "
                "Check the application logs."
            ),
            code="INTERNAL_SERVER_ERROR",
            status_code=500,
        )

    # ========================================================
    # Health endpoint
    # ========================================================

    @api.get("/health")
    def health():

        return success_response(
            {
                "status": "ok",
                "service": "NavAgent",
                "api_version": "1.0.0",
            }
        )

    # ========================================================
    # Dataset endpoints
    # ========================================================

    @api.get("/datasets")
    def list_datasets():

        datasets = service.list_datasets()

        return success_response(
            {
                "datasets": datasets,
                "count": len(datasets),
            }
        )

    @api.get("/datasets/<dataset_id>")
    def get_dataset(dataset_id):

        scene = service.get_dataset(
            dataset_id
        )

        return success_response(
            {
                "dataset_id": dataset_id,
                "scene": scene,
            }
        )

    # ========================================================
    # Custom scene validation
    # ========================================================

    @api.post("/scenes/validate")
    def validate_scene():

        data = get_json_body(
            allowed_fields={"scene"},
            required_fields={"scene"},
        )

        scene = (
            service.validate_custom_scene(
                data["scene"]
            )
        )

        return success_response(
            {
                "valid": True,
                "scene": scene,
                "obstacle_count": len(
                    scene["obstacles"]
                ),
            }
        )

    # ========================================================
    # Session creation
    # ========================================================

    @api.post("/sessions")
    def create_session():

        data = get_json_body(
            allowed_fields={
                "dataset_id",
                "scene",
            }
        )

        session = service.create_session(
            dataset_id=data.get("dataset_id"),
            scene_data=data.get("scene"),
        )

        return success_response(
            session,
            status_code=201,
        )

    # ========================================================
    # Session retrieval
    # ========================================================

    @api.get("/sessions/<session_id>")
    def get_session(session_id):

        session = service.get_session(
            session_id
        )

        return success_response(session)

    # ========================================================
    # Navigation execution
    # ========================================================

    @api.post("/sessions/<session_id>/runs")
    def execute_navigation(session_id):

        data = get_json_body(
            allowed_fields={"request"},
            required_fields={"request"},
        )

        execution = service.execute(
            session_id=session_id,
            request=data["request"],
        )

        return success_response(
            execution,
            status_code=201,
        )

    # ========================================================
    # Execution result and log retrieval
    # ========================================================

    @api.get(
        "/sessions/<session_id>/runs/<run_id>"
    )
    def get_execution(
        session_id,
        run_id,
    ):

        execution = service.get_run(
            session_id=session_id,
            run_id=run_id,
        )

        return success_response(
            execution
        )

    return api