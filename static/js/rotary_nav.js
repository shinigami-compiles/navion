
/* ==========================================================
   NavAgent V2
   Rotary Navigation Engine

   Lightweight SVG-based rotational page navigation.
   No external libraries required.
   ========================================================== */

(function () {

    "use strict";


    /* ======================================================
       01. Configuration
       ====================================================== */

    const SVG_NS = "http://www.w3.org/2000/svg";

    const CONFIG = Object.freeze({

        centerX: 260,

        centerY: -21,

        outerRadius: 132,

        innerRadius: 62,

        labelRadius: 97,

        angleStep: 54,

        segmentAngle: 48,

        animationDuration: 280,

        viewportWidth: 520,

        viewportHeight: 124

    });


    /* ======================================================
       02. Utility functions
       ====================================================== */

    function createSVG(tagName, attributes) {

        const element = document.createElementNS(

            SVG_NS,

            tagName

        );

        Object.entries(attributes || {}).forEach(

            function (entry) {

                element.setAttribute(

                    entry[0],

                    String(entry[1])

                );

            }

        );

        return element;

    }


    function normalizeIndex(index, count) {

        return ((index % count) + count) % count;

    }


    function toRadians(degrees) {

        return degrees * Math.PI / 180;

    }


    function polarPoint(radius, angle) {

        const radians = toRadians(angle);

        return {

            x: CONFIG.centerX +

                radius * Math.cos(radians),

            y: CONFIG.centerY +

                radius * Math.sin(radians)

        };

    }


    function round(value) {

        return Number(value.toFixed(3));

    }


    function pointString(point) {

        return round(point.x) + " " + round(point.y);

    }


    function easeInOutCubic(progress) {

        if (progress < 0.5) {

            return 4 * progress * progress * progress;

        }

        return 1 -

            Math.pow(-2 * progress + 2, 3) / 2;

    }


    /* ======================================================
       03. Circular geometry
       ====================================================== */

    function createArc(radius, startAngle, endAngle) {

        const start = polarPoint(

            radius,

            startAngle

        );

        const end = polarPoint(

            radius,

            endAngle

        );

        const largeArc =

            Math.abs(endAngle - startAngle) > 180

                ? 1

                : 0;

        return [

            "M", pointString(start),

            "A", radius, radius,

            0, largeArc, 1,

            pointString(end)

        ].join(" ");

    }


    function createSegmentPath(angle) {

        const halfAngle = CONFIG.segmentAngle / 2;

        const startAngle = angle - halfAngle;

        const endAngle = angle + halfAngle;


        const outerStart = polarPoint(

            CONFIG.outerRadius,

            startAngle

        );

        const outerEnd = polarPoint(

            CONFIG.outerRadius,

            endAngle

        );

        const innerStart = polarPoint(

            CONFIG.innerRadius,

            startAngle

        );

        const innerEnd = polarPoint(

            CONFIG.innerRadius,

            endAngle

        );


        return [

            "M", pointString(outerStart),

            "A",

            CONFIG.outerRadius,

            CONFIG.outerRadius,

            0, 0, 1,

            pointString(outerEnd),

            "L", pointString(innerEnd),

            "A",

            CONFIG.innerRadius,

            CONFIG.innerRadius,

            0, 0, 0,

            pointString(innerStart),

            "Z"

        ].join(" ");

    }


    /* ======================================================
       04. SVG navigation icons
       ====================================================== */

    function createIcon(iconName) {

        const group = createSVG("g", {

            class: "rotary-segment-icon",

            "aria-hidden": "true"

        });


        function path(data) {

            group.appendChild(

                createSVG("path", {

                    d: data

                })

            );

        }


        function circle(cx, cy, radius) {

            group.appendChild(

                createSVG("circle", {

                    cx: cx,

                    cy: cy,

                    r: radius

                })

            );

        }


        function rect(x, y, width, height, radius) {

            group.appendChild(

                createSVG("rect", {

                    x: x,

                    y: y,

                    width: width,

                    height: height,

                    rx: radius || 0

                })

            );

        }


        switch (iconName) {

            case "home":

                path(

                    "M -9 -1 L 0 -9 L 9 -1 " +

                    "M -7 -2 V 8 H 7 V -2 " +

                    "M -2 8 V 2 H 2 V 8"

                );

                break;


            case "scene":

                path(

                    "M 0 -9 L 8 -4 V 5 " +

                    "L 0 10 L -8 5 V -4 Z"

                );

                path(

                    "M -8 -4 L 0 1 L 8 -4 " +

                    "M 0 1 V 10"

                );

                break;


            case "workspace":

                circle(0, 0, 9);

                path(

                    "M -4 5 L -1 -2 L 5 -5 " +

                    "L 2 2 Z"

                );

                break;


            case "analysis":

                path(

                    "M -9 8 H 9 " +

                    "M -7 4 V -2 " +

                    "M -2 4 V -7 " +

                    "M 3 4 V -4 " +

                    "M 8 4 V -9"

                );

                break;


            case "execution":

                rect(-7, -9, 14, 18, 2);

                path(

                    "M -3 -4 H 3 " +

                    "M -3 0 H 3 " +

                    "M -3 4 H 3"

                );

                break;


            default:

                circle(0, 0, 8);

                circle(0, 0, 2);

                break;

        }

        return group;

    }


    /* ======================================================
       05. Label formatting
       ====================================================== */

    function getLabelLines(item) {

        const labels = {

            home: ["Home"],

            scene_builder: ["Scene", "Builder"],

            workspace: ["Navigation", "Workspace"],

            analysis: ["Route", "Analysis"],

            execution: ["Execution", "Inspector"]

        };

        return labels[item.page] ||

            [item.shortLabel];

    }


    /* ======================================================
       06. Main initialization
       ====================================================== */

    function initializeRotaryNavigation() {

        const navigation = document.getElementById(

            "rotary-navigation"

        );

        const fallback = document.getElementById(

            "rotary-fallback"

        );

        const wheel = document.getElementById(

            "rotary-wheel"

        );

        const svg = document.getElementById(

            "rotary-wheel-svg"

        );

        const track = document.getElementById(

            "rotary-track"

        );

        const segments = document.getElementById(

            "rotary-segments"

        );

        const indicators = document.getElementById(

            "rotary-indicators"

        );

        const previousButton = document.getElementById(

            "rotary-prev"

        );

        const nextButton = document.getElementById(

            "rotary-next"

        );

        const selectionStatus = document.getElementById(

            "rotary-selection"

        );


        if (

            !navigation ||

            !fallback ||

            !wheel ||

            !svg ||

            !track ||

            !segments ||

            !indicators ||

            !previousButton ||

            !nextButton ||

            !selectionStatus

        ) {

            return;

        }


        if (navigation.dataset.initialized === "true") {

            return;

        }


        /* Read existing Flask-generated links. */

        const items = Array.from(

            fallback.querySelectorAll("a[data-page]")

        ).map(function (link) {

            return {

                page: link.dataset.page,

                label: link.dataset.label ||

                    link.textContent.trim(),

                shortLabel: link.dataset.shortLabel ||

                    link.textContent.trim(),

                icon: link.dataset.icon,

                href: link.getAttribute("href")

            };

        });


        if (items.length < 3) {

            return;

        }


        const activePage =

            navigation.dataset.activePage;


        const activeIndex = items.findIndex(

            function (item) {

                return item.page === activePage;

            }

        );


        let selectedIndex =

            activeIndex >= 0 ? activeIndex : 0;


        let isRotating = false;

        let lastWheelTime = -Infinity;


        const reducedMotion = window.matchMedia(

            "(prefers-reduced-motion: reduce)"

        );


        const segmentElements = [];

        const indicatorElements = [];


        /* ==================================================
           07. Mechanical wheel track
           ================================================== */

        function buildTrack() {

            track.textContent = "";


            track.appendChild(

                createSVG("path", {

                    class: "rotary-track-outer",

                    d: createArc(137, 0, 180)

                })

            );


            track.appendChild(

                createSVG("path", {

                    class: "rotary-track-outline",

                    d: createArc(134.5, 0, 180)

                })

            );


            track.appendChild(

                createSVG("path", {

                    class: "rotary-track-inner",

                    d: createArc(57, 0, 180)

                })

            );


            track.appendChild(

                createSVG("path", {

                    class: "rotary-track-accent",

                    d: createArc(53, 38, 142)

                })

            );


            for (

                let angle = 8;

                angle <= 172;

                angle += 4

            ) {

                const isMajor =

                    ((angle - 8) / 4) % 5 === 0;


                const start = polarPoint(

                    isMajor ? 49 : 51,

                    angle

                );

                const end = polarPoint(55, angle);


                track.appendChild(

                    createSVG("line", {

                        class: isMajor

                            ? "rotary-tick rotary-tick-major"

                            : "rotary-tick",

                        x1: round(start.x),

                        y1: round(start.y),

                        x2: round(end.x),

                        y2: round(end.y)

                    })

                );

            }


            const markerStart = polarPoint(44, 90);

            const markerEnd = polarPoint(49, 90);


            track.appendChild(

                createSVG("line", {

                    class: "rotary-center-marker",

                    x1: round(markerStart.x),

                    y1: round(markerStart.y),

                    x2: round(markerEnd.x),

                    y2: round(markerEnd.y)

                })

            );

        }


        /* ==================================================
           08. Navigation segment creation
           ================================================== */

        function buildSegments() {

            segments.textContent = "";

            items.forEach(function (item, index) {

                const anchor = createSVG("a", {

                    class: "rotary-segment",

                    href: item.href,

                    "data-page": item.page,

                    "aria-label": item.label,

                    tabindex: "-1"

                });


                if (index === activeIndex) {

                    anchor.classList.add("is-current");

                    anchor.setAttribute(

                        "aria-current",

                        "page"

                    );

                }


                const shape = createSVG("path", {

                    class: "rotary-segment-shape"

                });


                const innerLine = createSVG("path", {

                    class: "rotary-segment-inner-line"

                });


                const accent = createSVG("path", {

                    class: "rotary-segment-accent"

                });

                const sweep = createSVG("path", {

                    class: "rotary-segment-sweep",

                    pathLength: 100,

                    "aria-hidden": "true"

                });


                const content = createSVG("g", {

                    class: "rotary-segment-content",

                    "aria-hidden": "true"

                });


                const icon = createIcon(item.icon);

                icon.setAttribute(

                    "transform",

                    "translate(0 -14) scale(0.85)"

                );

                content.appendChild(icon);


                const labelLines = getLabelLines(item);


                labelLines.forEach(

                    function (line, lineIndex) {

                        const label = createSVG("text", {

                            class: "rotary-segment-label",

                            x: 0,

                            y: labelLines.length === 1

                                ? 8

                                : 4 + lineIndex * 12

                        });

                        label.textContent = line;

                        content.appendChild(label);

                    }

                );


                anchor.appendChild(shape);

                anchor.appendChild(innerLine);

                anchor.appendChild(accent);

                anchor.appendChild(sweep);

                anchor.appendChild(content);


                anchor.addEventListener(

                    "click",

                    function (event) {

                        if (isRotating) {

                            event.preventDefault();

                        }

                    }

                );


                segments.appendChild(anchor);


                segmentElements.push({

                    anchor: anchor,

                    shape: shape,

                    innerLine: innerLine,

                    accent: accent,

                    sweep: sweep,

                    content: content

                });

            });

        }


        /* ==================================================
           09. Position indicators
           ================================================== */

        function buildIndicators() {

            indicators.textContent = "";


            const spacing = 11;

            const startX = CONFIG.centerX -

                ((items.length - 1) * spacing) / 2;


            items.forEach(function (item, index) {

                const dot = createSVG("circle", {

                    class: "rotary-position-dot",

                    cx: startX + index * spacing,

                    cy: 121,

                    r: 1.7

                });


                if (index === activeIndex) {

                    dot.classList.add("is-current");

                }


                indicators.appendChild(dot);

                indicatorElements.push(dot);

            });

        }


        /* ==================================================
           10. Render rotational positions
           ================================================== */

        function render(centerPosition) {

            const count = items.length;


            segmentElements.forEach(

                function (element, index) {

                    let offset = index - centerPosition;


                    offset =

                        normalizeIndex(

                            offset + count / 2,

                            count

                        ) - count / 2;


                    const angle = 90 -

                        offset * CONFIG.angleStep;


                    const visible =

                        Math.abs(offset) <= 1.65;


                    if (!visible) {

                        element.anchor.style.display = "none";

                        element.anchor.setAttribute(

                            "tabindex",

                            "-1"

                        );

                        element.anchor.setAttribute(

                            "aria-hidden",

                            "true"

                        );

                        return;

                    }


                    element.anchor.style.display = "";

                    element.anchor.removeAttribute(

                        "aria-hidden"

                    );


                    element.anchor.setAttribute(

                        "tabindex",

                        isRotating ? "-1" : "0"

                    );


                    element.anchor.classList.toggle(

                        "is-centered",

                        Math.abs(offset) < 0.5

                    );


                    element.shape.setAttribute(

                        "d",

                        createSegmentPath(angle)

                    );


                    element.innerLine.setAttribute(

                        "d",

                        createArc(

                            CONFIG.innerRadius + 4,

                            angle - 20,

                            angle + 20

                        )

                    );


                    element.accent.setAttribute(

                        "d",

                        createArc(

                            CONFIG.outerRadius - 4,

                            angle - 15,

                            angle + 15

                        )

                    );


                    element.sweep.setAttribute(

                        "d",

                        element.accent.getAttribute("d")

                    );

                    const position = polarPoint(

                        CONFIG.labelRadius,

                        angle

                    );


                    element.content.setAttribute(

                        "transform",

                        "translate(" +

                        round(position.x) + " " +

                        round(position.y) + ")"

                    );


                    const opacity = Math.min(

                        1,

                        Math.max(

                            0,

                            (1.65 - Math.abs(offset)) * 2

                        )

                    );


                    element.anchor.setAttribute(

                        "opacity",

                        opacity.toFixed(3)

                    );

                }

            );


            indicatorElements.forEach(

                function (dot, index) {

                    dot.classList.toggle(

                        "is-selected",

                        index === selectedIndex

                    );

                    dot.setAttribute(

                        "r",

                        index === selectedIndex

                            ? "2.35"

                            : "1.7"

                    );

                }

            );

        }


        /* ==================================================
           11. Selection state
           ================================================== */

        function updateSelectionStatus() {

            selectionStatus.textContent =

                items[selectedIndex].label +

                " selected. " +

                "Activate its link to open the page.";

        }


        /* ==================================================
           12. Animated cyclic rotation
           ================================================== */

        function rotate(direction, focusSelected) {

            if (

                isRotating ||

                (direction !== -1 && direction !== 1)

            ) {

                return;

            }


            segmentElements[
                selectedIndex
            ].anchor.classList.remove(
                "is-illuminating"
            );

            const startPosition = selectedIndex;

            const targetPosition =

                startPosition + direction;


            function completeRotation() {

                selectedIndex = normalizeIndex(

                    targetPosition,

                    items.length

                );


                isRotating = false;

                wheel.classList.remove("is-rotating");


                render(selectedIndex);

                updateSelectionStatus();


                if (!reducedMotion.matches) {

                    segmentElements[
                        selectedIndex
                    ].anchor.classList.add(
                        "is-illuminating"
                    );

                }


                if (focusSelected) {

                    segmentElements[

                        selectedIndex

                    ].anchor.focus();

                }

            }


            if (reducedMotion.matches) {

                completeRotation();

                return;

            }


            isRotating = true;

            wheel.classList.add("is-rotating");


            const startedAt = performance.now();


            function animate(timestamp) {

                const progress = Math.min(

                    1,

                    (timestamp - startedAt) /

                    CONFIG.animationDuration

                );


                const eased = easeInOutCubic(progress);


                const position =

                    startPosition +

                    direction * eased;


                render(position);


                if (progress < 1) {

                    window.requestAnimationFrame(

                        animate

                    );

                } else {

                    completeRotation();

                }

            }


            window.requestAnimationFrame(animate);

        }


        /* ==================================================
           13. Responsive wheel viewport
           ================================================== */

        function updateViewport() {

            const availableWidth =

                navigation.getBoundingClientRect().width;


            const width = Math.max(

                350,

                Math.min(

                    CONFIG.viewportWidth,

                    availableWidth

                )

            );


            const originX =

                CONFIG.centerX - width / 2;


            svg.setAttribute(

                "viewBox",

                [

                    round(originX),

                    0,

                    round(width),

                    CONFIG.viewportHeight

                ].join(" ")

            );

        }


        /* ==================================================
           14. Navigation interactions
           ================================================== */

        previousButton.addEventListener(

            "click",

            function () {

                rotate(-1, false);

            }

        );


        nextButton.addEventListener(

            "click",

            function () {

                rotate(1, false);

            }

        );


        svg.addEventListener(

            "wheel",

            function (event) {

                if (event.ctrlKey || event.metaKey) {

                    return;

                }


                const delta =

                    Math.abs(event.deltaY) >=

                    Math.abs(event.deltaX)

                        ? event.deltaY

                        : event.deltaX;


                if (Math.abs(delta) < 1) {

                    return;

                }


                event.preventDefault();


                const now = performance.now();


                if (

                    isRotating ||

                    now - lastWheelTime < 350

                ) {

                    return;

                }


                lastWheelTime = now;


                const focusedSegment =

                    segments.contains(

                        document.activeElement

                    );


                rotate(

                    delta > 0 ? 1 : -1,

                    focusedSegment

                );

            },

            {

                passive: false

            }

        );


        navigation.addEventListener(

            "keydown",

            function (event) {

                if (

                    event.key !== "ArrowLeft" &&

                    event.key !== "ArrowRight"

                ) {

                    return;

                }


                event.preventDefault();


                const focusedSegment =

                    segments.contains(

                        document.activeElement

                    );


                rotate(

                    event.key === "ArrowRight"

                        ? 1

                        : -1,

                    focusedSegment

                );

            }

        );


        window.addEventListener(

            "resize",

            updateViewport

        );


        /* ==================================================
           15. Activate enhanced navigation
           ================================================== */

        buildTrack();

        buildSegments();

        buildIndicators();

        render(selectedIndex);

        updateSelectionStatus();


        wheel.hidden = false;

        fallback.hidden = true;


        updateViewport();


        navigation.dataset.initialized = "true";

    }


    /* ======================================================
       16. Safe startup
       ====================================================== */

    function initialize() {

        try {

            initializeRotaryNavigation();

        } catch (error) {

            console.error(

                "NavAgent rotary navigation initialization failed:",

                error

            );


            const fallback = document.getElementById(

                "rotary-fallback"

            );

            const wheel = document.getElementById(

                "rotary-wheel"

            );


            if (fallback) {

                fallback.hidden = false;

            }


            if (wheel) {

                wheel.hidden = true;

            }

        }

    }


    if (document.readyState === "loading") {

        document.addEventListener(

            "DOMContentLoaded",

            initialize

        );

    } else {

        initialize();

    }

})();
