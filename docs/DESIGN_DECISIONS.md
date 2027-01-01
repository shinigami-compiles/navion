# NAVION — Technical Design Decisions

## 1. Introduction

NAVION was designed as a hybrid agentic navigation system
that combines natural-language understanding with
deterministic spatial computation.

This document describes the major engineering decisions
behind the system, the alternatives considered, the reasons
for choosing the current architecture and the associated
limitations.

## 2. Design Principles

The system follows these core principles:

- AI interprets; deterministic computation validates.
- Constraints take precedence over route preferences.
- Mathematical evidence takes precedence over speculation.
- Execution must remain bounded and observable.
- Recommendations must be supported by measurable results.
- Optimization must preserve navigation correctness.

---

## 3. ADR-001: Hybrid Agentic Architecture

**Status:** Accepted

### Context

An LLM can interpret flexible natural-language navigation
instructions, but its generated coordinates, calculations
and geometric conclusions cannot be assumed to be correct.

### Alternatives Considered

1. Fully LLM-generated navigation.
2. Fully deterministic navigation with predefined inputs.
3. Hybrid LLM and deterministic navigation.

### Decision

Use an LLM for intent interpretation and tool selection,
while deterministic Python components perform route
generation, validation, ranking and mathematical checks.

### Rationale

- Supports flexible natural-language instructions.
- Avoids relying on LLM-generated geometric conclusions.
- Enables independently testable navigation operations.
- Produces evidence-backed route recommendations.
- Separates reasoning failures from computational failures.

### Trade-offs

- Requires an additional orchestration layer.
- Requires explicit tool contracts.
- Introduces external LLM dependency.
- Increases architectural complexity compared with a
  purely deterministic application.

---

## 4. ADR-002: Structured Tool-Based Execution

**Status:** Accepted

### Context

Allowing a model to directly modify application state or
generate unrestricted execution instructions can produce
unpredictable behavior.

### Decision

Expose controlled navigation operations through structured
native tool calls and validated arguments.

### Rationale

- Establishes explicit execution boundaries.
- Decouples language interpretation from implementation.
- Enables argument and state validation.
- Supports detailed tool-level logging.
- Facilitates automated testing.

### Trade-offs

- Requires model support for native tool calling.
- Tool schemas contribute to request size.
- Models can occasionally omit or incorrectly select tools.
- Recovery logic is required for unsupported responses.

---

## 5. ADR-003: Deterministic Route Validation

**Status:** Accepted

### Context

A generated route is not necessarily a valid navigation route.

Its suitability depends on obstacle clearance, environment
bounds, altitude limitations, maximum travel distance and
structural correctness.

### Decision

Validate navigation candidates computationally before
including them in the valid candidate pool.

### Rationale

- Prevents unchecked candidates from becoming recommendations.
- Makes validation independent of model confidence.
- Provides reproducible constraint evaluations.
- Enables rejected-route analysis.
- Supports evidence-backed explanations.

### Trade-offs

- Candidate validation introduces computational overhead.
- Correctness depends on the implemented geometric model.
- Modeled validity does not constitute physical safety
  certification.

---

## 6. ADR-004: Multiple Distinct Route Alternatives

**Status:** Accepted

### Context

Returning only one route limits the evaluator's ability to
compare navigation trade-offs and alternative strategies.

### Decision

Aim to return up to three pairwise-distinct valid routes,
ranked according to the active navigation preference.

### Rationale

- Enables comparative navigation analysis.
- Makes recommendation reasoning more transparent.
- Supports changing user preferences.
- Provides alternative choices within modeled constraints.

### Trade-offs

- Additional candidates require computation and validation.
- Some environments may not support three distinct routes.
- Candidate diversity depends on the implemented search
  and distinctness-selection rules.

The system does not fabricate additional routes to satisfy
the desired result count.

---

## 7. ADR-005: Constraints and Preferences Separation

**Status:** Accepted

### Context

A hard navigation requirement and a route-selection preference
represent different types of user intent.

