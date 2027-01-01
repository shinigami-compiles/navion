/* ==========================================================
   NavAgent - Execution Inspector and Route Analysis
   ========================================================== */

(function () {

    "use strict";

    const App = window.NavApp;
    const API = window.NavAPI;

    const page = document.body.dataset.page;

    const isExecutionPage = page === "execution";
    const isAnalysisPage = page === "analysis";

    if (!isExecutionPage && !isAnalysisPage) {
        return;
    }

    const prefix = isExecutionPage
        ? "execution"
        : "analysis";

    const state = {
        execution: null,
        selectedEventIndex: null,
        selectedRouteId: null,
        busy: false
    };


    /* ======================================================
       01. Shared DOM utilities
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


    function createBadge(status, label) {

        const badge = createElement(
            "span",
            "status-badge"
        );

        App.setBadge(
            badge,
            status,
            label
        );

        return badge;

    }


    function humanize(value) {

        if (value === null || value === undefined) {
            return "—";
        }

        return String(value)

            .replace(/[_-]/g, " ")

            .replace(/\b\w/g, character =>
                character.toUpperCase()
            );

    }


    function formatPreference(preference) {

        if (preference === "shortest") {
            return "Shortest distance";
        }

        if (preference === "clearance") {
            return "Maximum clearance";
        }

        return "—";

    }


    function formatTime(timestamp) {

        const date = new Date(timestamp);

        if (Number.isNaN(date.getTime())) {
            return "—";
        }

        return date.toLocaleTimeString(
            undefined,
            {
                hour12: false
            }
        );

    }


    function showError(message) {

        App.setText(
            `${prefix}-page-error`,
            message
        );

        App.setHidden(
            `${prefix}-page-error`,
            false
        );

    }


    function clearError() {

        App.setHidden(
            `${prefix}-page-error`,
            true
        );

        App.setText(
            `${prefix}-page-error`,
            ""
        );

    }


    /* ======================================================
       02. Shared execution retrieval
       ====================================================== */

    function updateControls() {

        const busy = state.busy;

        const hasExecution =
            state.execution !== null;

        App.setDisabled(
            `${prefix}-refresh-button`,
            busy
        );

        App.setDisabled(
            `${prefix}-load-button`,
            busy
        );

        App.setDisabled(
            `${prefix}-run-id`,
            busy
        );

        App.setDisabled(

            isExecutionPage
                ? "export-execution-button"
                : "export-analysis-button",

            busy || !hasExecution

        );

        if (isExecutionPage) {

            App.setDisabled(

                "copy-event-json-button",

                busy ||
                state.selectedEventIndex === null

            );

        }

        if (isAnalysisPage) {

            const hasRoutes =
                hasExecution &&
                state.execution.result.routes.length > 0;

            App.setDisabled(
                "analysis-route-select",
                busy || !hasRoutes
            );

        }

    }


    function setBusy(busy) {

        state.busy = Boolean(busy);

        App.setText(

            `${prefix}-load-button`,

            busy

                ? "Loading..."

                : isExecutionPage

                    ? "Load Run"

                    : "Load Result"

        );

        updateControls();

    }


    async function loadExecution(
        requestedRunId = null,
        refreshSession = false
    ) {

        if (state.busy) {
            return;
        }

        clearError();

        setBusy(true);

        try {

            await App.ready;

            let session = App.getCurrentSession();

            if (
                refreshSession ||
                (!session && App.getActiveSessionId())
            ) {

                session = await App.restoreSession();

            }

            if (!session) {

                throw new Error(
                    "No active navigation session. Load an environment from the Workspace first."
                );

            }

            const runId =
                requestedRunId || session.latest_run_id;

            if (!runId) {

                throw new Error(
                    "The active session has no recorded navigation executions."
                );

            }

            const execution = await API.getRun(
                session.session_id,
                runId
            );

            state.execution = execution;

            state.selectedEventIndex = null;

            state.selectedRouteId = null;

            App.byId(
                `${prefix}-run-id`
            ).value = execution.run_id;

            if (isExecutionPage) {

                renderExecutionInspector(execution);

            } else {

                renderRouteAnalysis(execution);

            }

        } catch (error) {

            let message = error.message;

            if (state.execution) {

                message +=
                    " The previously loaded record remains displayed.";

                App.byId(
                    `${prefix}-run-id`
                ).value = state.execution.run_id;

            }

            showError(message);

        } finally {

            setBusy(false);

        }

    }


    /* ======================================================
       03. Execution event access
       ====================================================== */

    function getEvents() {

        if (
            !state.execution ||
            !Array.isArray(state.execution.events)
        ) {

            return [];

        }

        return state.execution.events;

    }


    function getEventName(event) {

        return String(
            event.event || "unknown_event"
        );

    }


    /* ======================================================
       04. Event categorization
       ====================================================== */

    function getEventCategory(event) {

        const name = getEventName(event);

        if (

            name.includes("retry") ||

            name.includes("correction")

        ) {

            return "retry";

        }

        if (name.startsWith("llm_")) {
            return "llm";
        }

        if (name.startsWith("tool_")) {
            return "tool";
        }

        if (name === "validation") {
            return "validation";
        }

        if (

            name.includes("decision") ||

            name.includes("infeasibility")

        ) {

            return "decision";

        }

        if (

            name.startsWith("request_") ||

            name.startsWith("cli_")

        ) {

            return "lifecycle";

        }

        return "other";

    }


    function categoryLabel(category) {

        const labels = {

            llm: "LLM",

            tool: "Tool",

            validation: "Validation",

            retry: "Recovery",

            decision: "Decision",

            lifecycle: "Lifecycle",

            other: "Other"

        };

        return labels[category] || "Other";

    }


    function eventStatus(event) {

        const name = getEventName(event);

        if (

            name === "request_failed" ||

            name === "tool_rejected" ||

            event.status === "error"

        ) {

            return "error";

        }

        if (name === "validation") {

            if (event.result?.valid === true) {
                return "success";
            }

            if (event.result?.valid === false) {
                return "rejected";
            }

        }

        if (getEventCategory(event) === "retry") {
            return "warning";
        }

        return "neutral";

    }


    /* ======================================================
       05. Human-readable event names
       ====================================================== */

    function eventTitle(event) {

        const names = {

            cli_started: "Navigation initialized",

            request_started: "Agent request started",

            llm_call: "LLM request",

            llm_response: "LLM response received",

            tool_call: "Navigation tool selected",

            tool_result: "Tool result received",

            tool_rejected: "Tool request rejected",

            validation: "Route candidate validation",

            llm_retry: "Provider retry",

            agent_retry: "Agent retry",

            agent_correction: "Agent correction",

            decision_summary: "Planning decision",

            infeasibility_check: "Infeasibility check",

            request_completed: "Navigation completed",

            request_failed: "Navigation failed",

            cli_result_written: "Result persisted"

        };

        return names[getEventName(event)] ||

            humanize(getEventName(event));

    }


    /* ======================================================
       06. Event descriptions
       ====================================================== */

    function eventDescription(event) {

        const name = getEventName(event);

        const result = event.result || {};

        switch (name) {

            case "cli_started":

                return event.request ||
                    "Navigation execution initialized.";


            case "request_started":

                return event.request ||
                    "The agent began processing the request.";


            case "llm_call":

                return event.step !== undefined

                    ? `Agent step ${event.step}.`

                    : "A request was sent to the configured LLM.";


            case "llm_response":

                if (

                    Array.isArray(event.selected_tools) &&

                    event.selected_tools.length > 0

                ) {

                    return "Selected tools: " +

                        event.selected_tools.join(", ");

                }

                return "The language model returned a response.";


            case "tool_call":

                return event.tool

                    ? `Execute ${humanize(event.tool)}.`

                    : "The agent selected a navigation tool.";


            case "tool_result":

                return result.message ||

                    result.reason ||

                    event.message ||

                    (

                        event.tool

                            ? `${humanize(event.tool)} returned a result.`

                            : "Navigation tool returned a result."

                    );


            case "validation":

                if (result.valid === true) {

                    return (

                        "Candidate passed validation. " +

                        `Length: ${App.formatMeters(result.length_m)}. ` +

                        `Clearance: ${App.formatMeters(result.min_clearance_m)}.`

                    );

                }

                if (result.valid === false) {

                    const checks = Array.isArray(
                        result.failed_checks
                    ) ? result.failed_checks : [];

                    return checks.length

                        ? "Rejected checks: " +

                            checks.map(humanize).join(", ")

                        : "The candidate did not pass validation.";

                }

                return "A candidate validation event was recorded.";


            case "infeasibility_check":

                if (event.proven === true) {

                    return event.proof?.reason ||

                        "Mathematical infeasibility was established.";

                }

                return "No infeasibility proof was established by this check.";


            case "request_completed":

                return event.status

                    ? `Execution status: ${humanize(event.status)}.`

                    : "The agent completed the request.";


            case "request_failed":

                return event.message ||

                    event.reason ||

                    "The agent reported an execution failure.";


            case "cli_result_written":

                return event.status

                    ? `Recorded result status: ${humanize(event.status)}.`

                    : "The navigation result was persisted.";


            default:

                return event.reason ||

                    event.message ||

                    "Inspect the recorded JSON for event details.";

        }

    }


    /* ======================================================
       07. Execution statistics
       ====================================================== */

    function renderExecutionStatistics(execution) {

        const events = getEvents();

        const validations = events.filter(
            event => event.event === "validation"
        );

        const passed = validations.filter(
            event => event.result?.valid === true
        ).length;

        const rejected = validations.filter(
            event => event.result?.valid === false
        ).length;

        const llmCalls = events.filter(
            event => event.event === "llm_call"
        ).length;

        const toolCalls = events.filter(
            event => event.event === "tool_call"
        ).length;

        const retries = events.filter(

            event => getEventName(event).includes("retry")

        ).length;

        App.setText(
            "execution-total-events",
            events.length
        );

        App.setText(
            "execution-llm-calls",
            llmCalls
        );

        App.setText(
            "execution-tool-calls",
            toolCalls
        );

        App.setText(
            "execution-validations",
            validations.length
        );

        App.setText(
            "execution-retries",
            retries
        );

        App.setText(
            "execution-attempts",
            `${execution.result.attempts} / ${execution.result.max_attempts}`
        );

        App.setText(
            "execution-passed-validations",
            passed
        );

        App.setText(
            "execution-rejected-validations",
            rejected
        );

        App.setText(
            "execution-final-routes",
            execution.result.routes.length
        );

    }


    /* ======================================================
       08. Selected event details
       ====================================================== */

    function clearSelectedEvent() {

        state.selectedEventIndex = null;

        App.setHidden(
            "selected-event",
            true
        );

        App.setHidden(
            "event-detail-empty",
            false
        );

        App.setDisabled(
            "copy-event-json-button",
            true
        );

    }


    function selectEvent(index) {

        const event = getEvents()[index];

        if (!event) {
            clearSelectedEvent();
            return;
        }

        state.selectedEventIndex = index;

        const category = getEventCategory(event);

        const status = eventStatus(event);

        App.setBadge(

            "selected-event-category",

            status === "neutral"
                ? "info"
                : status,

            categoryLabel(category)

        );

        App.setText(
            "selected-event-title",
            eventTitle(event)
        );

        App.setText(
            "selected-event-description",
            eventDescription(event)
        );

        App.setText(
            "selected-event-name",
            getEventName(event)
        );

        App.setText(
            "selected-event-time",
            App.formatDateTime(event.timestamp)
        );

        App.setText(
            "selected-event-index",
            `${index + 1} / ${getEvents().length}`
        );

        App.setText(
            "selected-event-json",
            JSON.stringify(event, null, 2)
        );

        App.setHidden(
            "event-detail-empty",
            true
        );

        App.setHidden(
            "selected-event",
            false
        );

        document.querySelectorAll(
            ".timeline-event"
        ).forEach(function (button) {

            const selected =

                Number(button.dataset.eventIndex) === index;

            button.classList.toggle(
                "selected",
                selected
            );

            button.setAttribute(
                "aria-pressed",
                String(selected)
            );

        });

        updateControls();

    }


    /* ======================================================
       09. Timeline rendering and filtering
       ====================================================== */

    function renderTimeline() {

        const container = App.byId(
            "execution-timeline"
        );

        const events = getEvents();

        const categoryFilter = App.byId(
            "event-type-filter"
        ).value;

        const search = App.byId(
            "event-search-input"
        ).value.trim().toLowerCase();

        const filtered = events

            .map(function (event, index) {

                return {
                    event: event,
                    index: index
                };

            })

            .filter(function (entry) {

                const event = entry.event;

                const category = getEventCategory(event);

                if (

                    categoryFilter !== "all" &&

                    category !== categoryFilter

                ) {

                    return false;

                }

                if (!search) {
                    return true;
                }

                const searchable = [

                    getEventName(event),

                    eventTitle(event),

                    eventDescription(event),

                    JSON.stringify(event)

                ].join(" ").toLowerCase();

                return searchable.includes(search);

            });

        container.replaceChildren();

        App.setText(
            "timeline-event-count",
            `${filtered.length} of ${events.length} events`
        );

        if (filtered.length === 0) {

            const empty = createElement(
                "div",
                "empty-state compact-empty"
            );

            empty.append(

                createElement(
                    "h3",
                    "",
                    events.length === 0
                        ? "No recorded events"
                        : "No matching events"
                ),

                createElement(
                    "p",
                    "",
                    events.length === 0
                        ? "Load an execution containing recorded events."
                        : "Change the event category or search term."
                )

            );

            container.appendChild(empty);

            clearSelectedEvent();

            return;

        }

        const template = App.byId(
            "timeline-event-template"
        );

        const fragment = document.createDocumentFragment();

        filtered.forEach(function (entry) {

            const event = entry.event;

            const category = getEventCategory(event);

            const status = eventStatus(event);

            const button = template.content
                .firstElementChild
                .cloneNode(true);

            button.dataset.category = category;

            button.dataset.status = status;

            button.dataset.eventIndex = entry.index;

            button.querySelector(
                ".timeline-event-title"
            ).textContent = eventTitle(event);

            button.querySelector(
                ".timeline-event-time"
            ).textContent = formatTime(event.timestamp);

            button.querySelector(
                ".timeline-event-description"
            ).textContent = eventDescription(event);

            App.setBadge(

                button.querySelector(
                    ".timeline-event-category"
                ),

                status === "neutral"
                    ? "info"
                    : status,

                categoryLabel(category)

            );

            button.addEventListener(
                "click",
                () => selectEvent(entry.index)
            );

            fragment.appendChild(button);

        });

        container.appendChild(fragment);

        const selectionStillVisible = filtered.some(

            entry =>
                entry.index === state.selectedEventIndex

        );

        selectEvent(

            selectionStillVisible

                ? state.selectedEventIndex

                : filtered[0].index

        );

    }


    /* ======================================================
       10. Execution Inspector summary
       ====================================================== */

    function renderExecutionInspector(execution) {

        const result = execution.result;

        App.setBadge(

            "execution-record-status",

            result.status,

            App.getStatusMeta(result.status).label

        );

        App.setHidden(
            "execution-summary",
            false
        );

        App.setText(
            "execution-request-text",
            execution.request
        );

        App.setText(
            "execution-scene-id",
            result.scene_id
        );

        App.setText(
            "execution-result-status",
            App.getStatusMeta(result.status).label
        );

        App.setText(
            "execution-started-at",
            App.formatDateTime(execution.started_at)
        );

        App.setText(
            "execution-duration",
            App.formatDuration(execution.duration_seconds)
        );

        App.setHidden(
            "execution-final-outcome",
            false
        );

        App.renderStructuredExplanation(
            "execution-outcome-explanation",
            result.explanation
        );

        App.setHidden(
            "execution-outcome-error",
            !result.error
        );

        if (result.error) {

            App.setText(

                "execution-outcome-error",

                `${result.error.code}: ${result.error.message}`

            );

        }

        App.byId(
            "execution-analysis-link"
        ).href = App.buildRunUrl(
            "/analysis",
            execution.run_id
        );

        App.byId(
            "event-type-filter"
        ).value = "all";

        App.byId(
            "event-search-input"
        ).value = "";

        renderExecutionStatistics(execution);

        renderTimeline();

    }


    /* ======================================================
       11. Copy selected event JSON
       ====================================================== */

    async function copySelectedEvent() {

        const index = state.selectedEventIndex;

        if (index === null || state.busy) {
            return;
        }

        const event = getEvents()[index];

        if (!event) {
            return;
        }

        try {

            await App.copyText(
                JSON.stringify(event, null, 2)
            );

            App.notify(
                "success",
                "Event copied",
                "Recorded event JSON copied to clipboard."
            );

        } catch (error) {

            App.notify(
                "error",
                "Clipboard unavailable",
                error.message
            );

        }

    }


    /* ======================================================
       12. Route metric calculations
       ====================================================== */

    function getPeakAltitude(route) {

        if (

            !route ||

            !Array.isArray(route.waypoints) ||

            route.waypoints.length === 0

        ) {

            return null;

        }

        return Math.max(
            ...route.waypoints.map(point => point[2])
        );

    }


    function calculateSegmentLength(first, second) {

        return Math.hypot(

            second[0] - first[0],

            second[1] - first[1],

            second[2] - first[2]

        );

    }


    function calculateWaypointMetrics(route) {

        let cumulativeDistance = 0;

        return route.waypoints.map(function (point, index) {

            const segmentLength = index === 0

                ? 0

                : calculateSegmentLength(
                    route.waypoints[index - 1],
                    point
                );

            cumulativeDistance += segmentLength;

            return {

                point: point,

                segmentLength: segmentLength,

                cumulativeDistance: cumulativeDistance

            };

        });

    }


    function getSelectedRoute() {

        if (!state.execution) {
            return null;
        }

        return state.execution.result.routes.find(

            route => route.id === state.selectedRouteId

        ) || null;

    }


    /* ======================================================
       13. Recommended route metrics
       ====================================================== */

    function renderRecommendedMetrics(result) {

        const recommended = result.routes.find(

            route => route.id === result.recommended_route_id

        );

        App.setText(
            "analysis-recommended-route",
            recommended ? recommended.id : "—"
        );

        App.setText(
            "analysis-recommended-length",
            recommended
                ? App.formatMeters(recommended.length_m)
                : "—"
        );

        App.setText(
            "analysis-recommended-clearance",
            recommended
                ? App.formatMeters(recommended.min_clearance_m)
                : "—"
        );

        App.setText(
            "analysis-recommended-altitude",
            recommended
                ? App.formatMeters(getPeakAltitude(recommended))
                : "—"
        );

        App.setText(
            "analysis-valid-route-count",
            result.routes.length
        );

    }


    /* ======================================================
       14. Route comparison table
       ====================================================== */

    function renderComparisonTable(result) {

        const body = App.byId(
            "route-comparison-body"
        );

        body.replaceChildren();

        if (!result.routes.length) {

            const row = createElement("tr");

            const cell = createElement(

                "td",

                "table-empty-cell",

                "No valid routes were returned for this execution."

            );

            cell.colSpan = 7;

            row.appendChild(cell);

            body.appendChild(row);

            return;

        }

        result.routes.forEach(function (route) {

            const row = createElement("tr");

            const recommended =

                route.id === result.recommended_route_id;

            if (recommended) {

                row.classList.add(
                    "recommended-row"
                );

            }

            row.dataset.routeId = route.id;

            const routeCell = createElement(
                "td",
                "",
                route.id
            );

            if (recommended) {

                routeCell.appendChild(
                    document.createTextNode(" · Recommended")
                );

            }

            row.append(

                routeCell,

                createElement("td", "", route.rank),

                createElement(
                    "td",
                    "",
                    App.formatNumber(route.length_m)
                ),

                createElement(
                    "td",
                    "",
                    App.formatNumber(route.min_clearance_m)
                ),

                createElement(
                    "td",
                    "",
                    App.formatNumber(getPeakAltitude(route))
                ),

                createElement(
                    "td",
                    "",
                    route.waypoints.length
                )

            );

            const validationCell = createElement("td");

            validationCell.appendChild(

                createBadge(

                    route.validation.status === "valid"
                        ? "valid"
                        : "neutral",

                    humanize(route.validation.status)

                )

            );

            row.appendChild(validationCell);

            body.appendChild(row);

        });

    }


    /* ======================================================
       15. Route selector
       ====================================================== */

    function populateRouteSelector(result) {

        const select = App.byId(
            "analysis-route-select"
        );

        select.replaceChildren();

        if (!result.routes.length) {

            const option = createElement(

                "option",

                "",

                "No routes available"

            );

            option.value = "";

            select.appendChild(option);

            state.selectedRouteId = null;

            renderSelectedRoute();

            return;

        }

        result.routes.forEach(function (route) {

            const option = createElement("option");

            option.value = route.id;

            option.textContent =

                route.id +

                (

                    route.id === result.recommended_route_id

                        ? " — Recommended"

                        : ` — Rank ${route.rank}`

                );

            select.appendChild(option);

        });

        const preferredRoute = result.routes.find(

            route =>
                route.id === result.recommended_route_id

        ) || result.routes[0];

        select.value = preferredRoute.id;

        state.selectedRouteId = preferredRoute.id;

        renderSelectedRoute();

    }


    /* ======================================================
       16. Constraint compliance
       ====================================================== */

    function setCompliance(
        name,
        value,
        passed
    ) {

        App.setText(
            `compliance-${name}-value`,
            value
        );

        App.setBadge(

            `compliance-${name}-status`,

            passed === true
                ? "success"
                : passed === false
                    ? "danger"
                    : "neutral",

            passed === true
                ? "Passed"
                : passed === false
                    ? "Failed"
                    : "Not checked"

        );

    }


    function clearCompliance() {

        [

            "clearance",

            "bounds",

            "altitude",

            "distance"

        ].forEach(function (name) {

            setCompliance(name, "—", null);

        });

    }


    function renderCompliance(route) {

        if (!route || !state.execution) {

            clearCompliance();

            return;

        }

        const result = state.execution.result;

        const constraints = result.constraints_applied || {};

        const checks = route.validation.checks || {};

        setCompliance(

            "clearance",

            `${App.formatMeters(route.min_clearance_m)} measured · ` +

            `${App.formatMeters(constraints.clearance)} required`,

            checks.obstacle_clearance

        );

        let boundsDescription =

            "Recorded environment bounds check.";

        if (

            state.execution.scene_matches_result &&

            state.execution.scene?.bounds

        ) {

            boundsDescription =

                App.formatCoordinates(
                    state.execution.scene.bounds.min
                ) +

                " → " +

                App.formatCoordinates(
                    state.execution.scene.bounds.max
                );

        }

        setCompliance(

            "bounds",

            boundsDescription,

            checks.bounds

        );

        setCompliance(

            "altitude",

            `${App.formatMeters(getPeakAltitude(route))} peak · ` +

            `${App.formatMeters(constraints.max_altitude)} limit`,

            checks.altitude

        );

        setCompliance(

            "distance",

            `${App.formatMeters(route.length_m)} measured · ` +

            `${App.formatMeters(constraints.max_distance)} limit`,

            checks.distance

        );

    }


    /* ======================================================
       17. Waypoint table
       ====================================================== */

    function renderWaypointTable(route) {

        const body = App.byId(
            "waypoint-table-body"
        );

        body.replaceChildren();

        if (!route) {

            App.setText(
                "waypoint-count-label",
                "No route selected"
            );

            const row = createElement("tr");

            const cell = createElement(

                "td",

                "table-empty-cell",

                "No route waypoints available."

            );

            cell.colSpan = 7;

            row.appendChild(cell);

            body.appendChild(row);

            return;

        }

        const metrics = calculateWaypointMetrics(route);

        App.setText(
            "waypoint-count-label",
            `${route.id} · ${metrics.length} waypoints`
        );

        metrics.forEach(function (entry, index) {

            const row = createElement("tr");

            let position = "Intermediate";

            let positionClass = "";

            if (index === 0) {

                position = "Start";

                positionClass = "waypoint-start";

            } else if (index === metrics.length - 1) {

                position = "Goal";

                positionClass = "waypoint-goal";

            }

            row.append(

                createElement("td", "", `P${index + 1}`),

                createElement(
                    "td",
                    "",
                    App.formatNumber(entry.point[0])
                ),

                createElement(
                    "td",
                    "",
                    App.formatNumber(entry.point[1])
                ),

                createElement(
                    "td",
                    "",
                    App.formatNumber(entry.point[2])
                ),

                createElement(
                    "td",
                    "",
                    App.formatNumber(entry.segmentLength)
                ),

                createElement(
                    "td",
                    "",
                    App.formatNumber(entry.cumulativeDistance)
                ),

                createElement(
                    "td",
                    positionClass,
                    position
                )

            );

            body.appendChild(row);

        });

    }


    /* ======================================================
       18. Altitude chart rendering
       ====================================================== */

    function prepareChartCanvas(canvas) {

        const rectangle = canvas.getBoundingClientRect();

        const width = Math.round(rectangle.width);

        const height = Math.round(rectangle.height);

        if (width <= 0 || height <= 0) {
            return null;
        }

        const ratio = Math.min(
            window.devicePixelRatio || 1,
            1.5
        );

        const pixelWidth = Math.round(width * ratio);

        const pixelHeight = Math.round(height * ratio);

        if (

            canvas.width !== pixelWidth ||

            canvas.height !== pixelHeight

        ) {

            canvas.width = pixelWidth;

            canvas.height = pixelHeight;

        }

        const context = canvas.getContext("2d");

        if (!context) {
            return null;
        }

        context.setTransform(ratio, 0, 0, ratio, 0, 0);

        context.clearRect(0, 0, width, height);

        context.fillStyle = "#0d0b14";

        context.fillRect(0, 0, width, height);

        return {

            context: context,

            width: width,

            height: height

        };

    }


    function drawAltitudeProfile(route) {

        const canvas = App.byId(
            "altitude-profile-canvas"
        );

        const chart = prepareChartCanvas(canvas);

        if (!chart || !route || !state.execution) {
            return;
        }

        const result = state.execution.result;

        const altitudeLimit =
            result.constraints_applied?.max_altitude;

        const metrics = calculateWaypointMetrics(route);

        const distances = metrics.map(
            entry => entry.cumulativeDistance
        );

        const altitudes = metrics.map(
            entry => entry.point[2]
        );

        if (

            !distances.every(Number.isFinite) ||

            !altitudes.every(Number.isFinite)

        ) {

            return;

        }

        const context = chart.context;

        const width = chart.width;

        const height = chart.height;

        const totalDistance = distances[distances.length - 1];

        const xMaximum = totalDistance > 0
            ? totalDistance
            : 1;

        const allAltitudes = altitudes.slice();

        if (Number.isFinite(altitudeLimit)) {
            allAltitudes.push(altitudeLimit);
        }

        let yMinimum = Math.min(...allAltitudes);

        let yMaximum = Math.max(...allAltitudes);

        if (yMaximum === yMinimum) {

            yMinimum -= 1;

            yMaximum += 1;

        } else {

            const padding =
                (yMaximum - yMinimum) * 0.1;

            yMinimum -= padding;

            yMaximum += padding;

        }

        const plot = {

            left: 56,

            top: 22,

            right: width - 20,

            bottom: height - 45

        };

        const plotWidth = plot.right - plot.left;

        const plotHeight = plot.bottom - plot.top;

        if (plotWidth <= 0 || plotHeight <= 0) {
            return;
        }

        function projectX(distance) {

            return plot.left +

                (distance / xMaximum) * plotWidth;

        }

        function projectY(altitude) {

            return plot.bottom -

                (

                    (altitude - yMinimum) /

                    (yMaximum - yMinimum)

                ) * plotHeight;

        }

        context.font =
            '11px "Segoe UI", Arial, sans-serif';

        context.lineWidth = 1;

        /* Horizontal grid and altitude ticks */

        for (let index = 0; index <= 4; index++) {

            const altitude =

                yMinimum +

                (yMaximum - yMinimum) * index / 4;

            const y = projectY(altitude);

            context.beginPath();

            context.strokeStyle = "#3b2e48";

            context.moveTo(plot.left, y);

            context.lineTo(plot.right, y);

            context.stroke();

            context.fillStyle = "#b2a5c1";

            context.textAlign = "right";

            context.textBaseline = "middle";

            context.fillText(

                App.formatNumber(altitude, 2),

                plot.left - 8,

                y

            );

        }

        /* Vertical grid and cumulative distance ticks */

        for (let index = 0; index <= 4; index++) {

            const distance = xMaximum * index / 4;

            const x = projectX(distance);

            context.beginPath();

            context.strokeStyle = "#30263e";

            context.moveTo(x, plot.top);

            context.lineTo(x, plot.bottom);

            context.stroke();

            context.fillStyle = "#b2a5c1";

            context.textAlign = "center";

            context.textBaseline = "top";

            context.fillText(

                App.formatNumber(distance, 2),

                x,

                plot.bottom + 8

            );

        }

        /* Chart axes */

        context.beginPath();

        context.strokeStyle = "#82718f";

        context.moveTo(
            plot.left,
            plot.top
        );

        context.lineTo(
            plot.left,
            plot.bottom
        );

        context.lineTo(
            plot.right,
            plot.bottom
        );

        context.stroke();

        /* Maximum altitude restriction */

        if (Number.isFinite(altitudeLimit)) {

            const limitY = projectY(altitudeLimit);

            context.save();

            context.beginPath();

            context.strokeStyle = "#f59e0b";

            context.lineWidth = 1.5;

            context.setLineDash([6, 4]);

            context.moveTo(
                plot.left,
                limitY
            );

            context.lineTo(
                plot.right,
                limitY
            );

            context.stroke();

            context.restore();

        }

        /* Actual route altitude profile */

        context.beginPath();

        context.strokeStyle = "#34d399";

        context.lineWidth = 2.5;

        context.lineJoin = "round";

        context.lineCap = "round";

        metrics.forEach(function (entry, index) {

            const x = projectX(
                entry.cumulativeDistance
            );

            const y = projectY(
                entry.point[2]
            );

            if (index === 0) {

                context.moveTo(x, y);

            } else {

                context.lineTo(x, y);

            }

        });

        context.stroke();

        /* Waypoint markers */

        context.fillStyle = "#34d399";

        metrics.forEach(function (entry) {

            context.beginPath();

            context.arc(

                projectX(entry.cumulativeDistance),

                projectY(entry.point[2]),

                3,

                0,

                Math.PI * 2

            );

            context.fill();

        });

        /* Axis labels */

        context.fillStyle = "#b2a5c1";

        context.textAlign = "center";

        context.textBaseline = "middle";

        context.fillText(

            "Cumulative distance (m)",

            plot.left + plotWidth / 2,

            height - 12

        );

        context.save();

        context.translate(

            13,

            plot.top + plotHeight / 2

        );

        context.rotate(-Math.PI / 2);

        context.fillText(
            "Altitude (m)",
            0,
            0
        );

        context.restore();

    }


    /* ======================================================
       19. Selected route rendering
       ====================================================== */

    function renderSelectedRoute() {

        const route = getSelectedRoute();

        document.querySelectorAll(
            "#route-comparison-body tr"
        ).forEach(function (row) {

            row.classList.toggle(

                "selected-row",

                route !== null &&

                row.dataset.routeId === route.id

            );

        });

        renderWaypointTable(route);

        renderCompliance(route);

        App.setHidden(
            "altitude-profile-empty",
            route !== null
        );

        App.setText(

            "altitude-profile-label",

            route
                ? `${route.id} altitude along the route`
                : "No route selected"

        );

        App.setText(

            "profile-peak-altitude",

            route
                ? App.formatMeters(getPeakAltitude(route))
                : "—"

        );

        App.setText(

            "profile-altitude-limit",

            route

                ? App.formatMeters(

                    state.execution.result

                        .constraints_applied?.max_altitude

                )

                : "—"

        );

        drawAltitudeProfile(route);

        updateControls();

    }


    
    /* ======================================================
       20. Rejected candidate evidence
       ====================================================== */

    function renderRejectedRoutes(result) {

        const container = App.byId(
            "analysis-rejected-routes"
        );


        if (!container) {

            return;

        }


        const rejected = Array.isArray(
            result.rejected_routes
        )

            ? result.rejected_routes

            : [];


        container.replaceChildren();


        App.setText(
            "analysis-rejected-count",
            rejected.length
        );


        /* --------------------------------------------------
           Empty rejection state
           -------------------------------------------------- */

        if (rejected.length === 0) {

            const empty = createElement(
                "div",
                "empty-state compact-empty"
            );


            empty.appendChild(

                createElement(

                    "p",

                    "",

                    "No rejected-route evidence is included in this result. Inspect execution events for detailed validation activity."

                )

            );


            container.appendChild(empty);


            return;

        }


        /* --------------------------------------------------
           Calculate failure-category statistics
           -------------------------------------------------- */

        const failureCounts = new Map();


        function getFailedChecks(route) {

            return Array.isArray(
                route.failed_checks
            )

                ? Array.from(

                    new Set(

                        route.failed_checks.filter(

                            check =>

                                typeof check === "string" &&

                                check.trim()

                        )

                    )

                )

                : [];

        }


        rejected.forEach(function (route) {

            const checks = getFailedChecks(route);


            checks.forEach(function (check) {

                failureCounts.set(

                    check,

                    (failureCounts.get(check) || 0) + 1

                );

            });

        });


        /* --------------------------------------------------
           Rejected evidence summary container
           -------------------------------------------------- */

        const summary = createElement(

            "div",

            "rejection-summary"

        );


        const metrics = createElement(

            "div",

            "rejection-summary-metrics"

        );


        /* --------------------------------------------------
           Rejection summary metric builder
           -------------------------------------------------- */

        function appendMetric(
            label,
            value
        ) {

            const metric = createElement(

                "div",

                "rejection-summary-metric"

            );


            metric.append(

                createElement(

                    "span",

                    "rejection-summary-label",

                    label

                ),


                createElement(

                    "strong",

                    "rejection-summary-value",

                    value

                )

            );


            metrics.appendChild(metric);

        }


        appendMetric(

            "Rejected route records",

            rejected.length

        );


        appendMetric(

            "Failure categories",

            failureCounts.size

        );


        summary.appendChild(metrics);


        /* --------------------------------------------------
           Failure-reason breakdown
           -------------------------------------------------- */

        const breakdown = createElement(

            "div",

            "rejection-summary-breakdown"

        );


        breakdown.appendChild(

            createElement(

                "h3",

                "rejection-summary-heading",

                "Failure reasons"

            )

        );


        const orderedCounts = Array.from(

            failureCounts.entries()

        ).sort(function (first, second) {


            return second[1] - first[1]

                || first[0].localeCompare(second[0]);

        });


        orderedCounts.forEach(function (entry) {

            const row = createElement(

                "div",

                "rejection-summary-row"

            );


            row.append(

                createElement(

                    "span",

                    "rejection-summary-reason",

                    humanize(entry[0])

                ),


                createElement(

                    "strong",

                    "rejection-summary-count",

                    entry[1]

                )

            );


            breakdown.appendChild(row);

        });


        summary.appendChild(breakdown);


        /* Explain the meaning of rejection statistics. */

        summary.appendChild(

            createElement(

                "p",

                "rejection-summary-note",

                "Counts describe rejected routes included in this result. A route may fail more than one check; these counts are not planning attempts."

            )

        );


        container.appendChild(summary);


        /* --------------------------------------------------
           Expandable rejected-route evidence
           -------------------------------------------------- */

        const details = createElement(

            "details",

            "rejected-evidence-details"

        );


        /*
           Small evidence sets remain expanded.

           Larger evidence sets are collapsed initially
           to prevent excessive vertical scrolling.
        */

        details.open = rejected.length <= 4;


        const toggle = createElement(

            "summary",

            "rejected-evidence-toggle",

            `Rejected candidate details (${rejected.length})`

        );


        const cards = createElement(

            "div",

            "rejected-route-cards-grid"

        );


        /* --------------------------------------------------
           Render individual rejected-route records
           -------------------------------------------------- */

        rejected.forEach(function (route, index) {

            const card = createElement(

                "article",

                "rejected-route-card"

            );


            const header = createElement(

                "div",

                "rejected-route-header"

            );


            header.append(

                createElement(

                    "strong",

                    "rejected-route-title",

                    route.id ||

                    `Rejected candidate ${index + 1}`

                ),


                createBadge(

                    "rejected",

                    "Rejected"

                )

            );


            /* Failed validation categories */

            const checks = createElement(

                "div",

                "rejected-route-checks"

            );


            getFailedChecks(route).forEach(

                function (check) {

                    checks.appendChild(

                        createBadge(

                            "error",

                            humanize(check)

                        )

                    );

                }

            );


            /* Recorded waypoint information */

            const waypointCount = Array.isArray(

                route.waypoints

            )

                ? route.waypoints.length

                : 0;


            card.append(

                header,

                checks,

                createElement(

                    "p",

                    "rejected-route-detail",

                    `${waypointCount} recorded waypoints`

                )

            );


            cards.appendChild(card);

        });


        details.append(

            toggle,

            cards

        );


        container.appendChild(details);

    }



    /* ======================================================
       21. Result explanation and shortfall
       ====================================================== */

    function renderExplanation(result) {

        App.renderStructuredExplanation(
            "analysis-explanation",
            result.explanation
        );

        App.setHidden(
            "analysis-shortfall",
            !result.shortfall
        );

        if (result.shortfall) {

            App.setText(
                "analysis-shortfall-kind",
                humanize(result.shortfall.kind)
            );

            App.setText(
                "analysis-shortfall-code",
                result.shortfall.code
            );

            App.setText(
                "analysis-shortfall-reason",
                result.shortfall.reason
            );

        }

        App.setHidden(
            "analysis-agent-error",
            !result.error
        );

        if (result.error) {

            App.setText(
                "analysis-agent-error-code",
                result.error.code
            );

            App.setText(
                "analysis-agent-error-message",
                result.error.message
            );

        }

    }


    /* ======================================================
       22. Complete Route Analysis rendering
       ====================================================== */

    function renderRouteAnalysis(execution) {

        const result = execution.result;

        App.setBadge(

            "analysis-result-status",

            result.status,

            App.getStatusMeta(result.status).label

        );

        App.setHidden(
            "analysis-request-summary",
            false
        );

        App.setText(
            "analysis-request-text",
            execution.request
        );

        App.setText(
            "analysis-scene-id",
            result.scene_id
        );

        App.setText(
            "analysis-preference",
            formatPreference(result.preference)
        );

        App.setText(
            "analysis-attempts",
            `${result.attempts} / ${result.max_attempts}`
        );

        App.setText(
            "analysis-duration",
            App.formatDuration(execution.duration_seconds)
        );

        const obstacleFree =

            execution.scene_matches_result === true &&

            Array.isArray(execution.scene?.obstacles) &&

            execution.scene.obstacles.length === 0 &&

            result.routes.length > 0;

        App.setHidden(
            "analysis-clearance-note",
            !obstacleFree
        );

        App.byId(
            "analysis-execution-link"
        ).href = App.buildRunUrl(
            "/execution",
            execution.run_id
        );

        renderRecommendedMetrics(result);

        renderComparisonTable(result);

        renderRejectedRoutes(result);

        renderExplanation(result);

        populateRouteSelector(result);

    }


    /* ======================================================
       23. Export execution or result
       ====================================================== */

    function exportData() {

        if (state.busy || !state.execution) {
            return;
        }

        const execution = state.execution;

        const shortId = execution.run_id.slice(0, 8);

        if (isExecutionPage) {

            App.downloadJSON(

                execution,

                `navagent_execution_${shortId}.json`

            );

        } else {

            App.downloadJSON(

                execution.result,

                `navagent_result_${shortId}.json`

            );

        }

        App.notify(
            "success",
            "Export prepared",
            "The JSON file has been sent to the browser download manager."
        );

    }


    /* ======================================================
       24. Execution Inspector controls
       ====================================================== */

    function initializeExecutionControls() {

        App.byId(
            "event-type-filter"
        ).addEventListener(
            "change",
            renderTimeline
        );

        App.byId(
            "event-search-input"
        ).addEventListener(
            "input",
            renderTimeline
        );

        App.byId(
            "copy-event-json-button"
        ).addEventListener(
            "click",
            copySelectedEvent
        );

        App.byId(
            "export-execution-button"
        ).addEventListener(
            "click",
            exportData
        );

    }


    /* ======================================================
       25. Route Analysis controls
       ====================================================== */

    function initializeAnalysisControls() {

        App.byId(
            "analysis-route-select"
        ).addEventListener(

            "change",

            function (event) {

                state.selectedRouteId =
                    event.target.value || null;

                renderSelectedRoute();

            }

        );

        App.byId(
            "export-analysis-button"
        ).addEventListener(
            "click",
            exportData
        );

        const redraw = function () {

            drawAltitudeProfile(
                getSelectedRoute()
            );

        };

        const canvas = App.byId(
            "altitude-profile-canvas"
        );

        if (typeof ResizeObserver !== "undefined") {

            const observer = new ResizeObserver(
                redraw
            );

            observer.observe(canvas);

        } else {

            window.addEventListener(
                "resize",
                redraw
            );

        }

    }


    /* ======================================================
       26. Shared page initialization
       ====================================================== */

    function initializePage() {

        App.byId(

            `${prefix}-lookup-form`

        ).addEventListener(

            "submit",

            function (event) {

                event.preventDefault();

                const runId = App.byId(

                    `${prefix}-run-id`

                ).value.trim();

                if (!runId) {

                    showError(
                        "Enter an execution run identifier."
                    );

                    return;

                }

                loadExecution(runId);

            }

        );

        App.byId(

            `${prefix}-refresh-button`

        ).addEventListener(

            "click",

            function () {

                loadExecution(null, true);

            }

        );

        if (isExecutionPage) {

            initializeExecutionControls();

        } else {

            initializeAnalysisControls();

        }

        updateControls();

        const requestedRunId =
            App.getRequestedRunId();

        loadExecution(requestedRunId);

    }


    initializePage();

})();