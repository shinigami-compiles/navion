# NAVION — System Architecture

## 1. Architectural Overview

NAVION is a hybrid agentic navigation system designed to
translate natural-language instructions into validated
three-dimensional navigation routes within explicitly
modeled environments.

The architecture separates language understanding from
geometric computation and constraint enforcement.

The LLM interprets intent and participates in tool selection.
Deterministic Python components calculate, validate and rank
routes, establish mathematical infeasibility and enforce
execution termination conditions.

This separation ensures that an LLM-generated decision does
not independently determine whether a navigation route is valid.

## 2. High-Level System Architecture

```mermaid
flowchart TD
    U[User or Evaluator]

    subgraph Presentation[Presentation Layer]
        SB[Scene Builder]
        NW[Navigation Workspace]
        RA[Route Analysis]
        EI[Execution Inspector]
        DM[Demonstration Page]
    end

    subgraph Application[Application Layer]
        API[Flask Application]
        SESSION[Session Management]
        EXPORT[JSON Export]
    end

    subgraph Intelligence[Agent Intelligence Layer]
        ORCH[Agent Orchestrator]
        PROMPT[System Prompt]
        CTX[Context Management]
        TOOLS[Dynamic Tool Availability]
        CLIENT[LLM Client]
    end

    subgraph Deterministic[Deterministic Navigation Layer]
        CON[Constraint Management]
        INF[Infeasibility Detection]
        GEN[Route Generation]
        VAL[Route Validation]
        RANK[Route Ranking and Selection]
        FIN[Result Finalization]
        EXP[Result Explanation]
    end

    subgraph Observability[Observability Layer]
        LOG[Execution Events]
        TEL[API Telemetry]
        PROF[Performance Profiler]
    end

    GROQ[Groq LLM API]

    U --> Presentation
    Presentation <--> API
    API <--> SESSION
    API --> ORCH
    PROMPT --> ORCH
    CTX --> ORCH
    TOOLS --> ORCH
    ORCH <--> CLIENT
    CLIENT <--> GROQ

    ORCH --> CON
    CON --> INF
    ORCH --> GEN
    GEN --> VAL
    VAL --> RANK
    RANK --> FIN
    INF --> FIN
    FIN --> EXP
    EXP --> API

    ORCH --> LOG
    CLIENT --> TEL
    LOG --> EXPORT
    TEL --> EXPORT
    API --> EXPORT
    EXPORT --> PROF
```

## 3. Architectural Layers

### 3.1 Presentation Layer

The presentation layer provides an interactive interface for
environment creation, natural-language navigation requests,
three-dimensional route visualization and result inspection.

Primary responsibilities:

- Environment definition and JSON import
- Start and goal configuration
- Obstacle visualization
- Natural-language instruction submission
- Recommended and alternative route visualization
- Route metric comparison
- Constraint-compliance inspection
- Execution-event inspection
- Demonstration and sample testing

The presentation layer does not determine route validity.

### 3.2 Application Layer

The Flask application coordinates interactions between the
web interface, navigation engine and session state.

Primary responsibilities:

- Processing application requests
- Managing navigation sessions
- Loading environment definitions
- Initiating agent execution
- Returning structured navigation results
- Providing result and execution exports

### 3.3 Agent Intelligence Layer

The intelligence layer manages interactions with the
OpenAI-compatible LLM provider.

The LLM is responsible for interpreting natural-language
instructions and participating in navigation tool decisions.

The orchestrator is responsible for:

- Managing agent execution
- Maintaining execution state
- Controlling available tools
- Processing native tool calls
- Performing deterministic feasibility prechecks
- Enforcing planning and retry limits
- Recovering from supported execution failures
- Finalizing results when termination conditions are met

The LLM is not treated as the source of truth for geometric
calculations or route-validation outcomes.

### 3.4 Deterministic Navigation Layer

The deterministic navigation layer is responsible for
computational navigation operations.

Its responsibilities include:

- Applying and validating constraint updates
- Generating candidate routes
- Calculating route lengths
- Evaluating obstacle clearance
- Checking environmental bounds
- Checking altitude restrictions
- Checking maximum travel distance
- Selecting pairwise-distinct valid routes
- Ranking candidates according to the active preference
- Establishing mathematical infeasibility
- Producing structured navigation results

Candidate routes must satisfy the implemented modeled
constraints before they can appear as valid results.

### 3.5 Observability Layer

The observability layer records execution evidence.

Recorded information includes:

- LLM decisions and selected tools
- Tool execution results
- Candidate validation outcomes
- Planning attempts
- Rejected-route evidence
- Constraint updates
- Mathematical infeasibility proofs
- Logical LLM calls
- HTTP request attempts
- Provider retry events
- Reported token consumption
- Execution durations

Exported execution records can be analysed independently
using the performance profiler.

