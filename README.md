<h1 align="center">NAVION</h1>

<p align="center">
  <img
    src="static/images/icon_final.png"
    alt="NAVION"
    width="340"
  />
</p>

<h2 align="center">
  Intelligence in Every Direction.
</h2>

<p align="center">
  An Agentic AI System for Constraint-Aware 3D Navigation,
  Deterministic Route Validation and Explainable Intelligence.
</p>

<p align="center">
  <a href="https://navion-ctfp.onrender.com">
    <img
      src="https://img.shields.io/badge/LIVE_APPLICATION-LAUNCH_NAVION-8B5CF6?style=for-the-badge"
      alt="Live Application"
    />
  </a>
  <a href="https://navion-ctfp.onrender.com/demo">
    <img
      src="https://img.shields.io/badge/DEMO_LAB-EXPLORE-0891B2?style=for-the-badge"
      alt="Demo Lab"
    />
  </a>
</p>

<br>

<hr>

<h2 align="center">
  Application Showcase
</h2>

<table align="center">
  <tr>
    <td align="center" width="50%">
      <a href="ss/ss1.png">
        <img src="ss/ss1.png"
             alt="NAVION UI Screenshot 1"
             width="420" />
      </a>
    </td>
    <td align="center" width="50%">
      <a href="ss/ss2.png">
        <img src="ss/ss2.png"
             alt="NAVION UI Screenshot 2"
             width="420" />
      </a>
    </td>
  </tr>
  <tr>
    <td align="center">
      <a href="ss/ss3.png">
        <img src="ss/ss3.png"
             alt="NAVION UI Screenshot 3"
             width="420" />
      </a>
    </td>
    <td align="center">
      <a href="ss/ss4.png">
        <img src="ss/ss4.png"
             alt="NAVION UI Screenshot 4"
             width="420" />
      </a>
    </td>
  </tr>
  <tr>
    <td colspan="2" align="center">
      <a href="ss/ss5.png">
        <img src="ss/ss5.png"
             alt="NAVION UI Screenshot 5"
             width="420" />
      </a>
    </td>
  </tr>
</table>

<hr>




