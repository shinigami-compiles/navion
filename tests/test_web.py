"""
Automated web API and integration tests for NavAgent.

All navigation executions use scripted LLM responses.
The existing navigation engine and route validator
remain fully operational during these tests.

No external API calls or credentials are required.
"""

import json
import unittest
from pathlib import Path

from tempfile import TemporaryDirectory
from unittest.mock import patch

from app import create_app

from web.service import NavigationService

from agent.llm_client import (
    StubLLMClient,
    LLMError,
)

from run import (
    main as execute_navigation,
    load_result_validator,
    validate_result,
)


# ============================================================
# Test utilities
# ============================================================

def scripted_client(*calls):
    """Build a deterministic sequence of LLM tool calls."""

    responses = []

    for index, call in enumerate(
        calls,
        start=1,
    ):

        if isinstance(call, Exception):

            responses.append(call)
            continue

        name, arguments = call

        responses.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"test_call_{index}",
                        "type": "function",
                        "function": {
                            "name": name,
                            "arguments": json.dumps(
                                arguments
                            ),
                        },
                    }
                ],
            }
        )

    return StubLLMClient(responses)


# ============================================================
# Web integration test suite
# ============================================================

class TestWeb(unittest.TestCase):

    # ========================================================
    # Test configuration
    # ========================================================

    def setUp(self):

        self.temporary_directory = (
            TemporaryDirectory()
        )

        self.addCleanup(
            self.temporary_directory.cleanup
        )

        self.service = NavigationService(
            storage_root=(
                self.temporary_directory.name
            )
        )

        self.app = create_app(
            config={
                "TESTING": True,
            },
            service=self.service,
        )

        self.client = (
            self.app.test_client()
        )

    # ========================================================
    # Test helpers
    # ========================================================

    def create_session(
        self,
        dataset_id="case_a",
    ):

        response = self.client.post(
            "/api/sessions",
            json={
                "dataset_id": dataset_id,
            },
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        return response.get_json()["data"]

    def execute_offline(
        self,
        session_id,
        request,
        llm_client,
    ):
        """
        Inject a scripted LLM while preserving
        the real navigation execution workflow.
        """

        def offline_execution(
            argv,
            **kwargs,
        ):

            kwargs["llm_client"] = (
                llm_client
            )

            return execute_navigation(
                argv,
                **kwargs,
            )

        with patch(
            "web.service.execute_navigation",
            side_effect=offline_execution,
        ):

            return self.client.post(
                (
                    f"/api/sessions/"
                    f"{session_id}/runs"
                ),
                json={
                    "request": request,
                },
            )

    def assert_valid_result(
        self,
        result,
    ):

        validator = load_result_validator()

        validate_result(
            result,
            validator,
        )

    # ========================================================
    # Test 01: Health endpoint
    # ========================================================

    def test_health_endpoint(self):

        response = self.client.get(
            "/api/health"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        data = response.get_json()

        self.assertTrue(
            data["success"]
        )

        self.assertEqual(
            data["data"]["status"],
            "ok",
        )

        self.assertEqual(
            data["data"]["service"],
            "NavAgent",
        )

    # ========================================================
    # Test 02: Dataset listing
    # ========================================================

    def test_dataset_listing(self):

        response = self.client.get(
            "/api/datasets"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        data = response.get_json()["data"]

        self.assertEqual(
            data["count"],
            3,
        )

        dataset_ids = {
            item["dataset_id"]
            for item in data["datasets"]
        }

        self.assertEqual(
            dataset_ids,
            {
                "case_a",
                "case_b",
                "case_c",
            },
        )

    # ========================================================
    # Test 03: Dataset geometry
    # ========================================================

    def test_dataset_geometry(self):

        response = self.client.get(
            "/api/datasets/case_a"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        scene = (
            response.get_json()["data"]["scene"]
        )

        self.assertEqual(
            scene["id"],
            "A",
        )

        self.assertIn(
            "bounds",
            scene,
        )

        self.assertIn(
            "obstacles",
            scene,
        )

        self.assertEqual(
            len(scene["start"]),
            3,
        )

        self.assertEqual(
            len(scene["goal"]),
            3,
        )

    # ========================================================
    # Test 04: Unknown dataset
    # ========================================================

    def test_unknown_dataset(self):

        response = self.client.get(
            "/api/datasets/unknown"
        )

        self.assertEqual(
            response.status_code,
            404,
        )

        data = response.get_json()

        self.assertFalse(
            data["success"]
        )

        self.assertEqual(
            data["error"]["code"],
            "DATASET_NOT_FOUND",
        )

    # ========================================================
    # Test 05: Custom scene validation
    # ========================================================

    def test_custom_scene_validation(self):

        scene = self.service.get_dataset(
            "case_a"
        )

        scene["id"] = "custom_web_test"

        scene["max_altitude"] = 7.0

        response = self.client.post(
            "/api/scenes/validate",
            json={
                "scene": scene,
            },
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        data = response.get_json()["data"]

        self.assertTrue(
            data["valid"]
        )

        self.assertEqual(
            data["scene"]["id"],
            "custom_web_test",
        )

        self.assertEqual(
            data["scene"]["max_altitude"],
            7.0,
        )

    # ========================================================
    # Test 06: Invalid custom scene
    # ========================================================

    def test_invalid_custom_scene(self):

        scene = self.service.get_dataset(
            "case_a"
        )

        scene["clearance"] = -1.0

        response = self.client.post(
            "/api/scenes/validate",
            json={
                "scene": scene,
            },
        )

        self.assertEqual(
            response.status_code,
            422,
        )

        data = response.get_json()

        self.assertFalse(
            data["success"]
        )

        self.assertEqual(
            data["error"]["code"],
            "INVALID_SCENE",
        )

    # ========================================================
    # Test 07: Session creation and retrieval
    # ========================================================

    def test_session_creation_and_retrieval(self):

        session = self.create_session()

        session_id = session["session_id"]

        self.assertEqual(
            len(session_id),
            32,
        )

        response = self.client.get(
            f"/api/sessions/{session_id}"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        retrieved = response.get_json()["data"]

        self.assertEqual(
            retrieved,
            session,
        )

        self.assertEqual(
            retrieved["scene"]["id"],
            "A",
        )

        self.assertIsNone(
            retrieved["latest_run_id"]
        )


    def test_session_creation_rate_limit(self):

        url = "/api/sessions"

        payload = {
            "dataset_id": "case_a",
        }

        with patch(
            "web.service.time.monotonic",
            return_value=100.0,
        ) as clock:

            invalid = self.client.post(
                url,
                json={},
            )

            self.assertEqual(
                invalid.status_code,
                400,
            )

            self.assertEqual(
                len(self.service.session_creation_times),
                0,
            )

            for _ in range(14):

                response = self.client.post(
                    url,
                    json=payload,
                )

                self.assertEqual(
                    response.status_code,
                    201,
                )

            custom_scene = self.service.get_dataset(
                "case_b"
            )

            response = self.client.post(
                url,
                json={"scene": custom_scene},
            )

            self.assertEqual(
                response.status_code,
                201,
            )

            session_id = response.get_json()[
                "data"
            ]["session_id"]

            limited = self.client.post(
                url,
                json=payload,
            )

            self.assertEqual(
                limited.status_code,
                429,
            )

            self.assertEqual(
                limited.get_json()["error"]["code"],
                "SESSION_CREATION_RATE_LIMIT",
            )

            self.assertEqual(
                limited.headers["Retry-After"],
                "60",
            )

            self.assertEqual(
                len(list(self.service.sessions_dir.iterdir())),
                15,
            )

            retrieved = self.client.get(
                f"/api/sessions/{session_id}"
            )

            self.assertEqual(
                retrieved.status_code,
                200,
            )

            self.assertEqual(
                len(self.service.execution_start_times),
                0,
            )

            clock.return_value = 160.0

            recovered = self.client.post(
                url,
                json=payload,
            )

            self.assertEqual(
                recovered.status_code,
                201,
            )
    

    # ========================================================
    # Test 08: Session isolation
    # ========================================================

    def test_session_isolation(self):

        session_a = self.create_session(
            "case_a"
        )

        session_b = self.create_session(
            "case_b"
        )

        self.assertNotEqual(
            session_a["session_id"],
            session_b["session_id"],
        )

        self.assertEqual(
            session_a["scene"]["id"],
            "A",
        )

        self.assertEqual(
            session_b["scene"]["id"],
            "B",
        )

    # ========================================================
    # Test 09: Custom scene session
    # ========================================================

    def test_custom_scene_session(self):

        scene = self.service.get_dataset(
            "case_a"
        )

        scene["id"] = "custom_session"

        scene["clearance"] = 0.6

        response = self.client.post(
            "/api/sessions",
            json={
                "scene": scene,
            },
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        session = response.get_json()["data"]

        self.assertEqual(
            session["scene"]["id"],
            "custom_session",
        )

        self.assertEqual(
            session["scene"]["clearance"],
            0.6,
        )

        self.assertIsNone(
            session["dataset_id"]
        )

    # ========================================================
    # Test 10: Invalid session identifier
    # ========================================================

    def test_invalid_session_identifier(self):

        response = self.client.get(
            "/api/sessions/invalid-session"
        )

        self.assertEqual(
            response.status_code,
            400,
        )

        self.assertEqual(
            response.get_json()["error"]["code"],
            "INVALID_IDENTIFIER",
        )

    # ========================================================
    # Test 11: Malformed requests
    # ========================================================

    def test_malformed_requests(self):

        with self.subTest("Malformed JSON"):

            response = self.client.post(
                "/api/sessions",
                data="{invalid",
                content_type="application/json",
            )

            self.assertEqual(
                response.status_code,
                400,
            )

        with self.subTest("Unsupported content type"):

            response = self.client.post(
                "/api/sessions",
                data="invalid",
                content_type="text/plain",
            )

            self.assertEqual(
                response.status_code,
                415,
            )

        with self.subTest("Unknown request field"):

            response = self.client.post(
                "/api/sessions",
                json={
                    "unknown_field": True,
                },
            )

            self.assertEqual(
                response.status_code,
                400,
            )

        with self.subTest("Missing scene source"):

            response = self.client.post(
                "/api/sessions",
                json={},
            )

            self.assertEqual(
                response.status_code,
                400,
            )

        with self.subTest("Excessive scene sources"):

            response = self.client.post(
                "/api/sessions",
                json={
                    "dataset_id": "case_a",
                    "scene": self.service.get_dataset(
                        "case_a"
                    ),
                },
            )

            self.assertEqual(
                response.status_code,
                400,
            )


    def test_strict_json_request_protection(self):

        malformed_bodies = [

            # Duplicate top-level key.
            b'{"dataset_id":"case_a","dataset_id":"case_b"}',

            # Duplicate nested key.
            b'{"scene":{"id":"a","id":"b"}}',

            # Non-standard numerical constants.
            b'{"scene":NaN}',
            b'{"scene":Infinity}',
            b'{"scene":-Infinity}',

            # Floating-point overflow.
            b'{"scene":1e999}',

            # Excessive nesting.
            (
                b'{"scene":'
                + b'[' * 20
                + b'0'
                + b']' * 20
                + b'}'
            ),

            # Excessive structure size.
            json.dumps(
                {"scene": [0] * 4096}
            ).encode("utf-8"),

            # Invalid Unicode surrogate.
            b'{"scene":"\\ud800"}',

            # Invalid UTF-8.
            b'{"scene":"\xff"}',
        ]

        for index, body in enumerate(malformed_bodies):

            with self.subTest(case=index):

                response = self.client.post(
                    "/api/sessions",
                    data=body,
                    content_type="application/json",
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

                self.assertEqual(
                    response.get_json()["error"]["code"],
                    "INVALID_JSON",
                )

        self.assertEqual(
            len(self.service.session_creation_times),
            0,
        )

        self.assertEqual(
            len(list(self.service.sessions_dir.iterdir())),
            0,
        )

        # Ordinary valid JSON must remain accepted.
        valid = self.client.post(
            "/api/sessions",
            json={"dataset_id": "case_a"},
        )

        self.assertEqual(
            valid.status_code,
            201,
        )


    # ========================================================
    # Test 12: Application protections
    # ========================================================

    def test_application_protections(self):

        with self.subTest("Cross-origin request"):

            response = self.client.post(
                "/api/sessions",
                json={
                    "dataset_id": "case_a",
                },
                headers={
                    "Origin": "https://example.com",
                },
            )

            self.assertEqual(
                response.status_code,
                403,
            )

        with self.subTest("Untrusted host"):

            response = self.client.get(
                "/api/health",
                headers={
                    "Host": "example.com",
                },
            )

            self.assertEqual(
                response.status_code,
                400,
            )

        with self.subTest("Large request body"):

            response = self.client.post(
                "/api/sessions",
                json={
                    "scene": "x" * 300000,
                },
            )

            self.assertEqual(
                response.status_code,
                413,
            )

        with self.subTest("Response headers"):

            response = self.client.get(
                "/api/health"
            )

            self.assertEqual(
                response.headers[
                    "X-Content-Type-Options"
                ],
                "nosniff",
            )

            self.assertEqual(
                response.headers[
                    "Cache-Control"
                ],
                "no-store",
            )

            self.assertIn(
                "Content-Security-Policy",
                response.headers,
            )

    

    # ========================================================
    # Render deployment compatibility
    # ========================================================

    def test_render_application_protections(self):

        hostname = "navion-test.onrender.com"

        public_origin = f"https://{hostname}"

        internal_url = f"http://{hostname}"

        with patch.dict(
            "os.environ",
            {
                "RENDER": "true",
                "RENDER_EXTERNAL_HOSTNAME": hostname,
            },
        ):

            render_app = create_app(
                config={
                    "TESTING": True,
                },
                service=self.service,
            )

        client = render_app.test_client()

        self.assertEqual(
            render_app.config["TRUSTED_HOSTS"],
            [hostname],
        )

        self.assertEqual(
            render_app.config["PUBLIC_ORIGIN"],
            public_origin,
        )

        # Render health check

        with self.subTest("Trusted Render hostname"):

            response = client.get(
                "/api/health",
                base_url=internal_url,
            )

            self.assertEqual(
                response.status_code,
                200,
            )

        # Valid HTTPS origin through reverse proxy

        with self.subTest("Valid HTTPS origin"):

            response = client.post(
                "/api/sessions",
                base_url=internal_url,
                json={
                    "dataset_id": "case_a",
                },
                headers={
                    "Origin": public_origin,
                },
            )

            self.assertEqual(
                response.status_code,
                201,
            )

        # Reject unrelated origins

        with self.subTest("Cross-origin request"):

            response = client.post(
                "/api/sessions",
                base_url=internal_url,
                json={
                    "dataset_id": "case_a",
                },
                headers={
                    "Origin": "https://example.com",
                },
            )

            self.assertEqual(
                response.status_code,
                403,
            )

        # Existing cross-site protection retained

        with self.subTest("Cross-site request"):

            response = client.post(
                "/api/sessions",
                base_url=internal_url,
                json={
                    "dataset_id": "case_a",
                },
                headers={
                    "Origin": public_origin,
                    "Sec-Fetch-Site": "cross-site",
                },
            )

            self.assertEqual(
                response.status_code,
                403,
            )

        # Untrusted hostname rejection

        with self.subTest("Untrusted hostname"):

            response = client.get(
                "/api/health",
                base_url="http://example.com",
            )

            self.assertEqual(
                response.status_code,
                400,
            )

        # Forwarded hostname must not bypass validation

        with self.subTest("Forged forwarded hostname"):

            response = client.get(
                "/api/health",
                base_url="http://example.com",
                headers={
                    "X-Forwarded-Host": hostname,
                },
            )

            self.assertEqual(
                response.status_code,
                400,
            )

    def test_render_missing_hostname_configuration(self):

        with patch.dict(
            "os.environ",
            {
                "RENDER": "true",
                "RENDER_EXTERNAL_HOSTNAME": "",
            },
        ):

            with self.assertRaisesRegex(
                RuntimeError,
                "Render external hostname",
            ):

                create_app(
                    config={
                        "TESTING": True,
                    },
                    service=self.service,
                )

    
    # ========================================================
    # Test 13: UI route registration
    # ========================================================

    def test_ui_route_registration(self):

        registered_routes = {
            rule.rule
            for rule in self.app.url_map.iter_rules()
        }

        expected_routes = {
            "/",
            "/home",
            "/workspace",
            "/scene-builder",
            "/execution",
            "/analysis",
            "/demo",
        }

        self.assertTrue(
            expected_routes.issubset(
                registered_routes
            )
        )


    # ========================================================
    # Test 13A: UI page rendering
    # ========================================================

    def test_ui_pages_render_correctly(self):

        expected_pages = {

            "/": (
                "home",
                "home-title",
            ),

            "/home": (
                "home",
                "home-title",
            ),

            "/workspace": (
                "workspace",
                "navigation-workspace",
            ),

            "/scene-builder": (
                "scene_builder",
                "scene-builder",
            ),

            "/execution": (
                "execution",
                "execution-inspector",
            ),

            "/analysis": (
                "analysis",
                "route-analysis",
            ),

        }

        for path, page_information in expected_pages.items():

            with self.subTest(path=path):

                active_page, page_identifier = (
                    page_information
                )

                response = self.client.get(path)

                self.assertEqual(
                    response.status_code,
                    200,
                )

                self.assertIn(
                    "text/html",
                    response.content_type,
                )

                html = response.get_data(
                    as_text=True
                )

                # Verify that the page itself has the
                # correct active-page configuration.

                self.assertRegex(
                    html,
                    (
                        r'<body\b[^>]*'
                        rf'\bdata-page="{active_page}"'
                    ),
                )

                # Verify that the expected page-specific
                # content was rendered.

                self.assertIn(
                    f'id="{page_identifier}"',
                    html,
                )

                # Verify common application components.

                self.assertIn(
                    'id="main-content"',
                    html,
                )

                self.assertIn(
                    'id="api-status"',
                    html,
                )

                # The old sidebar must not be rendered.

                self.assertNotIn(
                    'id="app-sidebar"',
                    html,
                )


    # ========================================================
    # Test 13B: Rotary navigation integration
    # ========================================================

    def test_rotary_navigation_integration(self):

        expected_pages = {

            "/": "home",

            "/home": "home",

            "/workspace": "workspace",

            "/scene-builder": "scene_builder",

            "/execution": "execution",

            "/analysis": "analysis",

        }

        navigation_options = {

            "home": "/",

            "scene_builder": "/scene-builder",

            "workspace": "/workspace",

            "analysis": "/analysis",

            "execution": "/execution",

        }

        required_elements = (

            "rotary-navigation",

            "rotary-fallback",

            "rotary-wheel",

            "rotary-wheel-svg",

            "rotary-track",

            "rotary-segments",

            "rotary-indicators",

            "rotary-prev",

            "rotary-next",

            "rotary-selection",

        )

        for path, active_page in expected_pages.items():

            with self.subTest(path=path):

                response = self.client.get(path)

                self.assertEqual(
                    response.status_code,
                    200,
                )

                html = response.get_data(
                    as_text=True
                )

                # Verify required rotary navigation
                # elements on every page.

                for element_id in required_elements:

                    self.assertIn(
                        f'id="{element_id}"',
                        html,
                    )

                # Verify all five navigation links.

                for page, href in navigation_options.items():

                    self.assertRegex(
                        html,
                        (
                            r'<a\b[^>]*'
                            rf'\bhref="{href}"'
                            r'[^>]*'
                            rf'\bdata-page="{page}"'
                        ),
                    )

                # Verify that the current page is
                # marked as active in the navigation.

                self.assertRegex(
                    html,
                    (
                        r'<a\b[^>]*'
                        rf'\bdata-page="{active_page}"'
                        r'[^>]*'
                        r'\baria-current="page"'
                    ),
                )

                # Verify the shared rotary assets
                # are referenced by the template.

                self.assertIn(
                    "/static/css/rotary.css",
                    html,
                )

                self.assertIn(
                    "/static/js/rotary_nav.js",
                    html,
                )

                # The Home page must include its
                # dedicated stylesheet.

                if active_page == "home":

                    self.assertIn(
                        "/static/css/home.css",
                        html,
                    )


    # ========================================================
    # Test 13C: Redesigned frontend static assets
    # ========================================================

    def test_frontend_static_assets(self):

        expected_assets = (

            "/static/css/style.css",

            "/static/css/components.css",

            "/static/css/workspace.css",

            "/static/css/rotary.css",

            "/static/css/home.css",

            "/static/js/api.js",

            "/static/js/main.js",

            "/static/js/rotary_nav.js",

            "/static/js/visualizer.js",

            "/static/js/workspace.js",

            "/static/js/scene_builder.js",

            "/static/js/analysis.js",

        )

        for asset_path in expected_assets:

            with self.subTest(asset=asset_path):

                response = self.client.get(
                    asset_path
                )

                try:

                    self.assertEqual(
                        response.status_code,
                        200,
                    )

                    self.assertGreater(
                        len(response.get_data()),
                        0,
                    )

                finally:

                    response.close()


    # ========================================================
    # Test 14: Invalid navigation instructions
    # ========================================================

    def test_invalid_navigation_instructions(self):

        session = self.create_session()

        session_id = session["session_id"]

        url = (
            f"/api/sessions/{session_id}/runs"
        )

        invalid_requests = [
            "",
            "   ",
            123,
            "x" * 2001,
        ]

        for instruction in invalid_requests:

            with self.subTest(
                instruction_type=type(
                    instruction
                ).__name__,
                length=(
                    len(instruction)
                    if isinstance(instruction, str)
                    else None
                ),
            ):

                response = self.client.post(
                    url,
                    json={
                        "request": instruction,
                    },
                )

                self.assertEqual(
                    response.status_code,
                    400,
                )

    # ========================================================
    # Test 15: Concurrent execution protection
    # ========================================================

    def test_concurrent_execution_protection(self):

        session = self.create_session()

        session_id = session["session_id"]

        self.service.execution_lock.acquire()

        try:

            response = self.client.post(
                f"/api/sessions/{session_id}/runs",
                json={
                    "request": "Find three routes.",
                },
            )

            self.assertEqual(
                response.status_code,
                409,
            )

            self.assertEqual(
                response.get_json()["error"]["code"],
                "AGENT_BUSY",
            )

        finally:

            self.service.execution_lock.release()


    def test_execution_rate_limit(self):

        first = self.create_session()["session_id"]
        second = self.create_session()["session_id"]

        first_url = f"/api/sessions/{first}/runs"
        second_url = f"/api/sessions/{second}/runs"

        payload = {"request": "Find valid routes."}

        with (
            patch(
                "web.service.time.monotonic",
                return_value=100.0,
            ) as clock,

            patch.object(
                self.service,
                "_execute_request",
                return_value={"mock_execution": True},
            ) as execute_mock,
        ):

            invalid = self.client.post(
                first_url,
                json={"request": ""},
            )

            self.assertEqual(invalid.status_code, 400)

            self.service.execution_lock.acquire()

            try:

                busy = self.client.post(
                    first_url,
                    json=payload,
                )

                self.assertEqual(busy.status_code, 409)

            finally:

                self.service.execution_lock.release()

            for _ in range(5):

                response = self.client.post(
                    first_url,
                    json=payload,
                )

                self.assertEqual(response.status_code, 201)

            limited = self.client.post(
                second_url,
                json=payload,
            )

            self.assertEqual(limited.status_code, 429)

            self.assertEqual(
                limited.get_json()["error"]["code"],
                "EXECUTION_RATE_LIMIT",
            )

            self.assertEqual(
                limited.headers["Retry-After"],
                "60",
            )

            self.assertEqual(
                execute_mock.call_count,
                5,
            )

            clock.return_value = 160.0

            recovered = self.client.post(
                second_url,
                json=payload,
            )

            self.assertEqual(recovered.status_code, 201)

            self.assertEqual(
                execute_mock.call_count,
                6,
            )
    

    # ========================================================
    # Test 16: Complete agent execution
    # ========================================================

    def test_complete_agent_execution(self):

        session = self.create_session(
            "case_a"
        )

        session_id = session["session_id"]

        llm = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        response = self.execute_offline(
            session_id,
            "Find three routes and recommend the shortest.",
            llm,
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        execution = response.get_json()["data"]

        result = execution["result"]

        self.assert_valid_result(result)

        self.assertEqual(
            result["status"],
            "ok",
        )

        self.assertEqual(
            len(result["routes"]),
            3,
        )

        self.assertIsNotNone(
            result["recommended_route_id"]
        )

        self.assertTrue(
            execution["scene_matches_result"]
        )

        self.assertEqual(
            execution["scene"]["id"],
            "A",
        )

        self.assertGreater(
            execution["event_count"],
            0,
        )

        event_names = {
            event["event"]
            for event in execution["events"]
        }

        self.assertIn(
            "llm_call",
            event_names,
        )

        self.assertIn(
            "tool_call",
            event_names,
        )

        self.assertIn(
            "validation",
            event_names,
        )

        run_id = execution["run_id"]

        retrieval = self.client.get(
            (
                f"/api/sessions/{session_id}"
                f"/runs/{run_id}"
            )
        )

        self.assertEqual(
            retrieval.status_code,
            200,
        )

        self.assertEqual(
            retrieval.get_json()["data"],
            execution,
        )

        persisted_session = (
            self.service.get_session(
                session_id
            )
        )

        self.assertEqual(
            persisted_session["latest_run_id"],
            run_id,
        )

        self.assertEqual(
            len(persisted_session["history"]),
            1,
        )

    # ========================================================
    # Test 17: Multi-turn navigation and snapshots
    # ========================================================

    def test_multi_turn_navigation(self):

        session = self.create_session(
            "case_a"
        )

        session_id = session["session_id"]

        first_llm = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        first_response = self.execute_offline(
            session_id,
            "Find three routes.",
            first_llm,
        )

        self.assertEqual(
            first_response.status_code,
            201,
        )

        first_run = (
            first_response.get_json()["data"]
        )

        self.assertEqual(
            first_run["result"]["status"],
            "ok",
        )

        second_llm = scripted_client(
            (
                "update_constraints",
                {
                    "updates": {
                        "obstacle_case": "B",
                        "max_altitude": 4.0,
                    },
                },
            ),
            (
                "generate_routes",
                {"strategy": "shortest"},
            ),
            (
                "rank_routes",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        second_response = self.execute_offline(
            session_id,
            "Use case B obstacles and limit altitude to 4 m.",
            second_llm,
        )

        self.assertEqual(
            second_response.status_code,
            201,
        )

        second_run = (
            second_response.get_json()["data"]
        )

        result = second_run["result"]

        self.assert_valid_result(result)

        self.assertEqual(
            result["status"],
            "ok",
        )

        self.assertEqual(
            second_run["scene"]["id"],
            "B",
        )

        self.assertEqual(
            second_run["scene"]["max_altitude"],
            4.0,
        )

        self.assertEqual(
            second_run["scene"]["clearance"],
            first_run["scene"]["clearance"],
        )

        self.assertEqual(
            second_run["scene"]["max_distance"],
            first_run["scene"]["max_distance"],
        )

        self.assertNotEqual(
            first_run["run_id"],
            second_run["run_id"],
        )

        old_run = self.service.get_run(
            session_id,
            first_run["run_id"],
        )

        self.assertEqual(
            old_run["scene"]["id"],
            "A",
        )

        self.assertEqual(
            old_run,
            first_run,
        )

        persisted_session = (
            self.service.get_session(
                session_id
            )
        )

        self.assertEqual(
            len(persisted_session["history"]),
            2,
        )

        self.assertEqual(
            persisted_session["latest_run_id"],
            second_run["run_id"],
        )

    # ========================================================
    # Test 18: Proven infeasibility
    # ========================================================

    def test_infeasible_environment(self):

        session = self.create_session(
            "case_c"
        )

        llm = scripted_client(
            (
                "update_constraints",
                {"updates": {}},
            ),
            (
                "check_infeasibility",
                {},
            ),
            (
                "finalize_result",
                {},
            ),
        )

        response = self.execute_offline(
            session["session_id"],
            "Find three valid routes.",
            llm,
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        execution = response.get_json()["data"]

        result = execution["result"]

        self.assert_valid_result(result)

        self.assertEqual(
            result["status"],
            "infeasible",
        )

        self.assertEqual(
            result["routes"],
            [],
        )

        self.assertIsNone(
            result["recommended_route_id"]
        )

        self.assertEqual(
            result["shortfall"]["kind"],
            "proven",
        )

        self.assertEqual(
            result["shortfall"]["code"],
            "WALL_SEPARATES_START_GOAL",
        )

    # ========================================================
    # Test 19: Agent failure and session preservation
    # ========================================================

    def test_llm_failure_preserves_session(self):

        session = self.create_session(
            "case_a"
        )

        session_id = session["session_id"]

        llm = scripted_client(
            (
                "update_constraints",
                {
                    "updates": {
                        "max_altitude": 4.0,
                    },
                },
            ),
            LLMError(
                "Simulated provider failure."
            ),
        )

        response = self.execute_offline(
            session_id,
            "Reduce maximum altitude to 4 meters.",
            llm,
        )

        self.assertEqual(
            response.status_code,
            201,
        )

        execution = response.get_json()["data"]

        result = execution["result"]

        self.assert_valid_result(result)

        self.assertEqual(
            result["status"],
            "error",
        )

        self.assertEqual(
            result["error"]["code"],
            "LLM_FAILURE",
        )

        self.assertFalse(
            execution["scene_matches_result"]
        )

        persisted_session = (
            self.service.get_session(
                session_id
            )
        )

        self.assertEqual(
            persisted_session["scene"],
            session["scene"],
        )

        self.assertEqual(
            persisted_session["history"],
            session["history"],
        )

        self.assertFalse(
            self.service.execution_lock.locked()
        )



    
    # ========================================================
    # Test 19: Demo Lab page rendering
    # ========================================================

    def test_demo_lab_page_rendering(self):

        response = self.client.get(
            "/demo"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        html = response.get_data(
            as_text=True
        )

        expected_content = [
            "Demo Lab",
            "Experience NAVION",
            "NAVION in Action",
            "How to Use NAVION",
            "Test NAVION Yourself",
            "What to Evaluate",
            "Vertical Obstacle Bypass",
            "Narrow Aisle Navigation",
            "Sealed Environment",
            "Staggered Warehouse",
        ]

        for content in expected_content:

            with self.subTest(content=content):

                self.assertIn(
                    content,
                    html,
                )

        self.assertIn(
            'id="demo-lab"',
            html,
        )

        self.assertIn(
            'data-page="demo"',
            html,
        )

        self.assertIn(
            "/static/css/demo.css",
            html,
        )

        self.assertIn(
            "/static/js/demo.js",
            html,
        )


    # ========================================================
    # Test 20: Home and navigation integration
    # ========================================================

    def test_demo_navigation_integration(self):

        response = self.client.get(
            "/"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        html = response.get_data(
            as_text=True
        )

        self.assertIn(
            "Explore Demo Lab",
            html,
        )

        self.assertIn(
            'href="/demo"',
            html,
        )

        self.assertIn(
            'href="/workspace"',
            html,
        )


        demo_response = self.client.get(
            "/demo"
        )

        self.assertEqual(
            demo_response.status_code,
            200,
        )

        demo_html = demo_response.get_data(
            as_text=True
        )

        self.assertIn(
            'data-active-page="demo"',
            demo_html,
        )

        for route in (
            "/scene-builder",
            "/workspace",
            "/analysis",
            "/execution",
        ):

            with self.subTest(route=route):

                self.assertIn(
                    f'href="{route}"',
                    demo_html,
                )


    # ========================================================
    # Test 21: Sample environment downloads
    # ========================================================

    def test_demo_sample_downloads(self):

        samples = {
            "case_a.json": 1,
            "case_b.json": 2,
            "case_c.json": 1,
            "staggered_warehouse_10_racks.json": 10,
        }

        required_fields = {
            "id",
            "bounds",
            "start",
            "goal",
            "obstacles",
            "max_altitude",
            "max_distance",
            "clearance",
            "preference",
        }

        demo_response = self.client.get(
            "/demo"
        )

        demo_html = demo_response.get_data(
            as_text=True
        )

        for filename, obstacle_count in samples.items():

            with self.subTest(filename=filename):

                url = (
                    "/static/demo/scenes/"
                    + filename
                )

                self.assertIn(
                    url,
                    demo_html,
                )

                response = self.client.get(
                    url
                )

                self.assertEqual(
                    response.status_code,
                    200,
                )

                scene = json.loads(
                    response.get_data(
                        as_text=True
                    )
                )

                self.assertTrue(
                    required_fields.issubset(
                        scene.keys()
                    )
                )

                self.assertEqual(
                    len(scene["obstacles"]),
                    obstacle_count,
                )


    # ========================================================
    # Test 22: Missing demo asset handling
    # ========================================================

    def test_demo_missing_asset_handling(self):

        original_static_folder = (
            self.app.static_folder
        )

        self.addCleanup(
            setattr,
            self.app,
            "static_folder",
            original_static_folder,
        )

        # Use isolated temporary storage without
        # modifying the real application assets.

        empty_static_folder = (
            Path(self.temporary_directory.name)
            / "empty_static"
        )

        empty_static_folder.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.app.static_folder = str(
            empty_static_folder
        )

        response = self.client.get(
            "/demo"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        html = response.get_data(
            as_text=True
        )

        self.assertIn(
            "Sample file unavailable",
            html,
        )

        self.assertIn(
            "demo-video-placeholder",
            html,
        )

        self.assertNotIn(
            'class="demo-video-player"',
            html,
        )

        self.assertNotIn(
            "/static/demo/scenes/case_a.json",
            html,
        )

        self.assertNotIn(
            "/static/demo/navion-demo.mp4",
            html,
        )


    # ========================================================
    # Test 23: Video availability handling
    # ========================================================

    def test_demo_video_availability(self):

        original_static_folder = (
            self.app.static_folder
        )

        self.addCleanup(
            setattr,
            self.app,
            "static_folder",
            original_static_folder,
        )

        temporary_static_folder = (
            Path(self.temporary_directory.name)
            / "video_static"
        )

        demo_directory = (
            temporary_static_folder / "demo"
        )

        demo_directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        # This temporary fixture verifies presence-based
        # rendering only. It is not a playable video.

        video_path = (
            demo_directory / "navion-demo.mp4"
        )

        video_path.write_bytes(
            b"temporary-test-fixture"
        )

        self.app.static_folder = str(
            temporary_static_folder
        )

        response = self.client.get(
            "/demo"
        )

        self.assertEqual(
            response.status_code,
            200,
        )

        html = response.get_data(
            as_text=True
        )

        self.assertIn(
            'class="demo-video-player"',
            html,
        )

        self.assertIn(
            "/static/demo/navion-demo.mp4",
            html,
        )

        self.assertIn(
            'type="video/mp4"',
            html,
        )

        self.assertNotIn(
            'class="demo-video-placeholder"',
            html,
        )


# ============================================================
# Standalone test runner
# ============================================================

if __name__ == "__main__":

    unittest.main(
        verbosity=2
    )