## 4. Navigation Execution Lifecycle

```mermaid
flowchart TD
    A[Load or create environment]
    B[Submit natural-language instruction]
    C[Initialize task from session state]
    D[LLM interprets instruction]
    E[Apply validated constraint updates]
    F[Revalidate inherited candidates]
    G[Deterministic feasibility precheck]
    H{Mathematically infeasible?}
    I[Record infeasibility proof]
    J[Select planning strategy]
    K[Generate candidate routes]
    L[Deterministic route validation]
    M[Rank and select distinct valid routes]
    N{Termination conditions satisfied?}
    O{Can execution continue?}
    P[Finalize supported outcome]
    Q[Generate result explanation]
    R[Update session state]
    S[Display results and execution evidence]

    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
    G --> H

    H -->|Yes| I
    I --> P

    H -->|No proof established| J
    J --> K
    K --> L
    L --> M
    M --> N

    N -->|Yes| P
    N -->|No| O
    O -->|Yes| J
    O -->|No| P

    P --> Q
    Q --> R
    R --> S
```

The diagram represents the primary logical execution path.
Additional recovery and error-handling branches may occur
depending on model responses, provider failures and task state.

## 5. Agent Tool Interface

NAVION exposes controlled navigation operations through
the agent tool interface.

| Tool | Responsibility |
|---|---|
| get_task_state | Retrieve the current task state |
| update_constraints | Apply validated navigation changes |
| check_infeasibility | Evaluate supported mathematical infeasibility conditions |
| generate_routes | Execute a candidate-generation strategy |
| rank_routes | Evaluate and rank available valid routes |
| finalize_result | Finalize a supported navigation outcome |

Tool availability is dynamically filtered according to
execution state.

The controller can perform certain deterministic operations
directly when their existing execution conditions are satisfied,
avoiding unnecessary LLM decision cycles.

## 6. LLM and Deterministic Responsibility Separation

| Operation | Responsible Component |
|---|---|
| Natural-language understanding | LLM |
| User intent interpretation | LLM |
| Constraint-change identification | LLM |
| Agent tool decisions | LLM and orchestrator |
| Constraint update validation | Deterministic engine |
| Route generation | Deterministic engine |
| Route length calculation | Deterministic engine |
| Obstacle clearance calculation | Deterministic engine |
| Route validity | Deterministic validator |
| Mathematical infeasibility proof | Deterministic engine |
| Route ranking | Deterministic engine |
| Execution termination | Orchestrator and finalization rules |
| Result explanation | Recorded execution evidence |

The central architectural principle is:

> Language interpretation is probabilistic.
> Navigation validity is determined computationally.

## 7. Route Validation Pipeline

```mermaid
flowchart TD
    A[Candidate route]
    B[Structural validation]
    C[Geometric metric calculation]
    D[Obstacle clearance check]
    E[Environment bounds check]
    F[Altitude restriction check]
    G[Distance restriction check]
    H{All required checks passed?}
    I[Valid candidate pool]
    J[Rejected-route evidence]
    K[Preference-based ranking]
    L[Distinct route selection]

    A --> B
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
    G --> H

    H -->|Yes| I
    H -->|No| J
    I --> K
    K --> L
```

This diagram illustrates the logical validation requirements.
Malformed candidates may be rejected before geometric
evaluation is completed.

Rejected candidates do not become valid recommendations.

When rejection evidence is available, the relevant failed
constraint checks are retained for execution analysis.

## 8. Session-Aware Navigation

NAVION supports sequential refinement of navigation requests
within an active session.

For example:

Initial request:

    Find three valid routes and recommend the shortest route.

Follow-up request:

    Increase the minimum obstacle clearance to 1.5 meters
    while preserving the remaining constraints.

Subsequent request:

    Recommend the route with the greatest obstacle clearance.

The session model provides continuity through:

- Current environment
- Applied navigation constraints
- Current route preference
- Previously valid route candidates
- Recorded request history

Inherited candidates are revalidated rather than trusting
their historical validation results.

```mermaid
flowchart LR
    A[Previous session state]
    B[New instruction]
    C[Constraint interpretation]
    D[Apply changes]
    E[Revalidate candidates]
    F[Navigation execution]
    G[Updated session state]

    A --> C
    B --> C
    C --> D
    D --> E
    E --> F
    F --> G
```

Session history can affect candidate availability and
alternative-route selection.

Previously rejected candidates are not necessarily retained
for reuse in subsequent requests.

A newly initialized session does not automatically contain
the execution history of an earlier session.

## 9. Mathematical Infeasibility Handling

NAVION distinguishes conclusively proven mathematical
infeasibility from unsuccessful candidate searches.

For example:

- Start position: (2, 13, 2)
- Goal position: (58, 13, 2)
- Straight-line distance: 56 metres
- Maximum permitted travel distance: 50 metres