For example, minimum obstacle clearance determines whether
a route is valid, whereas shortest distance determines which
valid route is preferred.

### Decision

Separate mandatory navigation constraints from route-ranking
preferences.

### Rationale

- Prevents preference optimization from overriding constraints.
- Supports shortest-distance and maximum-clearance objectives.
- Makes recommendation reasoning explicit.
- Enables independent validation and ranking.

### Trade-offs

- Changing requirements can invalidate existing candidates.
- Different preferences can produce different recommendations.
- Ranking is limited to available valid candidates.

---

## 8. ADR-006: Session-Aware Constraint Refinement

**Status:** Accepted

### Context

Users frequently modify only part of an existing navigation
request rather than restating every environmental constraint.

### Decision

Maintain session state and preserve unchanged constraints
unless an instruction explicitly modifies them.

Previously available candidates are revalidated against
updated constraints.

### Rationale

- Supports conversational navigation refinement.
- Avoids repetitive user input.
- Preserves relevant environment information.
- Enables comparison between successive instructions.
- Allows reuse of previously valid candidates.

### Trade-offs

- Session history can affect available alternative routes.
- Constraint changes may require candidate revalidation.
- Newly initialized sessions do not automatically inherit
  earlier session history.
- Previously rejected candidates are not necessarily retained
  for future reuse.

---

## 9. ADR-007: Mathematical Infeasibility Detection

**Status:** Accepted

### Context

Some navigation requests are mathematically impossible,
regardless of the route-generation strategy.

Repeated route generation cannot resolve a conclusively
infeasible configuration.

### Decision

Perform deterministic mathematical feasibility checks
before unnecessary route-generation attempts.

### Rationale

- Prevents avoidable planning operations.
- Reduces unnecessary LLM decisions.
- Provides explicit mathematical evidence.
- Distinguishes proven infeasibility from search failure.

### Example

If the straight-line separation between start and goal is
56 metres and the maximum permitted travel distance is
50 metres, every possible route violates the distance limit.

The request can therefore be classified as infeasible without
performing new route generation.

### Trade-offs

Supported mathematical checks cannot establish the feasibility
or infeasibility of every possible environment configuration.

Failure to establish an infeasibility proof must not be
interpreted as proof that a feasible route exists.

---

## 10. ADR-008: Bounded Agent Execution

**Status:** Accepted

### Context

An agent that repeatedly requests tools without meaningful
progress can consume excessive API resources and execution time.

### Decision

Enforce explicit planning limits, agent execution limits,
retry budgets and finalization conditions.

### Rationale

- Prevents unbounded execution loops.
- Provides predictable execution boundaries.
- Improves external API resource management.
- Allows partial or unsuccessful results to be represented
  explicitly.

### Trade-offs

- A bounded search may terminate before discovering a route.
- Complex requests may require more computation than allowed.
- Search exhaustion does not prove mathematical infeasibility.

---

## 11. ADR-009: Dynamic Tool Availability

**Status:** Accepted

### Context

Sending every available tool during every execution step
increases context size and exposes irrelevant decisions.

### Decision

Filter tool availability according to the current
execution state.

### Rationale

- Reduces unnecessary tool-schema transmission.
- Limits irrelevant tool choices.
- Makes state-dependent execution more explicit.
- Can reduce avoidable decision cycles.

### Trade-offs

- Tool availability requires accurate state evaluation.
- Incorrect filtering could prevent required operations.
- Additional regression testing is necessary.

---

## 12. ADR-010: Deterministic Finalization

**Status:** Accepted

### Context

Once the required result and termination conditions are
satisfied, another LLM decision may add latency without
providing meaningful navigation improvements.

### Decision

Allow the orchestrator to finalize supported results directly
when the existing deterministic termination guards are met.

### Rationale

- Avoids unnecessary finalization-related API calls.
- Reduces execution latency in suitable requests.
- Preserves computational control over result completion.
- Reduces dependence on model-generated termination decisions.

### Trade-offs

- Finalization conditions must be carefully defined.
- Premature termination could reduce result completeness.
- Complex requests may require additional planning before
  finalization becomes appropriate.

