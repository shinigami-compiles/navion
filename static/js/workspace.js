/* ==========================================================
   NavAgent - Navigation Workspace controller
   ========================================================== */

(function () {

    "use strict";


    const App = window.NavApp;

    const API = window.NavAPI;


    const root = App.byId(

        "navigation-workspace"

    );


    if (!root) {

        return;

    }


    /* ======================================================
       01. Workspace state
       ====================================================== */

    const state = {

        datasets: [],

        session: null,

        execution: null,

        selectedRouteId: null,

        busy: null

    };


    const visualizer = new NavVisualizer(

        "navigation-canvas"

    );


    /* ======================================================
       02. Utility functions
       ====================================================== */

    function createElement(
        tag,
        className = "",
        text = null
    ) {

        const element = document.createElement(tag);


        if (className) {

            element.className = className;

        }


        if (text !== null) {

            element.textContent = String(text);

        }


        return element;

    }


    function showError(message) {

        App.setText(

            "workspace-error",

            message

        );


        App.setHidden(

            "workspace-error",

            false

        );

    }


    function clearError() {

        App.setHidden(

            "workspace-error",

            true

        );


        App.setText(

            "workspace-error",

            ""

        );

    }


    /* ======================================================
       03. Busy state and control management
       ====================================================== */

    function updateControls() {

        const busy = state.busy !== null;

        const hasSession = state.session !== null;


        const datasetSelect = App.byId(

            "dataset-select"

        );


        const hasSelection = Boolean(

            datasetSelect && datasetSelect.value

        );


        App.setDisabled(

            "dataset-select",

            busy || datasetSelect.options.length === 0

        );


        App.setDisabled(

            "load-scene-button",

            busy || !hasSelection

        );


        App.setDisabled(

            "new-session-button",

            busy || !hasSelection

        );


        App.setDisabled(

            "navigation-request",

            busy || !hasSession

        );


        App.setDisabled(

            "run-agent-button",

            busy || !hasSession

        );


        App.setDisabled(

            "export-result-button",

            busy || state.execution === null

        );


        document.querySelectorAll(

            ".example-chip"

        ).forEach(function (button) {

            button.disabled = busy || !hasSession;

        });

    }


    function setBusy(mode) {

        state.busy = mode;


        const running = mode === "run";


        App.setHidden(

            "viewport-processing",

            !running

        );


        App.setHidden(

            "run-button-spinner",

            !running

        );


        App.setText(

            "run-button-label",

            running

                ? "Agent Running..."

                : "Run Agent"

        );


        if (running) {

            App.setText(

                "result-status",

                "Running"

            );

        }


        updateControls();

    }


    /* ======================================================
       04. Dataset selection
       ====================================================== */

    function populateDatasetSelector() {

        const select = App.byId(

            "dataset-select"

        );


        select.replaceChildren();


        state.datasets.forEach(function (dataset) {

            const option = createElement(

                "option"

            );


            option.value = dataset.dataset_id;


            option.textContent =

                `Case ${dataset.scene_id} ` +

                `(${dataset.obstacle_count} obstacles)`;


            select.appendChild(option);

        });


        if (

            state.session &&

            !state.session.dataset_id

        ) {

            const option = createElement(

                "option"

            );


            option.value = "__custom__";


            option.textContent =

                `Custom: ${state.session.scene.id}`;


            select.appendChild(option);

            select.value = "__custom__";


        } else if (

            state.session &&

            state.session.dataset_id

        ) {

            const exists = state.datasets.some(

                dataset =>

                    dataset.dataset_id ===

                    state.session.dataset_id

            );


            if (exists) {

                select.value =

                    state.session.dataset_id;

            }

        }


        if (select.options.length === 0) {

            const option = createElement(

                "option",

                "",

                "No environments available"

            );


            option.value = "";

            select.appendChild(option);

        }


        updateControls();

    }


    async function loadDatasets() {

        const response = await API.listDatasets();


        state.datasets =

            Array.isArray(response.datasets)

                ? response.datasets

                : [];


        populateDatasetSelector();

    }


    /* ======================================================
       05. Scene and constraint display
       ====================================================== */

    function renderScene(
        scene,
        routes = [],
        recommendedRouteId = null
    ) {

        if (!scene) {

            visualizer.setScene(null);


            App.setHidden(

                "viewport-empty",

                false

            );


            App.setHidden(

                "scene-summary",

                true

            );


            App.setBadge(

                "scene-status",

                "neutral",

                "Not loaded"

            );


            return;

        }


        App.setHidden(

            "viewport-empty",

            true

        );


        App.setHidden(

            "scene-summary",

            false

        );


        App.setBadge(

            "scene-status",

            "success",

            "Loaded"

        );


        App.setText(

            "scene-id",

            scene.id

        );


        App.setText(

            "scene-obstacle-count",

            scene.obstacles.length

        );


        App.setText(

            "scene-bounds",

            App.formatCoordinates(scene.bounds.min) +

            " → " +

            App.formatCoordinates(scene.bounds.max)

        );


        App.setText(

            "scene-start",

            App.formatCoordinates(scene.start)

        );


        App.setText(

            "scene-goal",

            App.formatCoordinates(scene.goal)

        );


        App.setText(

            "constraint-altitude",

            App.formatNumber(scene.max_altitude)

        );


        App.setText(

            "constraint-distance",

            App.formatNumber(scene.max_distance)

        );


        App.setText(

            "constraint-clearance",

            App.formatNumber(scene.clearance)

        );


        App.setText(

            "constraint-preference",

            scene.preference === "clearance"

                ? "Maximum clearance"

                : "Shortest"

        );


        App.setText(

            "viewport-scene-label",

            `Scene ${scene.id} · ` +

            `${scene.obstacles.length} obstacles`

        );


        visualizer.setScene(

            scene,

            routes,

            recommendedRouteId

        );

    }


    /* ======================================================
       06. Session history
       ====================================================== */

    function renderHistory(history = []) {

        const container = App.byId(

            "session-history-list"

        );


        container.replaceChildren();


        const entries = Array.isArray(history)

            ? history

            : [];


        App.setText(

            "history-count",

            entries.length

        );


        if (entries.length === 0) {

            container.appendChild(

                createElement(

                    "p",

                    "empty-text",

                    "No completed session requests yet."

                )

            );


            return;

        }


        entries.slice().reverse().forEach(

            function (entry) {

                const item = createElement(

                    "article",

                    "history-entry"

                );


                const request = createElement(

                    "p",

                    "history-entry-request",

                    entry.request || "Navigation request"

                );


                const footer = createElement(

                    "div",

                    "history-entry-footer"

                );


                const status = createElement(

                    "span",

                    "status-badge"

                );


                App.setBadge(

                    status,

                    entry.status

                );


                const attempts = createElement(

                    "span",

                    "",

                    Number.isInteger(entry.attempts)

                        ? `${entry.attempts} attempts`

                        : "—"

                );


                footer.append(

                    status,

                    attempts

                );


                item.append(

                    request,

                    footer

                );


                container.appendChild(item);

            }

        );

    }


    /* ======================================================
       07. Session state application
       ====================================================== */

    function applySession(session) {

        state.session = session;


        App.setActiveSession(session);


        renderScene(session.scene);

        renderHistory(session.history);


        updateControls();

    }


    /* ======================================================
       08. Result state reset
       ====================================================== */

    function clearResult() {

        state.execution = null;

        state.selectedRouteId = null;


        App.setText(

            "result-status",

            "Ready"

        );


        const status = App.byId(

            "result-status"

        );


        status.className = "metric-value";


        App.setText(

            "result-route-count",

            "—"

        );


        App.setText(

            "result-attempts",

            "—"

        );


        App.setText(

            "result-duration",

            "—"

        );


        App.setHidden(

            "result-explanation",

            true

        );


        App.setHidden(

            "scene-mismatch-warning",

            true

        );


        const cards = App.byId(

            "workspace-route-cards"

        );


        const empty = createElement(

            "div",

            "empty-state compact-empty"

        );


        empty.append(

            createElement(

                "h3",

                "",

                "No generated routes"

            ),

            createElement(

                "p",

                "",

                "Run the navigation agent to compare feasible routes."

            )

        );


        cards.replaceChildren(empty);


        visualizer.setRoutes([]);


        updateResultLinks(null);

        updateControls();

    }


    /* ======================================================
       09. New navigation session
       ====================================================== */

    async function loadSelectedEnvironment() {

        if (state.busy) {

            return;

        }


        const selected = App.byId(

            "dataset-select"

        ).value;


        if (!selected) {

            showError(

                "Select an environment first."

            );


            return;

        }


        let payload;


        if (selected === "__custom__") {

            if (!state.session) {

                showError(

                    "No custom environment is available."

                );


                return;

            }


            payload = {

                scene: state.session.scene

            };


        } else {

            payload = {

                dataset_id: selected

            };

        }


        clearError();

        setBusy("load");


        try {

            const session = await API.createSession(

                payload

            );


            clearResult();

            applySession(session);

            populateDatasetSelector();


            visualizer.resetView();


            App.notify(

                "success",

                "Environment loaded",

                `Navigation session created for scene ${session.scene.id}.`

            );


        } catch (error) {

            showError(error.message);


            App.notify(

                "error",

                "Environment loading failed",

                error.message

            );


        } finally {

            setBusy(null);

        }

    }


    /* ======================================================
       10. Route card generation
       ====================================================== */

    function createRouteMetric(
        label,
        value
    ) {

        const metric = createElement(

            "div",

            "route-card-metric"

        );


        metric.append(

            createElement(

                "span",

                "metric-label",

                label

            ),

            createElement(

                "strong",

                "metric-value",

                value

            )

        );


        return metric;

    }


    function selectRoute(routeId) {

        state.selectedRouteId =

            state.selectedRouteId === routeId

                ? null

                : routeId;


        visualizer.setSelectedRoute(

            state.selectedRouteId

        );


        document.querySelectorAll(

            ".route-card"

        ).forEach(function (card) {

            const selected =

                card.dataset.routeId ===

                state.selectedRouteId;


            card.classList.toggle(

                "is-selected",

                selected

            );


            card.setAttribute(

                "aria-pressed",

                String(selected)

            );

        });

    }


    function renderRouteCards(
        routes,
        recommendedRouteId
    ) {

        const container = App.byId(

            "workspace-route-cards"

        );


        container.replaceChildren();


        if (routes.length === 0) {

            const empty = createElement(

                "div",

                "empty-state compact-empty"

            );


            empty.append(

                createElement(

                    "h3",

                    "",

                    "No valid routes returned"

                ),

                createElement(

                    "p",

                    "",

                    "Review the result explanation for the recorded outcome."

                )

            );


            container.appendChild(empty);


            return;

        }


        routes.forEach(function (route) {

            const recommended =

                route.id === recommendedRouteId;


            const card = createElement(

                "button",

                "route-card"

            );


            card.type = "button";

            card.dataset.routeId = route.id;


            card.setAttribute(

                "aria-pressed",

                "false"

            );


            if (recommended) {

                card.classList.add(

                    "is-recommended"

                );

            }


            const header = createElement(

                "div",

                "route-card-header"

            );


            const title = createElement(

                "strong",

                "route-card-title"

            );


            const marker = createElement(

                "span",

                "route-card-color"

            );


            marker.style.backgroundColor =

                NavVisualizer.routeColor(

                    route,

                    recommendedRouteId

                );


            title.append(

                marker,

                document.createTextNode(route.id)

            );


            const badge = createElement(

                "span",

                "status-badge"

            );


            App.setBadge(

                badge,

                "success",

                recommended

                    ? "Recommended"

                    : "Valid"

            );


            header.append(

                title,

                badge

            );


            const metrics = createElement(

                "div",

                "route-card-metrics"

            );


            metrics.append(

                createRouteMetric(

                    "Length",

                    App.formatMeters(route.length_m)

                ),

                createRouteMetric(

                    "Minimum clearance",

                    App.formatMeters(route.min_clearance_m)

                ),

                createRouteMetric(

                    "Waypoints",

                    route.waypoints.length

                )

            );


            card.append(

                header,

                metrics

            );


            card.addEventListener(

                "click",

                function () {

                    selectRoute(route.id);

                }

            );


            container.appendChild(card);

        });

    }


    /* ======================================================
       11. Execution-related navigation links
       ====================================================== */

    function updateResultLinks(runId) {

        const analysisLink =

            document.querySelector(

                ".results-footer .text-link"

            );


        const executionLink =

            document.querySelector(

                ".results-panel .panel-actions a"

            );


        if (analysisLink) {

            analysisLink.href = App.buildRunUrl(

                "/analysis",

                runId

            );

        }


        if (executionLink) {

            executionLink.href = App.buildRunUrl(

                "/execution",

                runId

            );

        }

    }


    /* ======================================================
       12. Actual execution result display
       ====================================================== */

    function renderExecution(execution) {

        state.execution = execution;

        state.selectedRouteId = null;


        const result = execution.result;


        const routes = Array.isArray(result.routes)

            ? result.routes

            : [];


        const statusMetadata = App.getStatusMeta(

            result.status

        );


        const statusElement = App.byId(

            "result-status"

        );


        statusElement.textContent =

            statusMetadata.label;


        statusElement.className =

            "metric-value";


        if (result.status === "ok") {

            statusElement.classList.add(

                "metric-success"

            );

        } else if (

            result.status === "partial" ||

            result.status === "not_found"

        ) {

            statusElement.classList.add(

                "metric-warning"

            );

        } else if (

            result.status === "infeasible" ||

            result.status === "error"

        ) {

            statusElement.classList.add(

                "metric-danger"

            );

        }


        App.setText(

            "result-route-count",

            routes.length

        );


        App.setText(

            "result-attempts",

            `${result.attempts} / ${result.max_attempts}`

        );


        App.setText(

            "result-duration",

            App.formatDuration(

                execution.duration_seconds

            )

        );


        
        App.renderStructuredExplanation(

            "result-explanation-text",

            result.explanation

        );


        App.setHidden(

            "result-explanation",

            false

        );


        App.setHidden(

            "scene-mismatch-warning",

            execution.scene_matches_result !== false

        );


        /* Never plot routes against a scene that
           does not represent their execution state. */

        const visualRoutes =

            execution.scene_matches_result === false

                ? []

                : routes;


        renderScene(

            execution.scene,

            visualRoutes,

            result.recommended_route_id

        );


        renderRouteCards(

            routes,

            result.recommended_route_id

        );


        updateResultLinks(

            execution.run_id

        );


        updateControls();

    }


    /* ======================================================
       13. Navigation execution
       ====================================================== */

    async function runNavigation(event) {

        event.preventDefault();


        if (

            state.busy ||

            !state.session

        ) {

            return;

        }


        const input = App.byId(

            "navigation-request"

        );


        const instruction = input.value;


        if (!instruction.trim()) {

            showError(

                "Enter a navigation instruction."

            );


            return;

        }


        const sessionId =

            state.session.session_id;


        clearError();

        clearResult();

        setBusy("run");


        try {

            const execution = await API.execute(

                sessionId,

                instruction

            );


            /* Refresh the authoritative session
               after the backend finishes. */

            try {

                const updatedSession =

                    await API.getSession(sessionId);


                applySession(updatedSession);


            } catch (sessionError) {

                App.notify(

                    "warning",

                    "Session refresh unavailable",

                    "The result was recorded, but session history could not be refreshed."

                );

            }


            renderExecution(execution);


            const status =

                execution.result.status;


            
            /* ==================================================
               Navigation result notifications
               ================================================== */

            if (status === "ok") {

                App.notify(

                    "success",

                    "Navigation completed",

                    `${execution.result.routes.length} valid routes found.`

                );


            } else if (status === "error") {

                const error =

                    execution.result.error;


                App.notify(

                    "error",

                    "Navigation execution failed",

                    error && error.message

                        ? error.message

                        : "Review the recorded error in Navigation Results."

                );


            } else if (status === "partial") {

                App.notify(

                    "warning",

                    App.getStatusMeta(status).label,

                    `${execution.result.routes.length} valid route(s) found. The three-route target was not reached.`

                );


            } else if (status === "infeasible") {

                App.notify(

                    "warning",

                    App.getStatusMeta(status).label,

                    "No feasible route exists under the applied constraints. Review the mathematical proof in Navigation Results."

                );


            } else if (status === "not_found") {

                App.notify(

                    "warning",

                    App.getStatusMeta(status).label,

                    "No valid route was found within the search budget. Review Navigation Results."

                );


            } else {

                App.notify(

                    "info",

                    App.getStatusMeta(status).label,

                    "Review Navigation Results for execution details."

                );

            }



        } catch (error) {

            App.setText(

                "result-status",

                "Request failed"

            );


            App.byId(

                "result-status"

            ).className =

                "metric-value metric-danger";


            showError(error.message);


            App.notify(

                "error",

                "Navigation request failed",

                error.message

            );


        } finally {

            setBusy(null);

        }

    }


    /* ======================================================
       14. Natural-language input controls
       ====================================================== */

    function updateCharacterCount() {

        const input = App.byId(

            "navigation-request"

        );


        App.setText(

            "request-character-count",

            `${input.value.length} / 2000`

        );

    }


    function initializeInstructionControls() {

        const input = App.byId(

            "navigation-request"

        );


        input.addEventListener(

            "input",

            updateCharacterCount

        );


        document.querySelectorAll(

            ".example-chip"

        ).forEach(function (button) {

            button.addEventListener(

                "click",

                function () {

                    if (state.busy || !state.session) {

                        return;

                    }


                    input.value =

                        button.dataset.request || "";


                    updateCharacterCount();

                    input.focus();

                }

            );

        });


        App.byId(

            "navigation-form"

        ).addEventListener(

            "submit",

            runNavigation

        );

    }


    /* ======================================================
       15. Visualization controls
       ====================================================== */

    function initializeVisualizationControls() {

        document.querySelectorAll(

            ".view-mode"

        ).forEach(function (button) {

            button.addEventListener(

                "click",

                function () {

                    visualizer.setView(

                        button.dataset.view

                    );


                    document.querySelectorAll(

                        ".view-mode"

                    ).forEach(function (otherButton) {

                        const active =

                            otherButton === button;


                        otherButton.classList.toggle(

                            "active",

                            active

                        );


                        otherButton.setAttribute(

                            "aria-pressed",

                            String(active)

                        );

                    });

                }

            );

        });


        App.byId(

            "zoom-in-button"

        ).addEventListener(

            "click",

            () => visualizer.zoomIn()

        );


        App.byId(

            "zoom-out-button"

        ).addEventListener(

            "click",

            () => visualizer.zoomOut()

        );


        App.byId(

            "reset-view-button"

        ).addEventListener(

            "click",

            () => visualizer.resetView()

        );

    }


    /* ======================================================
       16. Export result
       ====================================================== */

    function exportResult() {

        if (!state.execution) {

            return;

        }


        const execution = state.execution;


        const result = execution.result;


        App.downloadJSON(

            result,

            `navagent_${result.scene_id}_${execution.run_id.slice(0, 8)}.json`

        );


        App.notify(

            "success",

            "Result export prepared",

            "The original navigation result has been sent to the browser download manager."

        );

    }


    /* ======================================================
       17. Workspace initialization
       ====================================================== */

    async function initializeWorkspace() {

        setBusy("initialize");


        App.byId(

            "load-scene-button"

        ).addEventListener(

            "click",

            loadSelectedEnvironment

        );


        App.byId(

            "new-session-button"

        ).addEventListener(

            "click",

            loadSelectedEnvironment

        );


        App.byId(

            "dataset-select"

        ).addEventListener(

            "change",

            updateControls

        );


        App.byId(

            "export-result-button"

        ).addEventListener(

            "click",

            exportResult

        );


        initializeInstructionControls();

        initializeVisualizationControls();


        try {

            const existingSession =

                await App.ready;


            if (existingSession) {

                applySession(existingSession);

            }


            await loadDatasets();


            if (

                existingSession &&

                existingSession.latest_run_id

            ) {

                const execution = await API.getRun(

                    existingSession.session_id,

                    existingSession.latest_run_id

                );


                renderExecution(execution);

            }


        } catch (error) {

            showError(error.message);


            App.notify(

                "error",

                "Workspace initialization failed",

                error.message

            );


        } finally {

            updateCharacterCount();

            setBusy(null);

        }

    }


    initializeWorkspace();

})();