Every possible route must have a length greater than or equal
to the straight-line separation between its endpoints.

Since the permitted distance is less than this lower bound,
the navigation request is mathematically infeasible.

```mermaid
flowchart TD
    A[Apply navigation constraints]
    B[Evaluate mathematical lower bound]
    C{Lower bound exceeds distance limit?}
    D[Produce infeasibility proof]
    E[Evaluate other supported checks]
    F{Infeasibility proven?}
    G[Finalize infeasible result]
    H[Continue route planning]

    A --> B
    B --> C
    C -->|Yes| D
    D --> G
    C -->|No| E
    E --> F
    F -->|Yes| G
    F -->|No| H
```

The absence of a mathematical infeasibility proof does not
guarantee that a feasible route exists.

If a proof is established before route generation, unnecessary
planning attempts can be avoided.

## 10. Navigation Result States

| State | Meaning |
|---|---|
| Success | Required valid route results were obtained |
| Partial | Some valid results were obtained but the full result requirement was not satisfied |
| Infeasible | Mathematical infeasibility was established |
| Not found | The planning process did not discover a valid route within its permitted search |
| Error | Execution could not complete due to an operational or processing failure |

A search failure must not be incorrectly represented as
proof that no possible route exists.

## 11. Optimized Execution Control

The optimized architecture reduces unnecessary LLM decisions
while retaining deterministic navigation responsibilities.

```mermaid
sequenceDiagram
    participant U as User
    participant W as Web Application
    participant O as Orchestrator
    participant L as LLM
    participant D as Deterministic Engine

    U->>W: Submit navigation instruction
    W->>O: Initialize navigation task
    O->>L: Interpret instruction using available tools
    L-->>O: Constraint update tool call
    O->>D: Apply and validate constraints
    O->>D: Check mathematical infeasibility

    alt Infeasibility proven
        D-->>O: Mathematical proof
        O->>D: Finalize infeasible result
    else Planning required
        O->>L: Request next relevant tool decision
        L-->>O: Route generation tool call
        O->>D: Generate and validate candidates
        D-->>O: Candidate and validation results
        alt Termination conditions satisfied
            O->>D: Finalize result directly
        else Additional planning required
            O->>O: Continue bounded agent execution
        end
    end

    O-->>W: Structured result and execution evidence
    W-->>U: Routes, explanation and analysis
```

A straightforward successful execution can complete with
two logical LLM calls.

A conclusively infeasible request can complete with one
logical LLM call when the deterministic precheck establishes
the required proof.

More complex requests can require additional decisions
or planning attempts.

## 12. Explanation Architecture

Result explanations communicate information derived from
the modeled environment and recorded execution evidence.

Explanation sections can include:

- Session Updates
- Environment Assessment
- Recommendation Reasoning
- Spatial Route Strategy
- Alternative Route Comparison
- Constraint Compliance
- Clearance and Boundary Considerations
- Planning and Validation Insights
- Mathematical Infeasibility

Sections are included according to the available information
and navigation outcome.

The explanation distinguishes reported measurements,
configured requirements and available constraint margins.

## 13. Error Handling and Execution Boundaries

The architecture includes mechanisms for:

- Invalid environment input
- Invalid constraint changes
- Unsupported or missing tool calls
- Provider request failures
- HTTP rate-limit responses
- Retry-budget enforcement
- Planning-budget enforcement
- Mathematical infeasibility
- Insufficient valid-route availability

Provider failures remain operational errors and are not
treated as mathematical navigation infeasibility.

The planning-attempt budget and API retry behavior represent
separate execution-control concerns.

## 14. Architectural Strengths

- Separation of probabilistic and deterministic operations
- Stateful natural-language navigation refinement
- Computational route validation
- Constraint-aware candidate ranking
- Mathematical infeasibility detection
- Controlled agent execution
- Observable API consumption
- Structured execution evidence
- Explainable navigation recommendations
- Independent performance profiling
- Automated regression testing

## 15. System Boundaries

NAVION operates on explicitly modeled environments and
configured navigation constraints.

The system does not claim:

- Guaranteed globally optimal routes
- Real-time physical obstacle detection
- Autonomous vehicle control
- Continuous sensor-based localization
- Guaranteed external LLM availability
- Physical deployment safety certification

Its primary purpose is intelligent, explainable and
constraint-aware navigation planning within modeled
three-dimensional environments.

## 16. Related Documentation

- [Performance Optimization Report](PERFORMANCE.md)

## 17. Summary

NAVION demonstrates an agentic software architecture in which
LLM-based intent interpretation is integrated with deterministic
navigation algorithms, controlled tool execution, session-aware
constraint management and observable validation evidence.

The architecture prioritizes correctness under modeled
constraints, explainability, bounded execution and measurable
performance rather than unrestricted LLM autonomy.