---

## 13. ADR-011: Provider and Model Selection

**Status:** Accepted

### Context

NAVION requires an LLM capable of interpreting navigation
instructions and participating in structured tool execution.

### Decision

Use the Groq OpenAI-compatible API with:

    openai/gpt-oss-20b

### Rationale

- Supports the existing LLM client architecture.
- Demonstrated successful execution of navigation instructions.
- Supports the project's native tool-based workflow.
- Avoids introducing model changes during performance
  optimization and regression verification.

### Trade-offs

- External service availability is outside application control.
- Provider rate limits can affect execution latency.
- Model responses may occasionally omit a required tool call.
- Model behavior and provider compatibility may change.

The current model was retained to preserve verified behavior,
not because it was proven superior to every alternative model.

---

## 14. ADR-012: API Efficiency Without Removing Validation

**Status:** Accepted

### Context

Initial execution profiling identified LLM calls, repeated
context transmission and retries as important contributors
to execution latency.

### Decision

Optimize the orchestration and API interaction layers while
preserving deterministic route generation and validation.

Implemented approaches include:

- System prompt refinement
- Context compaction
- Conditional context deduplication
- Dynamic tool availability
- Mathematical infeasibility prechecks
- Deterministic finalization

### Rationale

- Reduces unnecessary agent operations.
- Preserves the navigation engine's responsibilities.
- Supports evidence-based performance comparisons.
- Avoids optimizing by weakening validation requirements.

### Trade-offs

- Prompt changes can influence model behavior.
- Context compaction must preserve relevant information.
- Performance depends partly on external provider conditions.
- Not every request will experience lower latency.

See PERFORMANCE.md for benchmark evidence and limitations.

---

## 15. ADR-013: Bounded Rate-Limit Recovery

**Status:** Accepted

### Context

External LLM providers can reject requests because of
rate limits or temporary operational failures.

### Decision

Use bounded retry handling with exponential backoff and
provider-supplied retry guidance where available.

Long provider-requested delays can result in an explicit
failure rather than indefinite automatic waiting.

### Rationale

- Prevents uncontrolled retry loops.
- Respects provider-requested waiting periods.
- Improves failure transparency.
- Distinguishes provider failures from navigation failures.

### Trade-offs

- Retries can significantly increase execution duration.
- Rate-limit restrictions cannot be eliminated by the client.
- Some requests may require manual resubmission.

The application does not classify API failures as
mathematical navigation infeasibility.

---

## 16. ADR-014: Evidence-Based Explainability

**Status:** Accepted

### Context

A route recommendation alone is insufficient for evaluating
why the navigation system selected a particular result.

### Decision

Present structured explanations derived from recorded
navigation measurements, constraint checks, ranking outcomes
and execution evidence.

### Rationale

- Makes recommendations auditable.
- Communicates measurable constraint margins.
- Enables comparison between alternative routes.
- Explains mathematical infeasibility.
- Avoids relying solely on unsupported model-generated claims.

### Trade-offs

- Explanation quality depends on available execution evidence.
- Reported metrics may be rounded for presentation.
- The explanation cannot establish guarantees beyond the
  implemented modeled constraints.

---

## 17. ADR-015: Execution Telemetry and Offline Profiling

**Status:** Accepted

### Context

Application response time alone cannot identify whether a
performance problem originates from route generation,
LLM reasoning, HTTP retries or other operations.

### Decision

Record structured execution events and provider telemetry,
and support offline analysis through an execution profiler.

### Rationale

- Enables operation-level bottleneck identification.
- Separates logical LLM calls from physical HTTP attempts.
- Supports reported token-usage analysis.
- Allows historical execution comparison.
- Avoids consuming additional API quota during profiling.

### Trade-offs

- Detailed event recording increases export size.
- Some provider telemetry may be unavailable.
- Historical exports may contain incomplete measurements.
- Single-run comparisons cannot establish statistical
  performance guarantees.

---

## 18. ADR-016: JSON-Based Environment Representation

**Status:** Accepted

