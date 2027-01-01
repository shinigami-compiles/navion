"""Optional offline HTML visualizer for existing navigation results."""

import argparse
import json

from pathlib import Path


HTML = r"""<!DOCTYPE html>
<html lang="en">

<head>

<meta charset="utf-8">

<meta name="viewport"
      content="width=device-width, initial-scale=1">

<title>Vavetek Navigation Result</title>

<style>

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    background: #f3f6fa;
    color: #17233a;
    font: 15px/1.5 system-ui, Segoe UI, sans-serif;
}

main {
    max-width: 1250px;
    margin: 0 auto;
    padding: 28px;
}

h1 {
    font-size: 28px;
    margin: 0 0 5px;
}

h2 {
    font-size: 18px;
    margin: 0 0 10px;
}

.sub {
    color: #52647a;
    margin: 0 0 18px;
}

.panel {
    background: white;
    border: 1px solid #dce4ee;
    border-radius: 12px;
    padding: 18px;
    margin-bottom: 16px;
}

.grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
}

.metrics {
    display: flex;
    flex-wrap: wrap;
    gap: 18px;
    margin-top: 12px;
}

.metric b {
    display: block;
    font-size: 17px;
}

.metric span, small {
    color: #53647b;
}

canvas {
    width: 100%;
    height: auto;
    display: block;
    background: #fbfdff;
    border: 1px solid #e4ebf3;
    border-radius: 8px;
}

table {
    width: 100%;
    border-collapse: collapse;
    text-align: left;
}

th, td {
    padding: 9px;
    border-bottom: 1px solid #e2e8f0;
}

th {
    color: #53647b;
    font-size: 13px;
}

.swatch {
    display: inline-block;
    width: 12px;
    height: 12px;
    border-radius: 3px;
    margin-right: 7px;
}

.badge {
    display: inline-block;
    border-radius: 20px;
    padding: 4px 11px;
    background: #e0f2fe;
    color: #075985;
    font-weight: 600;
}

.ok {
    background: #dcfce7;
    color: #166534;
}

.fail {
    background: #fee2e2;
    color: #991b1b;
}

#reason {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
}

@media(max-width: 800px) {

    main {
        padding: 14px;
    }

    .grid {
        grid-template-columns: 1fr;
    }
}

@media print {

    body {
        background: white;
    }

    .panel {
        break-inside: avoid;
    }
}

</style>

</head>

<body>

<main>

    <h1 id="heading">Navigation Result</h1>

    <p class="sub" id="request"></p>

    <section class="panel">

        <span class="badge" id="status"></span>

        <div class="metrics" id="metrics"></div>

    </section>

    <div class="grid">

        <section class="panel">

            <h2>3D Isometric View</h2>

            <canvas
                id="iso"
                width="760"
                height="500">
            </canvas>

            <small>
                Orthographic projection with translucent
                obstacles and visible route segments.
            </small>

        </section>

        <section class="panel">

            <h2>Top-Down View (X-Y)</h2>

            <canvas
                id="top"
                width="760"
                height="500">
            </canvas>

            <small>
                Altitude is not visible in this projection.
                Use the 3D view for vertical separation.
            </small>

        </section>

    </div>

    <section class="panel">

        <h2>Validated Routes</h2>

        <table>

            <thead>

                <tr>
                    <th>Route</th>
                    <th>Rank</th>
                    <th>Length (m)</th>
                    <th>Clearance (m)</th>
                </tr>

            </thead>

            <tbody id="rows"></tbody>

        </table>

        <p id="empty" class="sub"></p>

    </section>

    <section class="panel">

        <h2>Recommendation / Explanation</h2>

        <p id="reason"></p>

        <small>
            Rendered from the existing result JSON.
            This viewer does not generate or revalidate routes.
        </small>

    </section>

</main>

<script>

"use strict";

const data = __DATA__;

const scene = data.scene;
const result = data.result;

const constraints = result.constraints_applied || scene;

const start = constraints.start || scene.start;

const goal = constraints.goal || scene.goal;

const routes = result.routes || [];

const bounds = scene.bounds;

const colors = [
    "#087f5b",
    "#2563eb",
    "#9333ea"
];

const el = id => document.getElementById(id);


function colorOf(route) {

    if (route.id === result.recommended_route_id) {
        return colors[0];
    }

    return colors[
        Math.min(
            Math.max(Number(route.rank) - 1, 1),
            2
        )
    ];
}


// ========================================================
// Result information
// ========================================================

el("heading").textContent =
    "Scene " + result.scene_id + " — Navigation Result";

el("request").textContent = result.request;

el("status").textContent = result.status.toUpperCase();

if (result.status === "ok") {

    el("status").classList.add("ok");

} else if (
    result.status === "infeasible" ||
    result.status === "error"
) {

    el("status").classList.add("fail");
}


const metricValues = [

    [
        "Preference",
        result.preference || "—"
    ],

    [
        "Routes",
        routes.length
    ],

    [
        "Attempts",
        result.attempts + "/" + result.max_attempts
    ],

    [
        "Altitude limit",
        constraints.max_altitude + " m"
    ],

    [
        "Required clearance",
        constraints.clearance + " m"
    ],

    [
        "Distance limit",
        constraints.max_distance + " m"
    ]
];


metricValues.forEach(([label, value]) => {

    const div = document.createElement("div");

    div.className = "metric";

    const b = document.createElement("b");

    const span = document.createElement("span");

    b.textContent = value;

    span.textContent = label;

    div.append(b, span);

    el("metrics").append(div);

});


// ========================================================
// Route metrics table
// ========================================================

routes.forEach(route => {

    const tr = document.createElement("tr");

    const name = document.createElement("td");

    const swatch = document.createElement("span");

    swatch.className = "swatch";

    swatch.style.background = colorOf(route);

    name.append(swatch);

    name.append(
        document.createTextNode(
            route.id +
            (
                route.id === result.recommended_route_id
                ? " · Recommended"
                : ""
            )
        )
    );

    tr.append(name);

    [
        route.rank,
        Number(route.length_m).toFixed(3),
        Number(route.min_clearance_m).toFixed(3)

    ].forEach(value => {

        const td = document.createElement("td");

        td.textContent = value;

        tr.append(td);

    });

    el("rows").append(tr);

});


if (!routes.length) {

    el("empty").textContent =
        "No validated routes returned.";
}


el("reason").textContent =
    result.explanation || "";


// ========================================================
// Three-dimensional geometry
// ========================================================

function corners(lo, hi) {

    return [

        [lo[0], lo[1], lo[2]],

        [hi[0], lo[1], lo[2]],

        [hi[0], hi[1], lo[2]],

        [lo[0], hi[1], lo[2]],

        [lo[0], lo[1], hi[2]],

        [hi[0], lo[1], hi[2]],

        [hi[0], hi[1], hi[2]],

        [lo[0], hi[1], hi[2]]
    ];
}


const faces = [

    [0, 1, 2, 3],

    [4, 5, 6, 7],

    [0, 1, 5, 4],

    [1, 2, 6, 5],

    [2, 3, 7, 6],

    [3, 0, 4, 7]
];


const edges = [

    [0, 1],

    [1, 2],

    [2, 3],

    [3, 0],

    [4, 5],

    [5, 6],

    [6, 7],

    [7, 4],

    [0, 4],

    [1, 5],

    [2, 6],

    [3, 7]
];


// ========================================================
// Canvas drawing
// ========================================================

function draw(id, iso) {

    const canvas = el(id);

    const ctx = canvas.getContext("2d");

    const W = canvas.width;

    const H = canvas.height;


    // Orthographic isometric or top-down projection.

    const raw = point => {

        if (iso) {

            return [

                (
                    point[0] - point[1]
                ) * 0.8660254,

                (
                    point[0] + point[1]
                ) * 0.5 - point[2]
            ];
        }

        return [
            point[0],
            -point[1]
        ];
    };


    const world = corners(
        bounds.min,
        bounds.max
    );

    const ext = world.map(raw);

    const x0 = Math.min(
        ...ext.map(point => point[0])
    );

    const x1 = Math.max(
        ...ext.map(point => point[0])
    );

    const y0 = Math.min(
        ...ext.map(point => point[1])
    );

    const y1 = Math.max(
        ...ext.map(point => point[1])
    );

    const scale = Math.min(

        (W - 100) /
        Math.max(x1 - x0, 1e-9),

        (H - 120) /
        Math.max(y1 - y0, 1e-9)
    );


    const project = point => {

        const q = raw(point);

        return [

            W / 2 +
            (q[0] - (x0 + x1) / 2) * scale,

            H / 2 +
            (q[1] - (y0 + y1) / 2) * scale
        ];
    };


    function poly(
        points,
        stroke,
        fill,
        width = 1,
        dash = [],
        closed = false
    ) {

        const projected = points.map(project);

        if (!projected.length) {
            return;
        }

        ctx.save();

        ctx.beginPath();

        ctx.moveTo(...projected[0]);

        projected.slice(1).forEach(point => {

            ctx.lineTo(...point);

        });

        if (closed) {
            ctx.closePath();
        }

        if (fill) {

            ctx.fillStyle = fill;

            ctx.fill();
        }

        ctx.strokeStyle = stroke;

        ctx.lineWidth = width;

        ctx.setLineDash(dash);

        ctx.stroke();

        ctx.restore();
    }


    function label(
        point,
        text,
        color,
        dx = 7,
        dy = -7
    ) {

        const q = project(point);

        ctx.save();

        ctx.font = "bold 13px Segoe UI, sans-serif";

        ctx.lineWidth = 4;

        ctx.strokeStyle = "#fbfdff";

        ctx.strokeText(
            text,
            q[0] + dx,
            q[1] + dy
        );

        ctx.fillStyle = color;

        ctx.fillText(
            text,
            q[0] + dx,
            q[1] + dy
        );

        ctx.restore();
    }


    ctx.clearRect(0, 0, W, H);


    // ====================================================
    // Operating-space boundaries
    // ====================================================

    if (iso) {

        edges.forEach(edge => {

            poly(

                edge.map(index => world[index]),

                "#a9b8ca",

                null,

                1
            );

        });


        // Maximum altitude plane.

        const z = constraints.max_altitude;

        if (
            Number.isFinite(z) &&
            z >= bounds.min[2] &&
            z <= bounds.max[2]
        ) {

            const lo = bounds.min;

            const hi = bounds.max;

            poly(

                [

                    [lo[0], lo[1], z],

                    [hi[0], lo[1], z],

                    [hi[0], hi[1], z],

                    [lo[0], hi[1], z]
                ],

                "#d97706",

                null,

                1.4,

                [7, 5],

                true
            );

            label(

                [hi[0], hi[1], z],

                "Altitude cap",

                "#92400e",

                6,

                -6
            );
        }

    } else {

        poly(

            world.slice(0, 4),

            "#94a3b8",

            "#f8fbff",

            1.4,

            [],

            true
        );
    }


    // ====================================================
    // Obstacles
    // ====================================================

    scene.obstacles.forEach(obstacle => {

        const box = corners(

            obstacle.min,

            obstacle.max
        );


        if (iso) {

            faces.forEach(face => {

                poly(

                    face.map(index => box[index]),

                    "rgba(185,28,28,.53)",

                    "rgba(239,68,68,.09)",

                    1,

                    [],

                    true
                );

            });


            label(

                [

                    (
                        obstacle.min[0] +
                        obstacle.max[0]
                    ) / 2,

                    (
                        obstacle.min[1] +
                        obstacle.max[1]
                    ) / 2,

                    obstacle.max[2]
                ],

                obstacle.id,

                "#991b1b"
            );

        } else {

            poly(

                box.slice(0, 4),

                "#b91c1c",

                "rgba(239,68,68,.20)",

                1.5,

                [],

                true
            );

            label(

                [

                    (
                        obstacle.min[0] +
                        obstacle.max[0]
                    ) / 2,

                    (
                        obstacle.min[1] +
                        obstacle.max[1]
                    ) / 2,

                    0
                ],

                obstacle.id,

                "#991b1b",

                4,

                -5
            );

        }

    });


    // ====================================================
    // Validated routes
    // ====================================================

    const ordered = routes.slice().sort(

        (a, b) => b.rank - a.rank

    );


    ordered.forEach(route => {

        const chosen =

            route.id === result.recommended_route_id;

        poly(

            route.waypoints,

            colorOf(route),

            null,

            chosen ? 3.6 : 2.4,

            chosen ? [] : [7, 4]
        );


        // Draw intermediate waypoints.

        route.waypoints.slice(1, -1).forEach(point => {

            const q = project(point);

            ctx.beginPath();

            ctx.arc(
                q[0],
                q[1],
                3,
                0,
                2 * Math.PI
            );

            ctx.fillStyle = colorOf(route);

            ctx.fill();

        });

    });


    // ====================================================
    // Start and goal markers
    // ====================================================

    [

        [start, "Start", "#047857"],

        [goal, "Goal", "#17233a"]

    ].forEach(([point, name, color]) => {

        const q = project(point);

        ctx.beginPath();

        ctx.arc(
            q[0],
            q[1],
            5,
            0,
            2 * Math.PI
        );

        ctx.fillStyle = color;

        ctx.fill();

        label(
            point,
            name,
            color
        );

    });


    // ====================================================
    // Coordinate labels
    // ====================================================

    ctx.fillStyle = "#64748b";

    ctx.font = "13px Segoe UI, sans-serif";

    ctx.fillText(

        iso
        ? "X / Y / Z · metres"
        : "X →     Y ↑ · metres",

        18,

        H - 17
    );

}


draw("iso", true);

draw("top", false);

</script>

</body>

</html>
"""


