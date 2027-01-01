/* ==========================================================
   NavAgent - Shared frontend application controller
   ========================================================== */

(function () {

    "use strict";


    /* ======================================================
       01. Application state configuration
       ====================================================== */

    const SESSION_STORAGE_KEY =

        "navagent.active_session.v1";


    const IDENTIFIER_PATTERN =

        /^[a-f0-9]{32}$/;


    let activeSessionId = readStoredSessionId();

    let currentSession = null;

    let notificationTimer = null;


    /* ======================================================
       02. DOM utilities
       ====================================================== */

    function byId(id) {

        return document.getElementById(id);

    }


    function resolveElement(target) {

        return typeof target === "string"

            ? byId(target)

            : target;

    }


    function setText(
        target,
        value
    ) {

        const element = resolveElement(target);


        if (element) {

            element.textContent =

                value === null || value === undefined

                    ? "—"

                    : String(value);

        }

    }



    /* ======================================================
       Shared structured explanation renderer
       ====================================================== */

    function renderStructuredExplanation(
        target,
        explanation
    ) {

        const element = resolveElement(target);

        if (!element) {

            return;

        }


        const text =

            explanation === null ||

            explanation === undefined

                ? "—"

                : String(explanation);


        /* --------------------------------------------------
           Supported explanation section headings
           -------------------------------------------------- */

        const headings = new Map([

            [
                "Session Updates",
                "info"
            ],

            [
                "Environment Assessment",
                "default"
            ],

            [
                "Recommendation Reasoning",
                "recommendation"
            ],

            [
                "Spatial Route Strategy",
                "default"
            ],

            [
                "Alternative Route Comparison",
                "default"
            ],

            [
                "Constraint Compliance",
                "default"
            ],

            [
                "Clearance and Boundary Considerations",
                "warning"
            ],

            [
                "Planning and Validation Insights",
                "default"
            ],

            [
                "Mathematical Infeasibility",
                "danger"
            ],

            [
                "Search Outcome",
                "warning"
            ]

        ]);


        /* --------------------------------------------------
           Normalize and separate explanation paragraphs
           -------------------------------------------------- */

        const blocks = text

            .replace(/\r\n?/g, "\n")

            .trim()

            .split(/\n[^\S\n]*\n(?:[^\S\n]*\n)*/);


        const firstLines = blocks[0].split("\n");


        /* --------------------------------------------------
           Backward compatibility for older explanations
           -------------------------------------------------- */

        if (

            firstLines.length < 2 ||

            !headings.has(firstLines[0].trim())

        ) {

            element.classList.remove(

                "structured-explanation"

            );

            element.textContent = text;

            return;

        }


        /* --------------------------------------------------
           Extract recognized explanation sections
           -------------------------------------------------- */

        const sections = [];


        blocks.forEach(function (block) {

            const lines = block.split("\n");

            const heading = lines[0].trim();


            if (

                lines.length > 1 &&

                headings.has(heading)

            ) {

                sections.push({

                    title: heading,

                    content: lines

                        .slice(1)

                        .join("\n")

                        .trim(),

                    variant: headings.get(heading)

                });

            } else if (sections.length > 0) {

                sections[sections.length - 1].content +=

                    "\n\n" + block;

            }

        });


        /* --------------------------------------------------
           Construct explanation elements safely
           -------------------------------------------------- */

        const fragment =

            document.createDocumentFragment();


        sections.forEach(function (section) {

            const wrapper =

                document.createElement("span");


            wrapper.classList.add(

                "explanation-section",

                "explanation-section--" + section.variant

            );


            /* Section heading */

            const heading =

                document.createElement("span");


            heading.className =

                "explanation-section-title";


            heading.setAttribute(

                "role",

                "heading"

            );


            heading.setAttribute(

                "aria-level",

                "3"

            );


            heading.textContent =

                section.title;


            /* Section content */

            const content =

                document.createElement("span");


            content.className =

                "explanation-section-content";


            content.textContent =

                section.content;


            wrapper.append(

                heading,

                content

            );


            fragment.appendChild(wrapper);

        });


        /* --------------------------------------------------
           Replace previous explanation
           -------------------------------------------------- */

        element.classList.add(

            "structured-explanation"

        );


        element.replaceChildren(fragment);

    }



    function setHidden(
        target,
        hidden
    ) {

        const element = resolveElement(target);


        if (element) {

            element.hidden = Boolean(hidden);

        }

    }


    function setDisabled(
        target,
        disabled
    ) {

        const element = resolveElement(target);


        if (element && "disabled" in element) {

            element.disabled = Boolean(disabled);

        }

    }


    /* ======================================================
       03. Browser session storage
       ====================================================== */

    function readStoredSessionId() {

        try {

            const storedId =

                window.localStorage.getItem(

                    SESSION_STORAGE_KEY

                );


            if (

                storedId &&

                IDENTIFIER_PATTERN.test(storedId)

            ) {

                return storedId;

            }

        } catch (error) {

            console.warn(

                "Browser storage is unavailable.",

                error

            );

        }


        return null;

    }


    function persistSessionId(sessionId) {

        try {

            window.localStorage.setItem(

                SESSION_STORAGE_KEY,

                sessionId

            );

        } catch (error) {

            console.warn(

                "Could not persist the active session identifier.",

                error

            );

        }

    }


    function removeStoredSessionId() {

        try {

            window.localStorage.removeItem(

                SESSION_STORAGE_KEY

            );

        } catch (error) {

            console.warn(

                "Could not remove the stored session identifier.",

                error

            );

        }

    }


    /* ======================================================
       04. Active session management
       ====================================================== */

    function getActiveSessionId() {

        return activeSessionId;

    }


    function getCurrentSession() {

        return currentSession;

    }


    function setActiveSession(session) {

        if (

            !session ||

            typeof session !== "object" ||

            typeof session.session_id !== "string" ||

            !IDENTIFIER_PATTERN.test(session.session_id)

        ) {

            throw new Error(

                "Invalid navigation session."

            );

        }


        activeSessionId = session.session_id;

        currentSession = session;


        persistSessionId(activeSessionId);

        updateSessionIndicator();


        return currentSession;

    }


    function clearActiveSession() {

        activeSessionId = null;

        currentSession = null;


        removeStoredSessionId();

        updateSessionIndicator();

    }


    async function restoreSession() {

        const requestedSessionId =

            getActiveSessionId();


        if (!requestedSessionId) {

            updateSessionIndicator();

            return null;

        }


        try {

            const session = await NavAPI.getSession(

                requestedSessionId

            );


            /* Avoid restoring an older session if
               the active session changed while
               the request was running. */

            if (

                activeSessionId !== requestedSessionId

            ) {

                return currentSession;

            }


            return setActiveSession(session);


        } catch (error) {

            if (

                activeSessionId === requestedSessionId &&

                (

                    error.code === "SESSION_NOT_FOUND" ||

                    error.code === "INVALID_IDENTIFIER"

                )

            ) {

                clearActiveSession();

                return null;

            }


            throw error;

        }

    }


    /* ======================================================
       05. Session indicator
       ====================================================== */

    function updateSessionIndicator() {

        const indicator = byId(

            "session-indicator"

        );


        const label = byId(

            "active-session-label"

        );


        if (!indicator || !label) {

            return;

        }


        if (!activeSessionId) {

            indicator.dataset.status = "inactive";

            label.textContent = "No active session";

            label.removeAttribute("title");

            return;

        }


        const shortId =

            activeSessionId.substring(0, 8);


        const sceneId =

            currentSession && currentSession.scene

                ? currentSession.scene.id

                : null;


        indicator.dataset.status =

            currentSession

                ? "active"

                : "inactive";


        label.textContent =

            sceneId

                ? `${sceneId} · ${shortId}`

                : shortId;


        label.title = activeSessionId;

    }


    /* ======================================================
       06. API connection status
       ====================================================== */

    function updateApiStatus(
        status,
        message
    ) {

        const indicator = byId(

            "api-status"

        );


        if (indicator) {

            indicator.dataset.status = status;

        }


        setText(

            "api-status-text",

            message

        );

    }


    async function checkConnection() {

        updateApiStatus(

            "checking",

            "Checking API..."

        );


        try {

            const health = await NavAPI.health();


            if (

                health &&

                health.status === "ok"

            ) {

                updateApiStatus(

                    "connected",

                    "API connected"

                );


                return true;

            }


            updateApiStatus(

                "offline",

                "API unavailable"

            );


            return false;


        } catch (error) {

            updateApiStatus(

                "offline",

                "API disconnected"

            );


            return false;

        }

    }


    /* ======================================================
       07. Global notifications
       ====================================================== */

    function notify(
        type,
        title,
        message
    ) {

        const notice = byId(

            "app-notice"

        );


        if (!notice) {

            return;

        }


        const supportedTypes = [

            "success",

            "error",

            "warning",

            "info"

        ];


        const noticeType =

            supportedTypes.includes(type)

                ? type

                : "info";


        notice.dataset.type = noticeType;


        setText(

            "notice-title",

            title || "Navion"

        );


        setText(

            "notice-message",

            message || ""

        );


        notice.hidden = false;


        if (notificationTimer !== null) {

            window.clearTimeout(

                notificationTimer

            );

        }


        notificationTimer = window.setTimeout(

            dismissNotification,

            noticeType === "error" ? 8000 : 4500

        );

    }


    function dismissNotification() {

        setHidden(

            "app-notice",

            true

        );


        if (notificationTimer !== null) {

            window.clearTimeout(

                notificationTimer

            );


            notificationTimer = null;

        }

    }


    
    /* ======================================================
       09. Result status representations
       ====================================================== */

    const STATUS_METADATA = Object.freeze({

        ok: {

            label: "Success",

            className: "status-success"

        },

        valid: {

            label: "Valid",

            className: "status-success"

        },

        success: {

            label: "Success",

            className: "status-success"

        },

        partial: {

            label: "Partial",

            className: "status-warning"

        },

        infeasible: {

            label: "Infeasible",

            className: "status-danger"

        },

        not_found: {

            label: "Not Found",

            className: "status-warning"

        },

        rejected: {

            label: "Rejected",

            className: "status-danger"

        },

        error: {

            label: "Error",

            className: "status-danger"

        },

        invalid: {

            label: "Invalid",

            className: "status-danger"

        },

        running: {

            label: "Running",

            className: "status-info"

        },

        ready: {

            label: "Ready",

            className: "status-neutral"

        },

        info: {

            label: "Information",

            className: "status-info"

        },

        warning: {

            label: "Warning",

            className: "status-warning"

        },

        neutral: {

            label: "Pending",

            className: "status-neutral"

        }

    });


    function getStatusMeta(status) {

        const statusKey = String(

            status || "neutral"

        ).toLowerCase();


        return STATUS_METADATA[statusKey] ||

            STATUS_METADATA.neutral;

    }


    function setBadge(
        target,
        status,
        label = null
    ) {

        const element = resolveElement(target);


        if (!element) {

            return;

        }


        const metadata = getStatusMeta(status);


        Array.from(element.classList).forEach(

            function (className) {

                if (

                    className.startsWith("status-") &&

                    className !== "status-badge"

                ) {

                    element.classList.remove(

                        className

                    );

                }

            }

        );


        element.classList.add(

            "status-badge",

            metadata.className

        );


        element.textContent =

            label !== null

                ? String(label)

                : metadata.label;

    }


    /* ======================================================
       10. Number and date formatting
       ====================================================== */

    function formatNumber(
        value,
        decimals = 3
    ) {

        if (!Number.isFinite(value)) {

            return "—";

        }


        return Number(

            value.toFixed(decimals)

        ).toString();

    }


    function formatMeters(
        value,
        decimals = 3
    ) {

        if (!Number.isFinite(value)) {

            return "—";

        }


        return `${formatNumber(value, decimals)} m`;

    }


    function formatDuration(seconds) {

        if (

            !Number.isFinite(seconds) ||

            seconds < 0

        ) {

            return "—";

        }


        if (seconds < 1) {

            return `${Math.round(seconds * 1000)} ms`;

        }


        if (seconds < 60) {

            return `${formatNumber(seconds, 2)} s`;

        }


        const totalSeconds =

            Math.floor(seconds);


        const minutes =

            Math.floor(totalSeconds / 60);


        const remainingSeconds =

            totalSeconds % 60;


        return `${minutes}m ${remainingSeconds}s`;

    }


    function formatDateTime(value) {

        if (!value) {

            return "—";

        }


        const date = new Date(value);


        if (Number.isNaN(date.getTime())) {

            return "—";

        }


        return date.toLocaleString();

    }


    function formatCoordinates(point) {

        if (

            !Array.isArray(point) ||

            point.length !== 3 ||

            !point.every(Number.isFinite)

        ) {

            return "—";

        }


        return `(${point.map(function (coordinate) {

            return formatNumber(coordinate);

        }).join(", ")})`;

    }


    /* ======================================================
       11. JSON download utility
       ====================================================== */

    function downloadJSON(
        data,
        filename = "navagent_result.json"
    ) {

        const safeFilename =

            String(filename)

                .replace(/[^a-zA-Z0-9._-]/g, "_") ||

            "navagent_result.json";


        const content =

            JSON.stringify(data, null, 2) + "\n";


        const blob = new Blob(

            [content],

            {

                type: "application/json;charset=utf-8"

            }

        );


        const url = URL.createObjectURL(blob);


        const link = document.createElement("a");


        link.href = url;

        link.download = safeFilename;


        document.body.appendChild(link);


        link.click();

        link.remove();


        window.setTimeout(

            function () {

                URL.revokeObjectURL(url);

            },

            1000

        );

    }


    /* ======================================================
       12. Clipboard utility
       ====================================================== */

    async function copyText(value) {

        const text = String(value);


        if (

            navigator.clipboard &&

            typeof navigator.clipboard.writeText === "function"

        ) {

            try {

                await navigator.clipboard.writeText(text);

                return true;

            } catch (error) {

                /* Try the local browser fallback. */

            }

        }


        const previousFocus = document.activeElement;

        const textarea = document.createElement(

            "textarea"

        );


        textarea.value = text;

        textarea.className = "sr-only";

        textarea.setAttribute("readonly", "");


        document.body.appendChild(textarea);


        try {

            textarea.focus();

            textarea.select();


            const copied = document.execCommand(

                "copy"

            );


            if (!copied) {

                throw new Error(

                    "Clipboard access is unavailable."

                );

            }


            return true;


        } finally {

            textarea.remove();


            if (

                previousFocus &&

                typeof previousFocus.focus === "function"

            ) {

                previousFocus.focus();

            }

        }

    }


    /* ======================================================
       13. Historical execution navigation
       ====================================================== */

    function getRequestedRunId() {

        const searchParams = new URLSearchParams(

            window.location.search

        );


        const runId = searchParams.get(

            "run_id"

        );


        return runId && IDENTIFIER_PATTERN.test(runId)

            ? runId

            : null;

    }


    function buildRunUrl(
        page,
        runId
    ) {

        const allowedPages = [

            "/execution",

            "/analysis"

        ];


        if (!allowedPages.includes(page)) {

            throw new Error(

                "Unsupported execution page."

            );

        }


        if (

            typeof runId !== "string" ||

            !IDENTIFIER_PATTERN.test(runId)

        ) {

            return page;

        }


        return (

            page +

            "?run_id=" +

            encodeURIComponent(runId)

        );

    }


    /* ======================================================
       14. Application initialization
       ====================================================== */

    async function initialize() {

        updateSessionIndicator();


        const closeNoticeButton = byId(

            "notice-close"

        );


        if (closeNoticeButton) {

            closeNoticeButton.addEventListener(

                "click",

                dismissNotification

            );

        }


        /* The connectivity check does not block
           initialization of the active session. */

        checkConnection();


        try {

            return await restoreSession();

        } catch (error) {

            notify(

                "error",

                "Session unavailable",

                error.message ||

                    "Unable to restore the navigation session."

            );


            return null;

        }

    }


    /* ======================================================
       15. Shared public application interface
       ====================================================== */

    const ready = initialize();


    window.NavApp = Object.freeze({

        ready: ready,

        byId: byId,

        setText: setText,

        renderStructuredExplanation: renderStructuredExplanation,

        setHidden: setHidden,

        setDisabled: setDisabled,

        getActiveSessionId: getActiveSessionId,

        getCurrentSession: getCurrentSession,

        setActiveSession: setActiveSession,

        clearActiveSession: clearActiveSession,

        restoreSession: restoreSession,

        checkConnection: checkConnection,

        notify: notify,

        dismissNotification: dismissNotification,

        getStatusMeta: getStatusMeta,

        setBadge: setBadge,

        formatNumber: formatNumber,

        formatMeters: formatMeters,

        formatDuration: formatDuration,

        formatDateTime: formatDateTime,

        formatCoordinates: formatCoordinates,

        downloadJSON: downloadJSON,

        copyText: copyText,

        getRequestedRunId: getRequestedRunId,

        buildRunUrl: buildRunUrl

    });

})();