### Context

Navigation environments require structured definitions of
spatial bounds, obstacles, endpoints and navigation constraints.

### Decision

Support JSON-based environment definitions and structured
navigation-result exports.

### Rationale

- Enables reproducible test scenarios.
- Supports custom environment definitions.
- Separates environment data from navigation instructions.
- Facilitates automated testing.
- Allows independent inspection of navigation results.

### Trade-offs

- Environment definitions must follow supported input structures.
- Users may need assistance creating custom scenarios.
- JSON geometry represents a simplified modeled environment
  rather than a complete physical-world representation.

---

## 19. ADR-017: Flask-Based Web Application

**Status:** Accepted

### Context

The navigation engine requires an accessible interface for
demonstration, environment creation and result interpretation.

### Decision

Integrate the Python navigation backend with a Flask web
application and browser-based visualization.

### Rationale

- Reuses the existing Python navigation implementation.
- Provides an accessible evaluator-facing interface.
- Avoids unnecessary distributed-service complexity.
- Supports interactive route visualization and inspection.

### Trade-offs

- The project is not designed as a distributed navigation
  service.
- Application deployment and session behavior depend on
  the chosen runtime configuration.
- High-concurrency production behavior has not been
  established through load testing.

---

## 20. ADR-018: Automated Regression Verification

**Status:** Accepted

### Context

Changes to orchestration, validation, explanation generation
or API handling can introduce unexpected regressions.

### Decision

Maintain automated regression tests alongside execution
benchmarks and manual application verification.

### Rationale

- Detects unintended behavior changes.
- Supports incremental optimization.
- Enables repeatable verification.
- Reduces dependence on manual live API testing.
- Improves confidence in maintained behavior.

### Trade-offs

- Automated tests cover defined scenarios rather than
  every possible navigation problem.
- Successful regression tests do not guarantee identical
  external model responses.
- Live provider behavior requires separate verification.

The recorded regression checkpoint is 112 passing tests.

---

## 21. Summary of Engineering Trade-offs

| Decision | Primary Benefit | Primary Trade-off |
|---|---|---|
| Hybrid architecture | Computational correctness | Orchestration complexity |
| Native tools | Structured execution | Model compatibility dependency |
| Deterministic validation | Constraint enforcement | Validation computation |
| Multiple routes | Comparative analysis | Candidate-generation cost |
| Stateful navigation | Conversational continuity | History-dependent candidates |
| Infeasibility precheck | Avoided computation | Limited proof coverage |
| Bounded execution | Controlled resource usage | Search incompleteness |
| Dynamic tools | Smaller relevant context | State-management complexity |
| Direct finalization | Fewer LLM decisions | Strict termination guards |
| External LLM | Flexible interpretation | Rate limits and availability |
| Context optimization | Reduced redundant context | Potential reasoning regressions |
| Retry handling | Improved failure recovery | Additional latency |
| Explainability | Transparent recommendations | Evidence dependency |
| Telemetry | Performance observability | Larger execution exports |
| JSON representation | Reproducible environments | Schema requirements |
| Flask interface | Accessible demonstration | Unverified production scaling |
| Regression testing | Repeatable verification | Finite scenario coverage |

## 22. Future Architecture Considerations

Potential future extensions include:

- Broader navigation benchmark environments
- Additional deterministic planning strategies
- Enhanced candidate diversity evaluation
- More comprehensive feasibility checks
- Provider-aware request scheduling
- Persistent session recovery across application restarts
- Controlled concurrent-user evaluation
- Improved performance benchmark automation

These are potential extensions, not claims of existing
implemented functionality.

## 23. Conclusion

NAVION prioritizes a controlled combination of artificial
intelligence and deterministic software engineering.

The architectural decisions emphasize computational
validation, explicit execution boundaries, explainability,
state-aware navigation and measurable performance.

The system intentionally avoids treating LLM confidence
as proof of navigation correctness.

## Related Documentation

- [System Architecture](ARCHITECTURE.md)
- [Performance Optimization Report](PERFORMANCE.md)