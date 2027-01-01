/* ==========================================================
   NavAgent - Frontend API communication
   ========================================================== */

(function () {

    "use strict";


    /* ======================================================
       01. API configuration
       ====================================================== */

    const API_BASE_URL = "/api";

    const HEALTH_TIMEOUT = 8000;


    /* ======================================================
       02. Custom API error
       ====================================================== */

    class NavigationApiError extends Error {

        constructor(
            message,
            code = "API_ERROR",
            status = 0
        ) {

            super(message);

            this.name = "NavigationApiError";

            this.code = code;

            this.status = status;

        }

    }


    /* ======================================================
       03. Centralized HTTP request function
       ====================================================== */

    async function requestJSON(
        endpoint,
        options = {}
    ) {

        const {

            method = "GET",

            body = undefined,

            timeout = 0

        } = options;


        const headers = {

            "Accept": "application/json"

        };


        const requestOptions = {

            method: method,

            headers: headers,

            credentials: "same-origin",

            mode: "same-origin",

            cache: "no-store"

        };


        /* --------------------------------------------------
           Prepare JSON request body
           -------------------------------------------------- */

        if (body !== undefined) {

            headers["Content-Type"] =
                "application/json";

            requestOptions.body =
                JSON.stringify(body);

        }


        /* --------------------------------------------------
           Optional request timeout
           -------------------------------------------------- */

        let controller = null;

        let timeoutId = null;


        if (timeout > 0) {

            controller = new AbortController();

            requestOptions.signal =
                controller.signal;

            timeoutId = window.setTimeout(

                function () {

                    controller.abort();

                },

                timeout

            );

        }


        try {

            /* ----------------------------------------------
               Execute HTTP request
               ---------------------------------------------- */

            const response = await fetch(

                API_BASE_URL + endpoint,

                requestOptions

            );


            /* ----------------------------------------------
               Parse response safely
               ---------------------------------------------- */

            const responseText = await response.text();

            let payload;


            try {

                payload = JSON.parse(responseText);

            } catch (error) {

                throw new NavigationApiError(

                    "The server returned an invalid JSON response.",

                    "INVALID_API_RESPONSE",

                    response.status

                );

            }


            if (

                payload === null ||

                typeof payload !== "object" ||

                Array.isArray(payload)

            ) {

                throw new NavigationApiError(

                    "The server returned an unexpected response format.",

                    "INVALID_API_RESPONSE",

                    response.status

                );

            }


            /* ----------------------------------------------
               Handle HTTP and application errors
               ---------------------------------------------- */

            if (

                !response.ok ||

                payload.success !== true

            ) {

                const errorData =

                    payload.error &&

                    typeof payload.error === "object"

                        ? payload.error

                        : {};


                throw new NavigationApiError(

                    errorData.message ||

                        "The API request could not be completed.",

                    errorData.code ||

                        `HTTP_${response.status}`,

                    response.status

                );

            }


            /* ----------------------------------------------
               Validate successful response envelope
               ---------------------------------------------- */

            if (

                !Object.prototype.hasOwnProperty.call(

                    payload,

                    "data"

                )

            ) {

                throw new NavigationApiError(

                    "The API response does not contain its expected data.",

                    "MISSING_RESPONSE_DATA",

                    response.status

                );

            }


            return payload.data;


        } catch (error) {

            /* ----------------------------------------------
               Preserve structured API errors
               ---------------------------------------------- */

            if (error instanceof NavigationApiError) {

                throw error;

            }


            /* ----------------------------------------------
               Handle request timeout
               ---------------------------------------------- */

            if (error.name === "AbortError") {

                throw new NavigationApiError(

                    "The request timed out.",

                    "REQUEST_TIMEOUT",

                    0

                );

            }


            /* ----------------------------------------------
               Handle network errors
               ---------------------------------------------- */

            if (error instanceof TypeError) {

                throw new NavigationApiError(

                    "Could not connect to the Navion server. " +

                    "Make sure the Flask application is running.",

                    "CONNECTION_FAILURE",

                    0

                );

            }


            throw new NavigationApiError(

                "An unexpected API communication error occurred.",

                "UNEXPECTED_API_ERROR",

                0

            );


        } finally {

            if (timeoutId !== null) {

                window.clearTimeout(timeoutId);

            }

        }

    }


    /* ======================================================
       04. URL identifier handling
       ====================================================== */

    function encodeIdentifier(
        identifier
    ) {

        if (

            typeof identifier !== "string" ||

            identifier.trim() === ""

        ) {

            throw new NavigationApiError(

                "A valid resource identifier is required.",

                "INVALID_IDENTIFIER",

                400

            );

        }


        return encodeURIComponent(identifier);

    }


    /* ======================================================
       05. Health endpoint
       ====================================================== */

    function health() {

        return requestJSON(

            "/health",

            {

                timeout: HEALTH_TIMEOUT

            }

        );

    }


    /* ======================================================
       06. Dataset endpoints
       ====================================================== */

    function listDatasets() {

        return requestJSON(

            "/datasets"

        );

    }


    function getDataset(
        datasetId
    ) {

        return requestJSON(

            `/datasets/${encodeIdentifier(datasetId)}`

        );

    }


    /* ======================================================
       07. Custom scene validation
       ====================================================== */

    function validateScene(
        scene
    ) {

        return requestJSON(

            "/scenes/validate",

            {

                method: "POST",

                body: {

                    scene: scene

                }

            }

        );

    }


    /* ======================================================
       08. Session creation
       ====================================================== */

    function createSession(
        payload
    ) {

        return requestJSON(

            "/sessions",

            {

                method: "POST",

                body: payload

            }

        );

    }


    /* ======================================================
       09. Session retrieval
       ====================================================== */

    function getSession(
        sessionId
    ) {

        const encodedSessionId =

            encodeIdentifier(sessionId);


        return requestJSON(

            `/sessions/${encodedSessionId}`

        );

    }


    /* ======================================================
       10. Navigation agent execution
       ====================================================== */

    function execute(
        sessionId,
        instruction
    ) {

        const encodedSessionId =

            encodeIdentifier(sessionId);


        return requestJSON(

            `/sessions/${encodedSessionId}/runs`,

            {

                method: "POST",

                body: {

                    request: instruction

                }

            }

        );

    }


    /* ======================================================
       11. Execution record retrieval
       ====================================================== */

    function getRun(
        sessionId,
        runId
    ) {

        const encodedSessionId =

            encodeIdentifier(sessionId);


        const encodedRunId =

            encodeIdentifier(runId);


        return requestJSON(

            `/sessions/${encodedSessionId}` +

            `/runs/${encodedRunId}`

        );

    }


    /* ======================================================
       12. Public API interface
       ====================================================== */

    window.NavAPI = Object.freeze({

        health: health,

        listDatasets: listDatasets,

        getDataset: getDataset,

        validateScene: validateScene,

        createSession: createSession,

        getSession: getSession,

        execute: execute,

        getRun: getRun,

        NavigationApiError: NavigationApiError

    });

})();