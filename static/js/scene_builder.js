/* ==========================================================
   NavAgent - Custom Scene Builder controller
   ========================================================== */

(function () {

    "use strict";

    const App = window.NavApp;
    const API = window.NavAPI;

    const root = App.byId("scene-builder");

    if (!root) {
        return;
    }

    const configuredMaxObstacles = Number(
        root.dataset.maxObstacles
    );

    if (
        !Number.isSafeInteger(configuredMaxObstacles) ||
        configuredMaxObstacles < 1
    ) {
        console.error(
            "Invalid Scene Builder obstacle-limit configuration."
        );

        App.setDisabled(
            "add-obstacle-button",
            true
        );

        return;
    }

    const MAX_OBSTACLES = configuredMaxObstacles;

    const MAX_IMPORT_BYTES = 256 * 1024;

    const AXES = ["x", "y", "z"];

    const state = {
        validatedScene: null,
        busy: null
    };

    const visualizer = new NavVisualizer(
        "builder-canvas"
    );

    const form = App.byId(
        "scene-builder-form"
    );

    const obstacleList = App.byId(
        "obstacle-editor-list"
    );


    /* ======================================================
       01. Error handling
       ====================================================== */

    function showError(message) {

        App.setText(
            "builder-error",
            message
        );

        App.setHidden(
            "builder-error",
            false
        );

    }


    function clearError() {

        App.setHidden(
            "builder-error",
            true
        );

        App.setText(
            "builder-error",
            ""
        );

    }


    /* ======================================================
       02. Obstacle collection
       ====================================================== */

    function getObstacleCards() {

        return Array.from(
            obstacleList.querySelectorAll(
                ".obstacle-card"
            )
        );

    }


    function updateObstacleCount() {

        const cards = getObstacleCards();

        App.setText(
            "builder-obstacle-count",
            `${cards.length} / ${MAX_OBSTACLES} obstacles`
        );

        App.setHidden(
            "obstacle-empty-state",
            cards.length !== 0
        );

        App.setDisabled(
            "add-obstacle-button",
            state.busy !== null ||
            cards.length >= MAX_OBSTACLES
        );

        cards.forEach(function (card, index) {

            const title = card.querySelector(
                ".obstacle-card-title"
            );

            if (title) {
                title.textContent = `Obstacle ${index + 1}`;
            }

        });

    }


    /* ======================================================
       03. Control states
       ====================================================== */

    function updateControls() {

        const busy = state.busy !== null;

        form.querySelectorAll(
            "input, select, button"
        ).forEach(function (element) {

            element.disabled = busy;

        });

        App.setDisabled(
            "import-scene-button",
            busy
        );

        App.setDisabled(
            "scene-import-input",
            busy
        );

        App.setDisabled(
            "export-scene-button",
            busy || state.validatedScene === null
        );

        App.setDisabled(
            "copy-scene-json-button",
            busy || state.validatedScene === null
        );

        App.setDisabled(
            "use-scene-button",
            busy || state.validatedScene === null
        );

        App.setText(
            "validate-scene-button",
            state.busy === "validate"
                ? "Validating..."
                : "Validate Scene"
        );

        App.setText(
            "use-scene-button",
            state.busy === "create_session"
                ? "Creating Session..."
                : "Use Environment"
        );

        updateObstacleCount();

    }


    function setBusy(mode) {

        state.busy = mode;

        updateControls();

    }


    /* ======================================================
       04. Scene validation invalidation
       ====================================================== */

    function invalidateValidation() {

        state.validatedScene = null;

        App.setBadge(
            "builder-validation-status",
            "neutral",
            "Not validated"
        );

        App.setText(
            "builder-validation-message",
            "Validate the current environment before starting a navigation session."
        );

        App.setHidden(
            "builder-validation-summary",
            true
        );

        App.setText(
            "builder-json-output",
            ""
        );

        App.setText(
            "scene-json-output",
            "Validate an environment to generate its JSON representation."
        );

        App.setText(
            "builder-preview-label",
            "Awaiting scene validation"
        );

        App.setHidden(
            "builder-preview-empty",
            false
        );

        visualizer.setScene(null);

        updateControls();

    }


    /* ======================================================
       05. Numeric input handling
       ====================================================== */

    function readNumber(
        input,
        fieldName
    ) {

        if (!input) {

            throw new Error(
                `Missing input: ${fieldName}.`
            );

        }

        if (input.value.trim() === "") {

            throw new Error(
                `${fieldName} is required.`
            );

        }

        const value = Number(input.value);

        if (!Number.isFinite(value)) {

            throw new Error(
                `${fieldName} must be a finite number.`
            );

        }

        return value;

    }


    function readCoordinates(
        prefix,
        label
    ) {

        return AXES.map(function (axis) {

            return readNumber(

                App.byId(`${prefix}-${axis}`),

                `${label} ${axis.toUpperCase()}`

            );

        });

    }


    function writeCoordinates(
        prefix,
        values
    ) {

        AXES.forEach(function (axis, index) {

            App.byId(
                `${prefix}-${axis}`
            ).value = values[index];

        });

    }


    /* ======================================================
       06. Obstacle identifier generation
       ====================================================== */

    function getNextObstacleId() {

        const identifiers = new Set(

            getObstacleCards().map(function (card) {

                return card.querySelector(
                    '[data-obstacle-field="id"]'
                ).value.trim();

            })

        );

        let number = 1;

        while (identifiers.has(`O${number}`)) {
            number++;
        }

        return `O${number}`;

    }


    /* ======================================================
       07. Default obstacle coordinates
       ====================================================== */

    function getDefaultObstacle() {

        let minimum = [0, 0, 0];
        let maximum = [10, 10, 10];

        try {

            minimum = readCoordinates(
                "bounds-min",
                "Minimum boundary"
            );

            maximum = readCoordinates(
                "bounds-max",
                "Maximum boundary"
            );

            const validBounds = minimum.every(
                (value, axis) =>
                    value <= maximum[axis]
            );

            if (!validBounds) {

                minimum = [0, 0, 0];
                maximum = [10, 10, 10];

            }

        } catch (error) {

            minimum = [0, 0, 0];
            maximum = [10, 10, 10];

        }

        const lower = minimum.map(
            (value, axis) =>
                value + (maximum[axis] - value) * 0.35
        );

        const upper = minimum.map(
            (value, axis) =>
                value + (maximum[axis] - value) * 0.65
        );

        lower[2] = minimum[2];

        return {

            id: getNextObstacleId(),

            min: lower.map(
                value => Number(value.toFixed(3))
            ),

            max: upper.map(
                value => Number(value.toFixed(3))
            )

        };

    }


    /* ======================================================
       08. Dynamic obstacle card creation
       ====================================================== */

    function createObstacleCard(obstacle) {

        const template = App.byId(
            "obstacle-card-template"
        );

        const card = template.content
            .firstElementChild
            .cloneNode(true);

        card.querySelector(
            '[data-obstacle-field="id"]'
        ).value = obstacle.id;

        ["min", "max"].forEach(function (boundary) {

            AXES.forEach(function (axis, index) {

                const input = card.querySelector(
                    `[data-obstacle-field="${boundary}-${axis}"]`
                );

                input.value = obstacle[boundary][index];

            });

        });

        const removeButton = card.querySelector(
            ".remove-obstacle-button"
        );

        removeButton.addEventListener(
            "click",
            function () {

                if (state.busy) {
                    return;
                }

                card.remove();

                clearError();

                invalidateValidation();

                updateObstacleCount();

            }
        );

        obstacleList.appendChild(card);

        return card;

    }


    function addObstacle() {

        if (state.busy) {
            return;
        }

        if (getObstacleCards().length >= MAX_OBSTACLES) {

            App.notify(
                "warning",
                "Obstacle limit reached",
                `A custom scene supports a maximum of ${MAX_OBSTACLES} obstacles.`
            );

            return;

        }

        clearError();

        createObstacleCard(
            getDefaultObstacle()
        );

        invalidateValidation();

        updateObstacleCount();

    }


    /* ======================================================
       09. Obstacle serialization
       ====================================================== */

    function readObstacles() {

        return getObstacleCards().map(
            function (card, index) {

                const identifier = card.querySelector(
                    '[data-obstacle-field="id"]'
                ).value.trim();

                if (!identifier) {

                    throw new Error(
                        `Obstacle ${index + 1} requires an identifier.`
                    );

                }

                const readBoundary = function (boundary) {

                    return AXES.map(function (axis) {

                        const input = card.querySelector(
                            `[data-obstacle-field="${boundary}-${axis}"]`
                        );

                        return readNumber(
                            input,
                            `${identifier} ${boundary} ${axis.toUpperCase()}`
                        );

                    });

                };

                return {

                    id: identifier,

                    min: readBoundary("min"),

                    max: readBoundary("max")

                };

            }
        );

    }


    /* ======================================================
       10. Complete scene serialization
       ====================================================== */

    function collectScene() {

        const identifier = App.byId(
            "builder-scene-id"
        ).value.trim();

        if (!identifier) {

            throw new Error(
                "Scene identifier is required."
            );

        }

        return {

            id: identifier,

            bounds: {

                min: readCoordinates(
                    "bounds-min",
                    "Minimum boundary"
                ),

                max: readCoordinates(
                    "bounds-max",
                    "Maximum boundary"
                )

            },

            start: readCoordinates(
                "start",
                "Start coordinate"
            ),

            goal: readCoordinates(
                "goal",
                "Goal coordinate"
            ),

            max_altitude: readNumber(
                App.byId("builder-max-altitude"),
                "Maximum altitude"
            ),

            max_distance: readNumber(
                App.byId("builder-max-distance"),
                "Maximum route distance"
            ),

            clearance: readNumber(
                App.byId("builder-clearance"),
                "Minimum obstacle clearance"
            ),

            obstacles: readObstacles(),

            preference: App.byId(
                "builder-preference"
            ).value

        };

    }


    /* ======================================================
       11. Populate form from imported scene
       ====================================================== */

    function populateForm(scene) {

        App.byId(
            "builder-scene-id"
        ).value = scene.id;

        writeCoordinates(
            "bounds-min",
            scene.bounds.min
        );

        writeCoordinates(
            "bounds-max",
            scene.bounds.max
        );

        writeCoordinates(
            "start",
            scene.start
        );

        writeCoordinates(
            "goal",
            scene.goal
        );

        App.byId(
            "builder-max-altitude"
        ).value = scene.max_altitude;

        App.byId(
            "builder-max-distance"
        ).value = scene.max_distance;

        App.byId(
            "builder-clearance"
        ).value = scene.clearance;

        App.byId(
            "builder-preference"
        ).value = scene.preference;

        obstacleList.replaceChildren();

        scene.obstacles.forEach(function (obstacle) {

            createObstacleCard(obstacle);

        });

        updateObstacleCount();

    }


    /* ======================================================
       12. Display validated scene
       ====================================================== */

    function displayValidatedScene(scene) {

        state.validatedScene = scene;

        App.setBadge(
            "builder-validation-status",
            "success",
            "Valid Structure"
        );

        App.setText(
            "builder-validation-message",
            "The environment passed structural validation and is ready for a navigation request."
        );

        App.setText(
            "validated-scene-id",
            scene.id
        );

        App.setText(
            "validated-obstacle-count",
            scene.obstacles.length
        );

        App.setText(
            "validated-preference",
            scene.preference === "clearance"
                ? "Maximum clearance"
                : "Shortest distance"
        );

        App.setHidden(
            "builder-validation-summary",
            false
        );

        App.setText(
            "scene-json-output",
            JSON.stringify(scene, null, 2)
        );

        App.setText(
            "builder-preview-label",
            `${scene.id} · ${scene.obstacles.length} obstacles`
        );

        App.setHidden(
            "builder-preview-empty",
            true
        );

        visualizer.setScene(scene);

        visualizer.resetView();

        updateControls();

    }


    /* ======================================================
       13. Validate current environment
       ====================================================== */

    async function validateCurrentScene(event) {

        event.preventDefault();

        if (state.busy) {
            return;
        }

        clearError();

        let scene;

        try {

            scene = collectScene();

        } catch (error) {

            showError(error.message);

            return;

        }

        invalidateValidation();

        setBusy("validate");

        App.setBadge(
            "builder-validation-status",
            "running",
            "Validating"
        );

        App.setText(
            "builder-validation-message",
            "Checking scene structure and navigation constraints."
        );

        try {

            const response = await API.validateScene(
                scene
            );

            if (!response.valid || !response.scene) {

                throw new Error(
                    "The backend did not return a validated scene."
                );

            }

            displayValidatedScene(
                response.scene
            );

            App.notify(
                "success",
                "Scene validated",
                "Your custom environment is ready."
            );

        } catch (error) {

            App.setBadge(
                "builder-validation-status",
                "invalid",
                "Validation Failed"
            );

            App.setText(
                "builder-validation-message",
                error.message
            );

            showError(error.message);

            App.notify(
                "error",
                "Scene validation failed",
                error.message
            );

        } finally {

            setBusy(null);

        }

    }


    /* ======================================================
       14. JSON import
       ====================================================== */

    async function importScene(event) {

        const input = event.target;

        const file = input.files
            ? input.files[0]
            : null;

        input.value = "";

        if (!file || state.busy) {
            return;
        }

        clearError();

        if (file.size > MAX_IMPORT_BYTES) {

            showError(
                "Scene JSON must not exceed 256 KB."
            );

            return;

        }

        setBusy("import");

        try {

            const content = await file.text();

            let scene;

            try {

                scene = JSON.parse(content);

            } catch (parseError) {

                throw new Error(
                    "The selected file does not contain valid JSON."
                );

            }

            if (

                !scene ||

                typeof scene !== "object" ||

                Array.isArray(scene)

            ) {

                throw new Error(
                    "The JSON file must contain a scene object."
                );

            }

            /* Validate before changing the current form. */

            const response = await API.validateScene(
                scene
            );

            if (!response.valid || !response.scene) {

                throw new Error(
                    "The imported environment could not be validated."
                );

            }

            populateForm(response.scene);

            displayValidatedScene(response.scene);

            App.notify(
                "success",
                "Scene imported",
                `Loaded environment ${response.scene.id}.`
            );

        } catch (error) {

            showError(error.message);

            App.notify(
                "error",
                "Import failed",
                error.message
            );

        } finally {

            setBusy(null);

        }

    }



    async function loadDemoSample() {

        const sample = new URLSearchParams(
            window.location.search
        ).get("sample");

        if (!sample) {
            return;
        }

        const sampleFiles = Object.freeze({

            case_a: "case_a.json",

            case_b: "case_b.json",

            case_c: "case_c.json",

            staggered_warehouse_10_racks:
                "staggered_warehouse_10_racks.json"

        });

        if (
            !Object.prototype.hasOwnProperty.call(
                sampleFiles,
                sample
            )
        ) {
            showError("Invalid demo environment.");
            return;
        }

        clearError();

        setBusy("import");

        try {

            const response = await fetch(
                "/static/demo/scenes/" + sampleFiles[sample],
                {
                    cache: "no-cache",
                    redirect: "error"
                }
            );

            if (!response.ok) {
                throw new Error(
                    "Unable to load demo environment."
                );
            }

            const file = await response.blob();

            if (file.size > MAX_IMPORT_BYTES) {
                throw new Error(
                    "Scene JSON must not exceed 256 KB."
                );
            }

            const scene = JSON.parse(
                await file.text()
            );

            if (
                !scene ||
                typeof scene !== "object" ||
                Array.isArray(scene)
            ) {
                throw new Error("Invalid scene JSON.");
            }

            const validation = await API.validateScene(
                scene
            );

            if (!validation.valid || !validation.scene) {
                throw new Error(
                    "Demo environment validation failed."
                );
            }

            populateForm(validation.scene);

            displayValidatedScene(validation.scene);

            App.notify(
                "success",
                "Demo environment loaded",
                `Loaded environment ${validation.scene.id}.`
            );

        } catch (error) {

            showError(error.message);

            App.notify(
                "error",
                "Demo import failed",
                error.message
            );

        } finally {

            setBusy(null);

        }

    }


    /* ======================================================
       15. JSON export
       ====================================================== */

    function exportScene() {

        if (state.busy || !state.validatedScene) {
            return;
        }

        App.downloadJSON(

            state.validatedScene,

            `scene_${state.validatedScene.id}.json`

        );

        App.notify(
            "success",
            "Scene export prepared",
            "The validated scene JSON has been sent to the browser download manager."
        );

    }


    /* ======================================================
       16. Copy scene JSON
       ====================================================== */

    async function copySceneJSON() {

        if (state.busy || !state.validatedScene) {
            return;
        }

        try {

            const content = JSON.stringify(
                state.validatedScene,
                null,
                2
            );

            await App.copyText(content);

            App.notify(
                "success",
                "JSON copied",
                "Validated scene JSON copied to clipboard."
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
       17. Create custom navigation session
       ====================================================== */

    async function useEnvironment() {

        if (state.busy || !state.validatedScene) {
            return;
        }

        clearError();

        setBusy("create_session");

        try {

            const session = await API.createSession({

                scene: state.validatedScene

            });

            App.setActiveSession(session);

            /* The Workspace will restore this session
               when the next page loads. */

            window.location.assign("/workspace");
            
        } catch (error) {

            showError(error.message);

            App.notify(
                "error",
                "Session creation failed",
                error.message
            );

            setBusy(null);

        }

    }


    /* ======================================================
       18. Reset scene form
       ====================================================== */

    function resetBuilder() {

        if (state.busy) {
            return;
        }

        form.reset();

        obstacleList.replaceChildren();

        App.byId(
            "scene-import-input"
        ).value = "";

        clearError();

        invalidateValidation();

        visualizer.resetView();

        updateObstacleCount();

        App.notify(
            "info",
            "Form reset",
            "The Scene Builder has been restored to its default configuration."
        );

    }


    /* ======================================================
       19. Track scene changes
       ====================================================== */

    function handleSceneChange() {

        if (state.busy) {
            return;
        }

        clearError();

        if (state.validatedScene !== null) {

            invalidateValidation();

        }

    }


    /* ======================================================
       20. Visualization controls
       ====================================================== */

    function initializeVisualizationControls() {

        const modeButtons = document.querySelectorAll(
            ".builder-view-mode"
        );

        modeButtons.forEach(function (button) {

            button.addEventListener(
                "click",
                function () {

                    visualizer.setView(
                        button.dataset.view
                    );

                    modeButtons.forEach(
                        function (otherButton) {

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

                        }
                    );

                }
            );

        });

        App.byId(
            "builder-zoom-in"
        ).addEventListener(
            "click",
            () => visualizer.zoomIn()
        );

        App.byId(
            "builder-zoom-out"
        ).addEventListener(
            "click",
            () => visualizer.zoomOut()
        );

        App.byId(
            "builder-reset-view"
        ).addEventListener(
            "click",
            () => visualizer.resetView()
        );

    }


    /* ======================================================
       21. Scene Builder initialization
       ====================================================== */

    async function initializeSceneBuilder() {

        setBusy("initialize");

        form.addEventListener(
            "submit",
            validateCurrentScene
        );

        form.addEventListener(
            "input",
            handleSceneChange
        );

        form.addEventListener(
            "change",
            handleSceneChange
        );

        App.byId(
            "add-obstacle-button"
        ).addEventListener(
            "click",
            addObstacle
        );

        App.byId(
            "clear-builder-button"
        ).addEventListener(
            "click",
            resetBuilder
        );

        App.byId(
            "import-scene-button"
        ).addEventListener(
            "click",
            function () {

                if (!state.busy) {

                    App.byId(
                        "scene-import-input"
                    ).click();

                }

            }
        );

        App.byId(
            "scene-import-input"
        ).addEventListener(
            "change",
            importScene
        );

        App.byId(
            "export-scene-button"
        ).addEventListener(
            "click",
            exportScene
        );

        App.byId(
            "copy-scene-json-button"
        ).addEventListener(
            "click",
            copySceneJSON
        );

        App.byId(
            "use-scene-button"
        ).addEventListener(
            "click",
            useEnvironment
        );

        initializeVisualizationControls();

        try {

            await App.ready;

        } finally {

            setBusy(null);

        }

        updateObstacleCount();

        await loadDemoSample();

    }


    initializeSceneBuilder();

})();