### Intelligent 3D Navigation & Constraint-Aware AI Agent

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Web_Application-000000?style=flat-square&logo=flask)
![Architecture](https://img.shields.io/badge/Architecture-Hybrid_Agentic-7C3AED?style=flat-square)
![LLM](https://img.shields.io/badge/LLM-GPT_OSS_20B-F55036?style=flat-square)
![Tests](https://img.shields.io/badge/Regression_Checkpoint-112_Passed-22C55E?style=flat-square)

NAVION is an intelligent, constraint-aware 3D navigation
system that translates natural-language instructions into
computationally validated navigation routes within modeled
three-dimensional environments.

It combines LLM-based instruction interpretation, structured
agent tool execution, deterministic spatial planning,
geometric validation and explainable route recommendations.

Originally developed for the Vavetek AI Software Development
Engineer take-home assignment, NAVION was subsequently extended
into an interactive navigation application with performance
optimization, execution observability and recruiter-facing
demonstration capabilities.

**Author:** Harshal Jadhav

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Solution](#solution)
- [Core Capabilities](#core-capabilities)
- [Application Interface](#application-interface)
- [System Architecture](#system-architecture)
- [Navigation Engine](#navigation-engine)
- [Technology Stack](#technology-stack)
- [Installation and Setup](#installation-and-setup)
- [Running the Web Application](#running-the-web-application)
- [Running the CLI](#running-the-cli)
- [Example Navigation Workflow](#example-navigation-workflow)
- [Original Assignment Demonstrations](#original-assignment-demonstrations)
- [Performance Benchmarks](#performance-benchmarks)
- [Testing](#testing)
- [Execution Observability](#execution-observability)
- [Technical Documentation](#technical-documentation)
- [Limitations](#limitations)
- [Future Scope](#future-scope)

---

## Problem Statement

Navigation through constrained environments requires more
than identifying a path between two coordinates.

A navigation system must account for:

- Physical obstacle geometry
- Minimum obstacle clearance
- Environmental boundaries
- Altitude limitations
- Maximum permitted travel distance
- Competing route-selection objectives
- Changes to navigation requirements
- Mathematically infeasible configurations

Traditional planning systems generally require explicitly
structured inputs. LLM-only systems can interpret flexible
instructions but cannot be relied upon to independently
establish geometric validity.

NAVION explores how these complementary capabilities can be
integrated into a controlled, explainable navigation agent.

## Solution

NAVION uses a hybrid architecture in which language models
interpret user intent, while deterministic algorithms perform
computational navigation operations.

The fundamental design principle is:

> AI interprets. Algorithms calculate. Validators decide.

Rather than trusting LLM-generated waypoint coordinates or
unsupported geometric conclusions, NAVION executes controlled
navigation tools and validates candidate routes against the
effective environment constraints.

## Core Capabilities

### Natural-Language Navigation

Describe navigation objectives using ordinary language.

Examples:

- Find three valid routes and recommend the shortest.
- Increase the minimum obstacle clearance to 1.5 meters.
- Limit the maximum altitude to 4 meters.
- Recommend the route with the greatest obstacle clearance.

### Custom 3D Environments

Create or import navigation environments containing spatial
bounds, start and goal coordinates, obstacles and constraints.

### Constraint-Aware Route Planning

Generate candidate routes while accounting for obstacle
clearance, environment boundaries, altitude restrictions
and maximum travel distance.

### Multiple Route Alternatives

Return up to three pairwise-distinct valid routes ranked
according to the active navigation preference.

### Session-Aware Refinement

Modify existing navigation requirements through successive
instructions without restating every unchanged constraint.

### Mathematical Infeasibility Detection

Establish supported mathematical infeasibility conditions
before unnecessary route-generation attempts.

### Explainable Recommendations

Present recommendation reasoning, alternative-route
comparisons, spatial strategy, constraint margins
and validation evidence.

### Execution Transparency

Inspect agent tool decisions, planning attempts, rejected
candidates, execution timing, API retries and reported
token consumption.

---

## Application Interface

NAVION provides an interactive browser-based interface
for creating, executing and evaluating navigation scenarios.

| Interface | Purpose |
|---|---|
| Dashboard | Project overview and navigation entry points |
| Scene Builder | Create or import custom 3D environments |
| Navigation Workspace | Submit natural-language instructions and visualize routes |
| Route Analysis | Compare route metrics, altitude profiles and constraint compliance |
| Execution Inspector | Inspect agent decisions, tool calls and validation evidence |
| Demonstration Page | Guided workflow and downloadable sample environments |

The interface includes route-result exports and detailed
execution exports for independent analysis.

---

## System Architecture

```mermaid
flowchart TD
    U[User]
    UI[Web Interface or CLI]
    APP[Application Layer]
    ORCH[Agent Orchestrator]
    LLM[LLM Client and Groq API]
    STATE[Session and Constraint State]
    CHECK[Mathematical Infeasibility Check]
    PLAN[Deterministic Route Generator]
    VAL[Geometric Route Validator]
    RANK[Distinctness and Ranking]
    FINAL[Deterministic Finalization]
    RESULT[Structured Result and Explanation]
    LOG[Execution Events and API Telemetry]

    U --> UI
    UI --> APP
    APP --> ORCH
    ORCH <--> LLM
    ORCH <--> STATE
    ORCH --> CHECK
    CHECK -->|Infeasibility proven| FINAL
    CHECK -->|No proof established| PLAN
    PLAN --> VAL
    VAL --> RANK
    RANK --> FINAL
    FINAL --> RESULT
    RESULT --> APP
    ORCH --> LOG
    VAL --> LOG
    LLM --> LOG
```

### Responsibility Separation

| Operation | Responsible Component |
|---|---|
| Natural-language interpretation | LLM |
| Navigation tool decisions | LLM and orchestrator |
| Constraint application | Deterministic engine |
| Route generation | Deterministic planner |
| Geometric calculations | Deterministic engine |
| Route validity | Deterministic validator |
| Mathematical infeasibility | Deterministic checks |
| Route ranking | Deterministic selection rules |
| Result finalization | Orchestrator and finalization guards |

For a detailed architectural explanation, see
[System Architecture](docs/ARCHITECTURE.md).

---

## Navigation Engine

### Environment Representation

Navigation environments contain:

- Inclusive three-dimensional bounds
- Start coordinates
- Goal coordinates
- Axis-aligned obstacle boxes
- Maximum altitude
- Maximum travel distance
- Required minimum obstacle clearance

All spatial measurements are expressed in metres.

### Route Generation

The navigation planner combines geometry-aware A* graph
search with obstacle-aware corridor and alternative-route
generation.

The engine supports multiple planning strategies.

| Strategy | Purpose |
|---|---|
| direct | Evaluate the direct start-to-goal path |
| shortest | Explore distance-efficient routes |
| clearance | Explore routes with greater obstacle clearance |
| diverse | Explore alternative route corridors |
| refined | Investigate more difficult navigation configurations |

### Route Validation

Candidate routes are evaluated computationally for:

1. Structural correctness
2. Obstacle collision and clearance
3. Environmental bounds
4. Altitude restriction
5. Maximum travel distance
6. Required start and goal positions

Route validation evaluates the geometric path segments,
not only the displayed waypoint positions.

### Route Ranking

Only valid candidates participate in route selection.

NAVION supports:

- Shortest-distance preference
- Maximum-clearance preference

Deterministic ranking and distinctness rules select the
recommended route and available alternatives.

### Execution Outcomes

| Status | Meaning |
|---|---|
| ok | Three distinct valid routes are available |
| partial | Some valid routes were obtained, but the full route requirement was not satisfied |
| infeasible | Mathematical infeasibility was conclusively established |
| not_found | No valid route was discovered within the permitted search |
| error | Execution failed due to an operational or processing error |

An unsuccessful search is not automatically considered
mathematical proof of infeasibility.

---

## Technology Stack

| Layer | Technology |
|---|---|
| Primary language | Python |
| Web backend | Flask |
| Frontend | HTML, CSS and JavaScript |
| LLM provider | Groq |
| LLM model | openai/gpt-oss-20b |
| Agent integration | OpenAI-compatible native tool calling |
| Spatial computation | Deterministic geometry algorithms |
| Planning | Geometry-aware graph search and candidate generation |
| Data representation | JSON |
| Output validation | JSON Schema |
| Environment configuration | python-dotenv |
| Testing | Python unittest |
| Profiling | Structured execution-event analysis |

The application was developed and tested using Python 3.13.5
on a Windows development environment.

A dedicated GPU is not required when using a hosted LLM.

---

## Installation and Setup

Download or clone the repository and open a terminal in
the project root.

### Windows

```cmd
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
```

### Linux or macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

The Windows commands represent the development workflow.
Compatibility with Linux and macOS has not been independently
verified through the complete final application test suite.

### LLM Configuration

Edit the local `.env` file.

```dotenv
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.groq.com/openai/v1
LLM_API_KEY=YOUR_GROQ_API_KEY
LLM_MODEL=openai/gpt-oss-20b
LLM_TIMEOUT=60
LLM_MAX_RETRIES=3
```

Replace `YOUR_GROQ_API_KEY` with your own API key.

Provider availability and API quotas depend on the active
provider account.

Do not commit the `.env` file or actual API credentials
to version control.

---

## Running the Web Application

From the project root, with the virtual environment activated:

```cmd
python app.py
```

Open the application in a browser:

    http://127.0.0.1:5050

The application runs as a local Flask web application.

### Recommended Evaluation Workflow

1. Open the demonstration page.
2. Download an available sample environment JSON.
3. Open Scene Builder and import the environment.
4. Load the environment into Navigation Workspace.
5. Enter a natural-language navigation instruction.
6. Select Run Agent.
7. Inspect the recommended and alternative routes.
8. Open Route Analysis.
9. Review constraint compliance and waypoint information.
10. Open Execution Inspector to inspect the agent's decisions.

The demonstration page provides guided instructions and
sample environments for convenient evaluation.

---

## Running the CLI

NAVION also retains the original command-line navigation
workflow.

```cmd
python run.py --scene datasets/case_a.json --request "Find three routes and recommend the shortest." --out result.json
```

### Command-Line Arguments

| Argument | Description |
|---|---|
| --scene | Input environment JSON |
| --request | Natural-language navigation instruction |
| --out | Destination result JSON |
| --session | Optional persistent CLI session file |

The CLI produces structured navigation output and retains
the original assignment-oriented execution interface.

A successfully written result can contain an infeasible,
not-found or handled error outcome. Process completion
does not by itself imply navigation success.

---

## Example Navigation Workflow

Consider a modeled warehouse environment containing
ten staggered obstacle racks.

### Environment Configuration

| Parameter | Value |
|---|---|
| Environment | staggered_warehouse_10_racks |
| Start | (2, 13, 2) |
| Goal | (58, 13, 2) |
| Obstacles | 10 |
| Maximum altitude | 4 m |
| Maximum travel distance | 85 m |
| Minimum obstacle clearance | 0.8 m |

### Request 1: Shortest Route

    Find three distinct valid routes and recommend the
    shortest route while satisfying all configured constraints.

Recorded recommended route:

| Metric | Result |
|---|---|
| Route length | 57.340 m |
| Minimum clearance | 0.8 m |
| Waypoints | 6 |
| Valid routes | 3 |
| Planning attempts | 1 |

### Request 2: Maximum Clearance

    Now recommend the route with the greatest obstacle
    clearance while preserving all remaining constraints.

Recorded recommended route:

| Metric | Result |
|---|---|
| Route length | 82 m |
| Minimum clearance | 3 m |
| Waypoints | 4 |
| Valid routes | 3 |
| Planning attempts | 1 |

### Request 3: Mathematical Infeasibility

    Reduce the maximum travel distance to 50 meters while
    preserving all remaining navigation constraints.

The straight-line start-to-goal distance is 56 metres.

Since 56 metres exceeds the maximum permitted distance of
50 metres, a feasible route cannot exist.

Recorded result:

| Metric | Result |
|---|---|
| Status | Infeasible |
| Valid routes | 0 |
| Planning attempts | 0 |
| Route generation calls | 0 |
| Logical LLM calls | 1 |

### Request 4: Increased Clearance

    Set the maximum travel distance to 85 meters, increase
    the required minimum obstacle clearance to 1.5 meters
    and recommend the shortest feasible route.

Recorded recommended route:

| Metric | Result |
|---|---|
| Route length | 57.881 m |
| Minimum clearance | 1.5 m |
| Peak altitude | 2 m |
| Waypoints | 7 |
| Valid routes | 3 |

The first three optimized benchmark requests shared an active
session. The increased-clearance benchmark was performed
after application restart using a new session.

The displayed results are recorded benchmark outcomes,
not hard-coded responses or guaranteed outputs for every
future execution.

---

## Original Assignment Demonstrations

The original assignment cases remain available through
the CLI.

Use a new session filename for each independent
demonstration sequence.

### Case A

```cmd
python run.py --scene datasets/case_a.json --request "Find three routes and recommend the shortest." --out results/result_A.json --session demo_session.json
```

### Case B — Constraint and Obstacle Modification

```cmd
python run.py --scene datasets/case_a.json --request "Use case B obstacles and limit altitude to 4 m." --out results/result_B.json --session demo_session.json
```

### Case B — Maximum Clearance

```cmd
python run.py --scene datasets/case_a.json --request "Now find the route with the greatest clearance among the feasible routes." --out results/result_B_clearance.json --session demo_session.json
```

### Case C — Infeasible Environment

```cmd
python run.py --scene datasets/case_c.json --request "Find three valid routes and recommend the shortest." --out results/result_C.json
```

The first three commands intentionally use the same CLI
session file. Case C is an independent navigation request.

---

## Performance Benchmarks

NAVION was profiled and optimized to reduce unnecessary
agent operations without weakening deterministic navigation
validation.

### Implemented Optimizations

- Mathematical infeasibility prechecks
- Dynamic tool-schema availability
- System prompt refinement
- Context compaction and deduplication
- Deterministic result finalization
- Bounded provider retry handling
- API token-usage telemetry

### Observed Execution Performance

| Benchmark | Original | Optimized | Time Reduction |
|---|---:|---:|---:|
| Shortest route | 35.540 s | 5.983 s | 83.2% |
| Increased clearance | 41.920 s | 4.881 s | 88.4% |
| Mathematical infeasibility | Approx. 73 s | 5.751 s | Approx. 92.1% |
| Maximum clearance | 9.491 s | 29.852 s | Increased latency |

The maximum-clearance benchmark encountered provider
rate-limit retries, resulting in increased execution duration.

### Result Quality

- Shortest-route benchmark: identical returned route objects.
- Maximum-clearance benchmark: identical returned route objects.
- Increased-clearance benchmark: identical displayed
  recommended-route metrics.
- Mathematical infeasibility: correct proof with zero
  new planning attempts.

Alternative routes can differ when session history and
available candidates differ.

### Optimized API Usage

| Benchmark | Logical LLM Calls | Reported Tokens |
|---|---:|---:|
| Shortest route | 2 | 7618 |
| Maximum clearance | 3 | 12174 |
| Mathematical infeasibility | 1 | 3795 |
| Increased clearance | 2 | 6903 |

These results describe individual observed executions.
They are not statistical averages or guaranteed speedups.

Historical baseline token telemetry was incomplete, so
an exact historical token-consumption reduction cannot
be established.

See the complete
[Performance Optimization Report](docs/PERFORMANCE.md).

---

## Testing

Run the automated regression suite:

```cmd
python -m unittest discover -s tests -p "test_*.py" -v
```

Recorded regression checkpoint:

    Ran 112 tests
    OK

The test suite covers areas including:

- Geometric calculations
- Route generation and validation
- Constraint handling
- Route ranking and distinctness
- Mathematical infeasibility
- Agent orchestration
- Session behavior
- Error and retry handling
- Result explanations
- Web application behavior

Automated testing uses controlled responses where external
LLM behavior must be simulated, reducing the need for live
API requests during regression verification.

---

## Execution Observability

NAVION includes an execution inspector and an offline
performance profiling utility.

Recorded execution evidence can include:

- Tool execution sequences
- Planning attempts
- Candidate validation records
- Rejected-route evidence
- Mathematical infeasibility proofs
- Logical LLM calls
- HTTP request attempts
- API retry events
- Reported token usage
- Operation-level execution durations

### Offline Performance Profiling

After exporting an execution JSON, run:

```cmd
python scripts/profile_execution.py "performance_optimized\optimized_shortest.json"
```

The profiler analyses the exported execution record without
making additional LLM API requests.

---

## Technical Documentation

| Document | Description |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | System layers, tool execution and navigation lifecycle |
| [Design Decisions](docs/DESIGN_DECISIONS.md) | Architectural decisions, alternatives and trade-offs |
| [Performance Report](docs/PERFORMANCE.md) | Benchmark evidence, profiling and optimization results |

The documentation describes both implemented capabilities
and relevant technical limitations.

---

## Limitations

NAVION is a modeled-environment navigation planning system.

Current system boundaries include:

- No guarantee of globally optimal navigation routes.
- Dependence on the fidelity of user-provided geometry.
- Bounded planning and execution budgets.
- Dependence on external LLM availability and rate limits.
- Potential variation in model tool-selection behavior.
- Session-history-dependent alternative-route availability.
- No real-time sensor integration or physical vehicle control.
- No real-world autonomous navigation safety certification.
- No established production-scale concurrency guarantees.

Route validity refers to the implemented computational
model and its configured constraints.

---

## Future Scope

Potential future extensions include:

- Additional deterministic planning strategies
- Dynamic obstacle representation
- Expanded navigation benchmark environments
- More comprehensive mathematical feasibility checks
- Provider-aware API request scheduling
- Session recovery across application restarts
- Controlled concurrent-user evaluation
- Additional performance and route-diversity benchmarks
- Integration with simulation environments

These are future possibilities rather than claims of
currently implemented features.

---

## Author

**Harshal Jadhav**

Artificial Intelligence & Data Science Engineering Student

Interests:

- Software Engineering
- Artificial Intelligence
- Agentic Systems
- Algorithm Design
- Applied Machine Learning

---

## Acknowledgement

NAVION originated as a navigation-agent engineering assignment
for Vavetek AI and was extended into an interactive,
constraint-aware navigation application.

The project demonstrates the integration of language-model
reasoning, deterministic algorithms, structured execution,
software testing and performance engineering.

---

<p align="center">
  <strong>NAVION — Intelligent navigation through measurable,
  explainable decisions.</strong>
</p>