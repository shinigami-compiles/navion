/* ==========================================================
   NavAgent - Interactive 3D Canvas visualization engine
   ========================================================== */

(function () {

    "use strict";


    const COLORS = Object.freeze({

        background: "#0b0a11",

        grid: "#30263e",

        bounds: "#82718f",

        start: "#34d399",

        goal: "#f1f5f9",

        obstacle: "#f87171",

        obstacleFill: "rgba(248, 113, 113, 0.14)",

        recommended: "#34d399",

        alternativeA: "#60a5fa",

        alternativeB: "#a78bfa",

        altitude: "#f59e0b",

        label: "#b2a5c1"

    });


    const DEFAULT_YAW = Math.PI / 4;

    const DEFAULT_PITCH = Math.PI / 6;

    const MIN_ZOOM = 0.45;

    const MAX_ZOOM = 3.5;


    /* ======================================================
       01. Mathematical utilities
       ====================================================== */

    function clamp(value, minimum, maximum) {

        return Math.max(

            minimum,

            Math.min(maximum, value)

        );

    }


    function isPoint(point) {

        return (

            Array.isArray(point) &&

            point.length === 3 &&

            point.every(Number.isFinite)

        );

    }


    function boxVertices(minimum, maximum) {

        const [x1, y1, z1] = minimum;

        const [x2, y2, z2] = maximum;


        return [

            [x1, y1, z1],

            [x2, y1, z1],

            [x2, y2, z1],

            [x1, y2, z1],

            [x1, y1, z2],

            [x2, y1, z2],

            [x2, y2, z2],

            [x1, y2, z2]

        ];

    }


    function midpoint(first, second) {

        return first.map(function (value, index) {

            return value +

                (second[index] - value) / 2;

        });

    }


    /* ======================================================
       02. Visualization engine
       ====================================================== */

    class NavigationVisualizer {

        constructor(canvasTarget) {

            this.canvas =

                typeof canvasTarget === "string"

                    ? document.getElementById(canvasTarget)

                    : canvasTarget;


            if (!this.canvas) {

                throw new Error(

                    "Navigation visualization canvas was not found."

                );

            }


            this.context =

                this.canvas.getContext("2d");


            if (!this.context) {

                throw new Error(

                    "Canvas rendering is unavailable."

                );

            }


            this.scene = null;

            this.routes = [];

            this.recommendedRouteId = null;

            this.selectedRouteId = null;


            this.view = "isometric";

            this.yaw = DEFAULT_YAW;

            this.pitch = DEFAULT_PITCH;

            this.zoom = 1;


            this.width = 0;

            this.height = 0;

            this.pixelRatio = 1;


            this.pendingFrame = null;

            this.dragState = null;

            this.listeners = [];

            this.resizeObserver = null;


            this.projection = null;


            this.canvas.tabIndex = 0;


            this.initializeEvents();

            this.initializeResize();

            this.scheduleRender();

        }


        /* ==================================================
           03. Scene and route management
           ================================================== */

        setScene(
            scene,
            routes = [],
            recommendedRouteId = null
        ) {

            if (scene !== null) {

                if (

                    !scene.bounds ||

                    !isPoint(scene.bounds.min) ||

                    !isPoint(scene.bounds.max) ||

                    !isPoint(scene.start) ||

                    !isPoint(scene.goal) ||

                    !Array.isArray(scene.obstacles)

                ) {

                    throw new Error(

                        "Invalid scene supplied to the visualizer."

                    );

                }

            }


            this.scene = scene;

            this.selectedRouteId = null;


            this.setRoutes(

                routes,

                recommendedRouteId

            );

        }


        setRoutes(
            routes = [],
            recommendedRouteId = null
        ) {

            this.routes =

                Array.isArray(routes)

                    ? routes.filter(function (route) {

                        return (

                            route &&

                            Array.isArray(route.waypoints) &&

                            route.waypoints.length >= 2 &&

                            route.waypoints.every(isPoint)

                        );

                    })

                    : [];


            this.recommendedRouteId =

                recommendedRouteId;


            if (

                this.selectedRouteId !== null &&

                !this.routes.some(

                    route =>

                        route.id === this.selectedRouteId

                )

            ) {

                this.selectedRouteId = null;

            }


            this.scheduleRender();

        }


        setSelectedRoute(routeId) {

            this.selectedRouteId =

                routeId || null;


            this.scheduleRender();

        }


        static routeColor(
            route,
            recommendedRouteId
        ) {

            if (

                route.id === recommendedRouteId

            ) {

                return COLORS.recommended;

            }


            return route.rank === 3

                ? COLORS.alternativeB

                : COLORS.alternativeA;

        }


        /* ==================================================
           04. Camera controls
           ================================================== */

        setView(view) {

            if (

                view !== "isometric" &&

                view !== "top"

            ) {

                return;

            }


            this.view = view;

            this.scheduleRender();

        }


        zoomIn() {

            this.zoom = clamp(

                this.zoom * 1.15,

                MIN_ZOOM,

                MAX_ZOOM

            );


            this.scheduleRender();

        }


        zoomOut() {

            this.zoom = clamp(

                this.zoom / 1.15,

                MIN_ZOOM,

                MAX_ZOOM

            );


            this.scheduleRender();

        }


        resetView() {

            this.yaw = DEFAULT_YAW;

            this.pitch = DEFAULT_PITCH;

            this.zoom = 1;


            this.scheduleRender();

        }


        rotate(deltaX, deltaY) {

            if (this.view === "top") {

                return;

            }


            this.yaw =

                (this.yaw + deltaX * 0.008) %

                (Math.PI * 2);


            this.pitch = clamp(

                this.pitch + deltaY * 0.006,

                Math.PI / 15,

                Math.PI * 0.46

            );


            this.scheduleRender();

        }


        /* ==================================================
           05. Event registration
           ================================================== */

        listen(
            target,
            eventName,
            handler,
            options = undefined
        ) {

            target.addEventListener(

                eventName,

                handler,

                options

            );


            this.listeners.push({

                target: target,

                eventName: eventName,

                handler: handler,

                options: options

            });

        }


        initializeEvents() {

            /* Mouse and touch camera rotation */

            this.listen(

                this.canvas,

                "pointerdown",

                event => {

                    if (

                        event.button !== 0 ||

                        this.view === "top"

                    ) {

                        return;

                    }


                    this.dragState = {

                        pointerId: event.pointerId,

                        x: event.clientX,

                        y: event.clientY

                    };


                    this.canvas.setPointerCapture(

                        event.pointerId

                    );

                }

            );


            this.listen(

                this.canvas,

                "pointermove",

                event => {

                    if (

                        !this.dragState ||

                        this.dragState.pointerId !==

                            event.pointerId

                    ) {

                        return;

                    }


                    const deltaX =

                        event.clientX - this.dragState.x;


                    const deltaY =

                        event.clientY - this.dragState.y;


                    this.dragState.x = event.clientX;

                    this.dragState.y = event.clientY;


                    this.rotate(deltaX, deltaY);

                }

            );


            const stopDragging = event => {

                if (

                    this.dragState &&

                    this.dragState.pointerId ===

                        event.pointerId

                ) {

                    this.dragState = null;

                }

            };


            this.listen(

                this.canvas,

                "pointerup",

                stopDragging

            );


            this.listen(

                this.canvas,

                "pointercancel",

                stopDragging

            );


            this.listen(

                this.canvas,

                "lostpointercapture",

                stopDragging

            );


            /* Mouse wheel zoom */

            this.listen(

                this.canvas,

                "wheel",

                event => {

                    event.preventDefault();


                    let delta = event.deltaY;


                    if (event.deltaMode === 1) {

                        delta *= 16;

                    } else if (event.deltaMode === 2) {

                        delta *= this.height || 300;

                    }


                    this.zoom = clamp(

                        this.zoom *

                            Math.exp(-delta * 0.0012),

                        MIN_ZOOM,

                        MAX_ZOOM

                    );


                    this.scheduleRender();

                },

                { passive: false }

            );


            /* Keyboard camera controls */

            this.listen(

                this.canvas,

                "keydown",

                event => {

                    switch (event.key) {

                        case "ArrowLeft":

                            this.rotate(-20, 0);

                            break;


                        case "ArrowRight":

                            this.rotate(20, 0);

                            break;


                        case "ArrowUp":

                            this.rotate(0, -20);

                            break;


                        case "ArrowDown":

                            this.rotate(0, 20);

                            break;


                        case "+":

                        case "=":

                            this.zoomIn();

                            break;


                        case "-":

                            this.zoomOut();

                            break;


                        case "Home":

                            this.resetView();

                            break;


                        default:

                            return;

                    }


                    event.preventDefault();

                }

            );

        }


        /* ==================================================
           06. Responsive canvas resolution
           ================================================== */

        initializeResize() {

            if (

                typeof ResizeObserver !== "undefined"

            ) {

                this.resizeObserver =

                    new ResizeObserver(

                        () => this.scheduleRender()

                    );


                this.resizeObserver.observe(

                    this.canvas

                );

            } else {

                this.listen(

                    window,

                    "resize",

                    () => this.scheduleRender()

                );

            }

        }


        resizeCanvas() {

            const rectangle =

                this.canvas.getBoundingClientRect();


            const width =

                Math.round(rectangle.width);


            const height =

                Math.round(rectangle.height);


            if (width <= 0 || height <= 0) {

                return false;

            }


            /* Limit pixel density to reduce
               unnecessary rendering overhead. */

            const ratio = Math.min(

                window.devicePixelRatio || 1,

                1.5

            );


            const pixelWidth =

                Math.round(width * ratio);


            const pixelHeight =

                Math.round(height * ratio);


            if (

                this.canvas.width !== pixelWidth ||

                this.canvas.height !== pixelHeight

            ) {

                this.canvas.width = pixelWidth;

                this.canvas.height = pixelHeight;

            }


            this.width = width;

            this.height = height;

            this.pixelRatio = ratio;


            this.context.setTransform(

                ratio,

                0,

                0,

                ratio,

                0,

                0

            );


            return true;

        }


        /* ==================================================
           07. 3D orthographic projection
           ================================================== */

        rotatePoint(point, center) {

            const x = point[0] - center[0];

            const y = point[1] - center[1];

            const z = point[2] - center[2];


            if (this.view === "top") {

                return {

                    x: x,

                    y: -y,

                    depth: z

                };

            }


            const cosineYaw = Math.cos(this.yaw);

            const sineYaw = Math.sin(this.yaw);


            const rotatedX =

                x * cosineYaw -

                y * sineYaw;


            const rotatedY =

                x * sineYaw +

                y * cosineYaw;


            const cosinePitch =

                Math.cos(this.pitch);


            const sinePitch =

                Math.sin(this.pitch);


            return {

                x: rotatedX,

                y: -rotatedY * sinePitch -

                    z * cosinePitch,

                depth: -rotatedY * cosinePitch +

                    z * sinePitch

            };

        }


        prepareProjection() {

            const minimum = this.scene.bounds.min;

            const maximum = this.scene.bounds.max;


            const center = midpoint(

                minimum,

                maximum

            );


            const vertices = boxVertices(

                minimum,

                maximum

            );


            const transformed = vertices.map(

                point =>

                    this.rotatePoint(point, center)

            );


            const minX = Math.min(

                ...transformed.map(point => point.x)

            );


            const maxX = Math.max(

                ...transformed.map(point => point.x)

            );


            const minY = Math.min(

                ...transformed.map(point => point.y)

            );


            const maxY = Math.max(

                ...transformed.map(point => point.y)

            );


            if (

                ![

                    minX,

                    maxX,

                    minY,

                    maxY

                ].every(Number.isFinite)

            ) {

                return false;

            }


            const spanX = Math.max(

                maxX - minX,

                0.000001

            );


            const spanY = Math.max(

                maxY - minY,

                0.000001

            );


            // Use separate horizontal and vertical padding
            // to improve scene fitting on wide viewports.

            const horizontalPadding = Math.min(
                64,
                this.width * 0.08
            );

            const verticalPadding = Math.min(
                24,
                this.height * 0.06
            );

            const availableWidth = Math.max(
                this.width - horizontalPadding * 2,
                1
            );

            const availableHeight = Math.max(
                this.height - verticalPadding * 2,
                1
            );


            const scale = Math.min(

                availableWidth / spanX,

                availableHeight / spanY

            ) * this.zoom;


            if (

                !Number.isFinite(scale) ||

                scale <= 0

            ) {

                return false;

            }


            this.projection = {

                center: center,

                scale: scale,

                offsetX: this.width / 2 -

                    ((minX + maxX) / 2) * scale,

                offsetY: this.height / 2 -

                    ((minY + maxY) / 2) * scale

            };


            return true;

        }


        project(point) {

            const projected = this.rotatePoint(

                point,

                this.projection.center

            );


            return {

                x: projected.x *

                    this.projection.scale +

                    this.projection.offsetX,

                y: projected.y *

                    this.projection.scale +

                    this.projection.offsetY,

                depth: projected.depth

            };

        }


        /* ==================================================
           08. Basic drawing utilities
           ================================================== */

        drawLine(
            first,
            second,
            color,
            lineWidth = 1,
            dash = []
        ) {

            const context = this.context;


            const start = this.project(first);

            const end = this.project(second);


            if (

                ![

                    start.x,

                    start.y,

                    end.x,

                    end.y

                ].every(Number.isFinite)

            ) {

                return;

            }


            context.save();


            context.beginPath();

            context.strokeStyle = color;

            context.lineWidth = lineWidth;

            context.setLineDash(dash);

            context.moveTo(start.x, start.y);

            context.lineTo(end.x, end.y);

            context.stroke();


            context.restore();

        }


        drawPolygon(
            points,
            fillColor,
            strokeColor,
            lineWidth = 1,
            dash = []
        ) {

            if (!points.length) {

                return;

            }


            const projected = points.map(

                point => this.project(point)

            );


            if (

                !projected.every(point =>

                    Number.isFinite(point.x) &&

                    Number.isFinite(point.y)

                )

            ) {

                return;

            }


            const context = this.context;


            context.save();


            context.beginPath();

            context.moveTo(

                projected[0].x,

                projected[0].y

            );


            for (

                let index = 1;

                index < projected.length;

                index++

            ) {

                context.lineTo(

                    projected[index].x,

                    projected[index].y

                );

            }


            context.closePath();


            if (fillColor) {

                context.fillStyle = fillColor;

                context.fill();

            }


            if (strokeColor) {

                context.strokeStyle = strokeColor;

                context.lineWidth = lineWidth;

                context.setLineDash(dash);

                context.stroke();

            }


            context.restore();

        }


        drawLabel(
            point,
            text,
            color = COLORS.label,
            offsetX = 0,
            offsetY = -8
        ) {

            const position = this.project(point);

            // Skip invalid or off-screen label anchors.
            if (
                !Number.isFinite(position.x) ||
                !Number.isFinite(position.y) ||
                position.x < 0 ||
                position.x > this.width ||
                position.y < 0 ||
                position.y > this.height ||
                this.width < 24 ||
                this.height < 24
            ) {

                return;

            }

            const context = this.context;

            context.save();

            // Slightly larger labels for readability.
            context.font =
                '12px "Segoe UI", Arial, sans-serif';

            context.textBaseline = "middle";

            context.textAlign = "left";

            context.lineWidth = 3;

            context.strokeStyle = COLORS.background;

            context.fillStyle = color;

            const label = String(text);

            const maxWidth = this.width - 12;

            const labelWidth = Math.min(
                context.measureText(label).width,
                maxWidth
            );

            // Keep visible labels inside the canvas.
            const x = clamp(
                position.x + offsetX,
                6,
                this.width - 6 - labelWidth
            );

            const y = clamp(
                position.y + offsetY,
                10,
                this.height - 10
            );

            context.strokeText(
                label,
                x,
                y,
                maxWidth
            );

            context.fillText(
                label,
                x,
                y,
                maxWidth
            );

            context.restore();

        }


        /* ==================================================
           09. Environment floor grid
           ================================================== */

        drawGrid() {

            const minimum = this.scene.bounds.min;

            const maximum = this.scene.bounds.max;


            const divisions = 10;

            const z = minimum[2];


            for (

                let index = 0;

                index <= divisions;

                index++

            ) {

                const ratio = index / divisions;


                const x = minimum[0] +

                    (maximum[0] - minimum[0]) * ratio;


                const y = minimum[1] +

                    (maximum[1] - minimum[1]) * ratio;


                this.drawLine(

                    [x, minimum[1], z],

                    [x, maximum[1], z],

                    COLORS.grid,

                    0.7

                );


                this.drawLine(

                    [minimum[0], y, z],

                    [maximum[0], y, z],

                    COLORS.grid,

                    0.7

                );

            }

        }


        /* ==================================================
           10. Environment boundaries
           ================================================== */

        drawBounds() {

            const vertices = boxVertices(

                this.scene.bounds.min,

                this.scene.bounds.max

            );


            const bottomEdges = [

                [0, 1],

                [1, 2],

                [2, 3],

                [3, 0]

            ];


            const additionalEdges = [

                [4, 5],

                [5, 6],

                [6, 7],

                [7, 4],

                [0, 4],

                [1, 5],

                [2, 6],

                [3, 7]

            ];


            const edges =

                this.view === "top"

                    ? bottomEdges

                    : bottomEdges.concat(additionalEdges);


            edges.forEach(edge => {

                this.drawLine(

                    vertices[edge[0]],

                    vertices[edge[1]],

                    COLORS.bounds,

                    0.9

                );

            });

        }


        /* ==================================================
           11. Altitude limit plane
           ================================================== */

        drawAltitudeLimit() {

            if (this.view === "top") {

                return;

            }


            const minimum = this.scene.bounds.min;

            const maximum = this.scene.bounds.max;


            const altitude = this.scene.max_altitude;


            if (

                !Number.isFinite(altitude) ||

                altitude < minimum[2] ||

                altitude > maximum[2]

            ) {

                return;

            }


            const points = [

                [minimum[0], minimum[1], altitude],

                [maximum[0], minimum[1], altitude],

                [maximum[0], maximum[1], altitude],

                [minimum[0], maximum[1], altitude]

            ];


            this.drawPolygon(

                points,

                "rgba(245, 158, 11, 0.035)",

                COLORS.altitude,

                1,

                [5, 5]

            );


            this.drawLabel(

                points[2],

                `Altitude limit: ${altitude} m`,

                COLORS.altitude,

                5,

                -6

            );

        }


        /* ==================================================
           12. Obstacle faces
           ================================================== */

        drawObstacles() {

            const obstacles =

                this.scene.obstacles.filter(

                    obstacle =>

                        obstacle &&

                        isPoint(obstacle.min) &&

                        isPoint(obstacle.max)

                );


            const faceIndices = [

                [0, 1, 2, 3],

                [4, 5, 6, 7],

                [0, 1, 5, 4],

                [1, 2, 6, 5],

                [2, 3, 7, 6],

                [3, 0, 4, 7]

            ];


            const faces = [];


            obstacles.forEach(obstacle => {

                const vertices = boxVertices(

                    obstacle.min,

                    obstacle.max

                );


                const visibleFaces =

                    this.view === "top"

                        ? [[4, 5, 6, 7]]

                        : faceIndices;


                visibleFaces.forEach(indices => {

                    const points = indices.map(

                        index => vertices[index]

                    );


                    const depth = points.reduce(

                        (total, point) =>

                            total + this.project(point).depth,

                        0

                    ) / points.length;


                    if (Number.isFinite(depth)) {

                        faces.push({

                            points: points,

                            depth: depth

                        });

                    }

                });

            });


            /* Painter-style depth ordering.
               Farther faces are rendered first. */

            faces.sort(

                (first, second) =>

                    first.depth - second.depth

            );


            faces.forEach(face => {

                this.drawPolygon(

                    face.points,

                    COLORS.obstacleFill,

                    COLORS.obstacle,

                    0.9

                );

            });


            obstacles.forEach(obstacle => {

                const center = midpoint(

                    obstacle.min,

                    obstacle.max

                );


                center[2] = obstacle.max[2];


                this.drawLabel(

                    center,

                    obstacle.id,

                    COLORS.obstacle,

                    3,

                    -7

                );

            });

        }


        /* ==================================================
           13. Route rendering
           ================================================== */

        drawRoute(route) {

            const context = this.context;


            const color =

                NavigationVisualizer.routeColor(

                    route,

                    this.recommendedRouteId

                );


            const recommended =

                route.id === this.recommendedRouteId;


            const selected =

                route.id === this.selectedRouteId;


            const points = route.waypoints.map(

                point => this.project(point)

            );


            if (

                !points.every(point =>

                    Number.isFinite(point.x) &&

                    Number.isFinite(point.y)

                )

            ) {

                return;

            }


            context.save();


            context.globalAlpha =

                this.selectedRouteId && !selected

                    ? 0.35

                    : 1;


            context.lineJoin = "round";

            context.lineCap = "round";

            context.strokeStyle = color;


            context.lineWidth =

                selected

                    ? 4

                    : recommended

                        ? 3

                        : 2;


            context.setLineDash(

                recommended || selected

                    ? []

                    : [6, 4]

            );


            context.beginPath();


            context.moveTo(

                points[0].x,

                points[0].y

            );


            for (

                let index = 1;

                index < points.length;

                index++

            ) {

                context.lineTo(

                    points[index].x,

                    points[index].y

                );

            }


            context.stroke();

            context.setLineDash([]);


            /* Draw actual intermediate waypoints. */

            context.fillStyle = color;


            for (

                let index = 1;

                index < points.length - 1;

                index++

            ) {

                context.beginPath();


                context.arc(

                    points[index].x,

                    points[index].y,

                    selected ? 3.5 : 2.5,

                    0,

                    Math.PI * 2

                );


                context.fill();

            }


            context.restore();

        }


        drawRoutes() {

            const ordered = this.routes.slice();


            ordered.sort((first, second) => {

                const priority = route => {

                    if (

                        route.id === this.selectedRouteId

                    ) {

                        return 2;

                    }


                    if (

                        route.id === this.recommendedRouteId

                    ) {

                        return 1;

                    }


                    return 0;

                };


                return priority(first) -

                    priority(second);

            });


            ordered.forEach(

                route => this.drawRoute(route)

            );

        }


        /* ==================================================
           14. Start and goal markers
           ================================================== */

        drawEndpoint(
            point,
            label,
            color
        ) {

            const position = this.project(point);


            if (

                !Number.isFinite(position.x) ||

                !Number.isFinite(position.y)

            ) {

                return;

            }


            const context = this.context;


            context.save();


            context.beginPath();

            context.fillStyle = color;


            context.arc(

                position.x,

                position.y,

                5,

                0,

                Math.PI * 2

            );


            context.fill();


            context.strokeStyle = COLORS.background;

            context.lineWidth = 1.5;

            context.stroke();


            context.restore();


            this.drawLabel(

                point,

                label,

                color,

                8,

                -10

            );

        }


        drawEndpoints() {

            this.drawEndpoint(

                this.scene.start,

                "Start",

                COLORS.start

            );


            this.drawEndpoint(

                this.scene.goal,

                "Goal",

                COLORS.goal

            );

        }


        /* ==================================================
           15. Coordinate axes
           ================================================== */

        drawAxes() {

            const minimum =

                this.scene.bounds.min;


            const maximum =

                this.scene.bounds.max;


            const axes = [

                {

                    index: 0,

                    name: "X",

                    color: "#60a5fa"

                },

                {

                    index: 1,

                    name: "Y",

                    color: "#34d399"

                },

                {

                    index: 2,

                    name: "Z",

                    color: "#a78bfa"

                }

            ];


            axes.forEach(axis => {

                if (

                    this.view === "top" &&

                    axis.index === 2

                ) {

                    return;

                }


                const endpoint = minimum.slice();


                endpoint[axis.index] =

                    minimum[axis.index] +

                    (

                        maximum[axis.index] -

                        minimum[axis.index]

                    ) * 0.20;


                this.drawLine(

                    minimum,

                    endpoint,

                    axis.color,

                    1.8

                );


                this.drawLabel(

                    endpoint,

                    axis.name,

                    axis.color,

                    3,

                    -5

                );

            });

        }


        /* ==================================================
           16. Main rendering operation
           ================================================== */

        render() {

            if (!this.resizeCanvas()) {

                return;

            }


            const context = this.context;


            context.clearRect(

                0,

                0,

                this.width,

                this.height

            );


            context.fillStyle = COLORS.background;


            context.fillRect(

                0,

                0,

                this.width,

                this.height

            );


            if (!this.scene) {

                return;

            }


            if (!this.prepareProjection()) {

                context.save();


                context.fillStyle = COLORS.label;

                context.font = "13px sans-serif";

                context.textAlign = "center";


                context.fillText(

                    "Scene dimensions cannot be rendered.",

                    this.width / 2,

                    this.height / 2

                );


                context.restore();


                return;

            }


            this.drawGrid();

            this.drawBounds();

            this.drawAltitudeLimit();

            this.drawObstacles();

            this.drawAxes();

            this.drawRoutes();

            this.drawEndpoints();

        }


        /* ==================================================
           17. On-demand rendering
           ================================================== */

        scheduleRender() {

            if (this.pendingFrame !== null) {

                return;

            }


            this.pendingFrame = requestAnimationFrame(

                () => {

                    this.pendingFrame = null;

                    this.render();

                }

            );

        }


        /* ==================================================
           18. Resource cleanup
           ================================================== */

        destroy() {

            if (this.pendingFrame !== null) {

                cancelAnimationFrame(

                    this.pendingFrame

                );


                this.pendingFrame = null;

            }


            if (this.resizeObserver) {

                this.resizeObserver.disconnect();

                this.resizeObserver = null;

            }


            this.listeners.forEach(listener => {

                listener.target.removeEventListener(

                    listener.eventName,

                    listener.handler,

                    listener.options

                );

            });


            this.listeners = [];

            this.dragState = null;

            this.scene = null;

            this.routes = [];

        }

    }


    /* ======================================================
       19. Public visualization interface
       ====================================================== */

    window.NavVisualizer = NavigationVisualizer;

})();