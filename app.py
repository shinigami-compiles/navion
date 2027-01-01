"""
Main Flask application for NavAgent.

Provides the web interface and HTTP API for the
LLM-assisted, constraint-aware 3D navigation system.
"""
import os
from pathlib import Path
from flask import (
    Flask,
    render_template,
    request,
)

from werkzeug.exceptions import HTTPException

from web.api import (
    create_api_blueprint,
    error_response,
)

from web.service import NavigationService

from navigation.scene import MAX_SCENE_OBSTACLES


# ============================================================
# Application configuration
# ============================================================

APP_NAME = "NAVION"

APP_VERSION = "1.0.0"

APP_HOST = "127.0.0.1"

APP_PORT = 5050

MAX_REQUEST_BODY_SIZE = 256 * 1024


# ============================================================
# Flask application factory
# ============================================================

def create_app(
    config: dict | None = None,
    service: NavigationService | None = None,
) -> Flask:
    """
    Create and configure the Flask application.

    Configuration and service injection are supported
    for isolated automated testing.
    """

    app = Flask(
        __name__,
        template_folder="templates",
        static_folder="static",
    )

    # ========================================================
    # Core configuration
    # ========================================================
    """
    app.config.from_mapping(
        APP_NAME=APP_NAME,
        APP_VERSION=APP_VERSION,

        MAX_CONTENT_LENGTH=MAX_REQUEST_BODY_SIZE,

        TRUSTED_HOSTS=[
            "127.0.0.1",
            "localhost",
        ],

        DEBUG=False,
        TESTING=False,
    )

    if config is not None:

        app.config.update(
            config
        )
    """

    app.config.from_mapping(
        APP_NAME=APP_NAME,
        APP_VERSION=APP_VERSION,

        MAX_CONTENT_LENGTH=MAX_REQUEST_BODY_SIZE,

        TRUSTED_HOSTS=[
            "127.0.0.1",
            "localhost",
        ],

        PUBLIC_ORIGIN=None,

        DEBUG=False,
        TESTING=False,
    )

    # ========================================================
    # Render deployment configuration
    # ========================================================

    if os.environ.get("RENDER") == "true":

        render_hostname = os.environ.get(
            "RENDER_EXTERNAL_HOSTNAME",
            "",
        ).strip().lower()

        if (
            not render_hostname
            or not render_hostname.endswith(".onrender.com")
        ):
            raise RuntimeError(
                "Render external hostname configuration "
                "is missing or invalid."
            )

        app.config["TRUSTED_HOSTS"] = [
            render_hostname,
        ]

        app.config["PUBLIC_ORIGIN"] = (
            f"https://{render_hostname}"
        )

    if config is not None:

        app.config.update(
            config
        )

    app.json.sort_keys = False

    # ========================================================
    # Navigation service initialization
    # ========================================================

    navigation_service = (
        service
        if service is not None
        else NavigationService()
    )

    app.extensions["navigation_service"] = (
        navigation_service
    )

    # ========================================================
    # API blueprint registration
    # ========================================================

    app.register_blueprint(
        create_api_blueprint(
            navigation_service
        )
    )

    # ========================================================
    # Request protection
    # ========================================================

    @app.before_request
    def validate_request_origin():
        """
        Reject explicitly cross-origin requests that
        could modify local navigation sessions.

        Ordinary same-origin frontend requests and
        local command-line clients remain supported.
        """

        if not request.path.startswith("/api/"):
            return None

        if request.method not in {
            "POST",
            "PUT",
            "PATCH",
            "DELETE",
        }:
            return None

        if (
            request.headers.get(
                "Sec-Fetch-Site"
            ) == "cross-site"
        ):

            return error_response(
                message=(
                    "Cross-site API requests "
                    "are not allowed."
                ),
                code="CROSS_ORIGIN_REQUEST",
                status_code=403,
            )

        origin = request.headers.get(
            "Origin"
        )

        """
        expected_origin = (
            request.host_url.rstrip("/")
        )
        """

        expected_origin = (
            app.config["PUBLIC_ORIGIN"]
            or request.host_url.rstrip("/")
        )

        if (
            origin is not None
            and origin.rstrip("/")
            != expected_origin
        ):

            return error_response(
                message=(
                    "Cross-origin API requests "
                    "are not allowed."
                ),
                code="CROSS_ORIGIN_REQUEST",
                status_code=403,
            )

        return None

    # ========================================================
    # Response protection
    # ========================================================

    @app.after_request
    def configure_response_headers(response):

        response.headers[
            "X-Content-Type-Options"
        ] = "nosniff"

        response.headers[
            "X-Frame-Options"
        ] = "DENY"

        response.headers[
            "Referrer-Policy"
        ] = "no-referrer"

        response.headers[
            "Content-Security-Policy"
        ] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none';"
        )

        if request.path.startswith("/api/"):

            response.headers[
                "Cache-Control"
            ] = "no-store"

        return response

    # ========================================================
    # Shared template variables
    # ========================================================

    @app.context_processor
    def inject_application_context():

        return {
            "app_name": app.config["APP_NAME"],
            "app_version": app.config["APP_VERSION"],
        }



    # ========================================================
    # Home Page
    # ========================================================

    @app.get("/home")
    @app.get("/")
    def home():

        return render_template(
            "home.html",
            page_title="Home",
            active_page="home",
        )

    # ========================================================
    # Page 1: Navigation Workspace
    # ========================================================

    @app.get("/workspace")
    def workspace():

        return render_template(
            "index.html",
            page_title="Navigation Workspace",
            active_page="workspace",
        )

    # ========================================================
    # Page 2: Scene Builder
    # ========================================================

    @app.get("/scene-builder")
    def scene_builder():

        return render_template(
            "scene_builder.html",
            page_title="Scene Builder",
            active_page="scene_builder",
            max_scene_obstacles=MAX_SCENE_OBSTACLES,
        )
    # ========================================================
    # Page 3: Agent Execution Inspector
    # ========================================================

    @app.get("/execution")
    def execution():

        return render_template(
            "execution.html",
            page_title="Execution Inspector",
            active_page="execution",
        )

    # ========================================================
    # Page 4: Route Analysis
    # ========================================================

    @app.get("/analysis")
    def analysis():

        return render_template(
            "analysis.html",
            page_title="Route Analysis",
            active_page="analysis",
        )


    # ========================================================
    # Page 5: Demo Lab
    # ========================================================

    @app.get("/demo")
    def demo():

        static_directory = Path(
            app.static_folder
        )

        demo_samples = [

            
            # ------------------------------------------------
            # Sample 1: Vertical obstacle bypass
            # ------------------------------------------------

            {
                "title": "Vertical Obstacle Bypass",

                "category": "3D Spatial Navigation",

                "difficulty": "Beginner",

                "description": (
                    "Explore a three-dimensional environment "
                    "containing a low partition between the "
                    "start and goal. Compare navigation "
                    "alternatives within the permitted "
                    "operating altitude."
                ),

                "obstacle_count": 1,

                "outcome": "feasible",

                "expected_status": "Feasible",

                "filename": "demo/scenes/case_a.json",

                "instruction": (
                    "Find three distinct valid routes while "
                    "avoiding the partition. Recommend the "
                    "shortest route while preserving all "
                    "existing navigation constraints."
                ),

                "expected_behavior": (
                    "Inspect the generated route alternatives "
                    "and their altitude profiles. Compare "
                    "vertical and horizontal movement where "
                    "present, and verify compliance with "
                    "the 5 m altitude limit and required "
                    "0.5 m obstacle clearance."
                ),
            },

            # ------------------------------------------------
            # Sample 2: Narrow aisle navigation
            # ------------------------------------------------

            {
                "title": "Narrow Aisle Navigation",

                "category": "Precision Navigation",

                "difficulty": "Intermediate",

                "description": (
                    "Navigate between obstacles through "
                    "a restricted passage while maintaining "
                    "the required obstacle clearance and "
                    "operating altitude."
                ),

                "obstacle_count": 2,

                "outcome": "feasible",

                "expected_status": "Feasible",

                "filename": "demo/scenes/case_b.json",

                "instruction": (
                    "Find three distinct valid routes through "
                    "the available passage and recommend "
                    "the shortest route without reducing "
                    "the required obstacle clearance."
                ),

                "expected_behavior": (
                    "Observe how NAVION navigates restricted "
                    "spaces while maintaining the required "
                    "0.9 m obstacle clearance. Inspect route "
                    "distances, waypoint coordinates and "
                    "compliance with the 4 m altitude limit."
                ),
            },

            # ------------------------------------------------
            # Sample 3: Sealed environment
            # ------------------------------------------------

            {
                "title": "Sealed Environment",

                "category": "Infeasibility Detection",

                "difficulty": "Intermediate",

                "description": (
                    "Evaluate a blocked operating space "
                    "where a separating obstacle prevents "
                    "feasible navigation between the "
                    "start and goal under the active "
                    "constraints."
                ),

                "obstacle_count": 1,

                "outcome": "infeasible",

                "expected_status": "Infeasible",

                "filename": "demo/scenes/case_c.json",

                "instruction": (
                    "Find a feasible route from the start "
                    "to the goal without violating any "
                    "existing navigation constraints. "
                    "Explain the outcome if no route exists."
                ),

                "expected_behavior": (
                    "Inspect the mathematical evidence "
                    "supporting infeasibility. NAVION should "
                    "identify the blocked operating space "
                    "without returning invalid routes or "
                    "silently relaxing constraints."
                ),
            },


            # ------------------------------------------------
            # Sample 4: Staggered warehouse
            # ------------------------------------------------

            {
                "title": "Staggered Warehouse",

                "category": "Realistic Warehouse Navigation",

                "difficulty": "Advanced",

                "description": (
                    "Navigate a warehouse containing ten "
                    "storage racks arranged in staggered "
                    "groups across the operating space."
                ),

                "obstacle_count": 10,

                "outcome": "feasible",

                "expected_status": "Feasible",

                "filename": (
                    "demo/scenes/"
                    "staggered_warehouse_10_racks.json"
                ),

                "instruction": (
                    "Find three distinct valid routes through "
                    "this warehouse while avoiding all ten "
                    "racks. Recommend the shortest route "
                    "while respecting all existing navigation "
                    "constraints."
                ),

                "expected_behavior": (
                    "Compare alternative routes through the "
                    "warehouse and examine their length, "
                    "clearance, altitude, waypoint coordinates "
                    "and recommendation reasoning."
                ),
            },
        ]

        # ----------------------------------------------------
        # Verify sample file availability
        # ----------------------------------------------------

        for sample in demo_samples:

            sample_path = (
                static_directory
                / sample["filename"]
            )

            sample["available"] = sample_path.is_file()

        # ----------------------------------------------------
        # Verify demonstration video availability
        # ----------------------------------------------------

        demo_video_path = (
            static_directory
            / "demo"
            / "navion-demo.mp4"
        )

        demo_video_available = (
            demo_video_path.is_file()
        )

        # ----------------------------------------------------
        # Render Demo Lab
        # ----------------------------------------------------

        return render_template(
            "demo.html",

            page_title="Demo Lab",

            active_page="demo",

            demo_samples=demo_samples,

            demo_video_available=demo_video_available,
        )

    # ========================================================
    # Application-level HTTP error handling
    # ========================================================

    @app.errorhandler(HTTPException)
    def handle_http_error(error):

        if request.path.startswith("/api/"):

            return error_response(
                message=error.description,
                code=f"HTTP_{error.code}",
                status_code=error.code or 500,
            )

        return error

    # ========================================================
    # Unexpected application errors
    # ========================================================

    @app.errorhandler(Exception)
    def handle_unexpected_error(error):

        app.logger.exception(
            "Unexpected application failure."
        )

        if request.path.startswith("/api/"):

            return error_response(
                message=(
                    "An unexpected internal error "
                    "occurred."
                ),
                code="INTERNAL_SERVER_ERROR",
                status_code=500,
            )

        return (
            "An unexpected application error occurred.",
            500,
        )

    return app


# ============================================================
# Default application instance
# ============================================================

app = create_app()


# ============================================================
# Application entry point
# ============================================================

if __name__ == "__main__":

    print("=" * 60)

    print(
        f"{APP_NAME} v{APP_VERSION}"
    )

    print(
        "LLM-Assisted 3D Navigation & "
        "Constraint Planning System"
    )

    print("=" * 60)

    print(
        f"Application URL: "
        f"http://{APP_HOST}:{APP_PORT}"
    )

    print(
        f"API Health: "
        f"http://{APP_HOST}:{APP_PORT}/api/health"
    )

    print("=" * 60)

    app.run(
        host=APP_HOST,
        port=APP_PORT,
        debug=False,
        use_reloader=False,
        threaded=True,
    )