# ============================================================
# CLI entry point
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=(
            "Render an existing navigation result "
            "as offline HTML."
        )
    )

    parser.add_argument(
        "--scene",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--result",
        required=True,
        type=Path,
    )

    parser.add_argument(
        "--out",
        required=True,
        type=Path,
    )

    args = parser.parse_args()


    # Load the existing scene and result.

    scene = json.loads(
        args.scene.read_text(
            encoding="utf-8"
        )
    )

    result = json.loads(
        args.result.read_text(
            encoding="utf-8"
        )
    )


    # Ensure the scene corresponds to the result.

    if scene["id"] != result["scene_id"]:

        parser.error(
            "Use the effective scene matching "
            "the result's scene_id."
        )


    applied = result.get(
        "constraints_applied"
    )

    if applied is not None:

        if set(applied["obstacle_ids"]) != {

            obstacle["id"]

            for obstacle in scene["obstacles"]

        }:

            parser.error(
                "Scene obstacle IDs do not "
                "match the result."
            )


    # Protect original input files.

    if args.out.suffix.lower() != ".html":

        parser.error(
            "The output path must end in .html."
        )


    if args.out.resolve() in (

        args.scene.resolve(),

        args.result.resolve()

    ):

        parser.error(
            "Output must not overwrite input files."
        )


    # Serialize data safely for embedding in HTML.

    payload = json.dumps(

        {
            "scene": scene,
            "result": result,
        },

        ensure_ascii=True,

        allow_nan=False,

    ).replace(
        "<", "\\u003c"
    ).replace(
        ">", "\\u003e"
    ).replace(
        "&", "\\u0026"
    )


    # Generate the standalone HTML file.

    args.out.parent.mkdir(

        parents=True,

        exist_ok=True,
    )

    args.out.write_text(

        HTML.replace(
            "__DATA__",
            payload
        ),

        encoding="utf-8",
    )

    print(
        f"Visualization written to: {args.out}"
    )


if __name__ == "__main__":

    main()