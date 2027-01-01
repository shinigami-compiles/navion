# NAVION — Performance Optimization Report

## Overview

NAVION uses a hybrid agentic architecture in which a Large
Language Model interprets natural-language navigation
instructions, while deterministic components perform route
generation, geometric validation, ranking, infeasibility
detection and result finalization.

The optimization objective was to reduce unnecessary API
requests, token consumption and execution latency without
compromising navigation correctness or explainability.

## Optimization Objectives

- Reduce unnecessary LLM decision cycles.
- Minimize repeated context transmission.
- Detect mathematically infeasible requests before planning.
- Preserve deterministic constraint validation.
- Maintain route-ranking behavior and result explainability.
- Improve provider rate-limit handling and observability.

## Implemented Optimizations

### 1. Deterministic Infeasibility Precheck

The controller evaluates mathematical infeasibility after
constraint interpretation and before route generation.

When infeasibility is conclusively established, unnecessary
planning attempts and additional LLM calls are avoided.

### 2. Dynamic Tool Availability

Available tools are filtered according to the current execution
state, reducing unnecessary tool-schema transmission and
restricting decisions to relevant operations.

### 3. System Prompt Optimization

The system prompt was refined to reduce redundant instructions
while preserving navigation rules, tool contracts, constraint
handling and execution requirements.

### 4. Context Compaction

Repeated execution-context fields are compacted or conditionally
deduplicated to reduce unnecessary message payload size.

### 5. Deterministic Finalization

When the existing termination conditions are satisfied, the
controller finalizes the navigation result without requesting
an additional LLM decision.

### 6. Rate-Limit and Retry Handling

Provider retry instructions are respected. Bounded exponential
backoff and retry-budget enforcement improve failure handling
without indefinite automatic retries.

### 7. Execution Telemetry

NAVION records:

- Logical LLM calls
- HTTP request attempts
- Provider response failures
- Retry events
- Reported token usage
- Cached and reasoning token counts, when available
- Available provider rate-limit information
- Tool execution durations
- Candidate validation outcomes

Historical execution exports remain compatible with the
performance profiler.

## Benchmark Environment

- LLM provider: Groq
- Model: openai/gpt-oss-20b
- API interface: OpenAI-compatible
- Test environment: staggered_warehouse_10_racks
- Modeled obstacles: 10
- Straight-line start-to-goal distance: 56 metres
- Maximum planning attempts per execution: 12

## Execution Performance

| Scenario | Original | Optimized | Observed Change |
|---|---:|---:|---|
| Shortest route | 35.540 s | 5.983 s | 83.2% reduction |
| Maximum clearance | 9.491 s | 29.852 s | Increased latency |
| Mathematical infeasibility | Approx. 73 s | 5.751 s | Approx. 92.1% reduction |
| Increased clearance | 41.920 s | 4.881 s | 88.4% reduction |

These measurements represent individual observed executions,
not statistical averages or guaranteed performance levels.

The maximum-clearance benchmark experienced three HTTP 429
failures during recovery from a model response that omitted
a native tool call. Provider retries increased its execution
duration, although its returned routes remained identical
to the original benchmark.

## API Usage

| Scenario | LLM Calls | HTTP Attempts | Reported Tokens |
|---|---:|---:|---:|
| Shortest route | 2 | 2 | 7618 |
| Maximum clearance | 3 | 6 | 12174 |
| Mathematical infeasibility | 1 | 1 | 3795 |
| Increased clearance | 2 | 2 | 6903 |
| Total | 8 | 11 | 30490 |

Historical baseline exports do not contain complete token
telemetry. Therefore, an exact historical token-reduction
percentage cannot be established.

Reported token totals do not necessarily represent provider
rate-limit accounting or usage associated with failed requests.

## Navigation Quality Verification

### Shortest Route

The original and optimized returned route objects were
identical, including waypoint coordinates, reported lengths,
clearance, ranking and validation information.

Recommended route length: 57.340 metres.

### Maximum Clearance

The original and optimized returned route objects were
identical.

Recommended route length: 82 metres.
Minimum reported obstacle clearance: 3 metres.

### Mathematical Infeasibility

The requested maximum travel distance was reduced to
50 metres, while the straight-line distance between start
and goal was 56 metres.

Because every possible route must be at least as long as
the straight-line distance, the request was conclusively
classified as mathematically infeasible.

The optimized agent performed:

- One logical LLM call
- Zero route-generation calls
- Zero planning attempts
- Deterministic result finalization

Previously stored candidates were revalidated, and their
rejection evidence was preserved.

### Increased Clearance

The minimum obstacle clearance was increased to 1.5 metres.

The optimized execution generated 24 valid candidates and
returned three distinct valid routes.

Recommended route:

- Length: 57.881 metres
- Minimum clearance: 1.5 metres
- Peak altitude: 2 metres
- Waypoints: 7

The displayed recommended-route metrics matched the original
execution.

The alternative routes differed because the optimized
execution used a different session and candidate history
following an application restart.

Same-session recovery from the preceding infeasible result
was not independently benchmarked.

## Reproducing the Performance Report

From the project root, run:

```cmd
python scripts/profile_execution.py "performance_optimized\optimized_shortest.json"
```

```cmd
python scripts/profile_execution.py "performance_optimized\optimized_clearance.json"
```

```cmd
python scripts/profile_execution.py "performance_optimized\optimized_infeasible.json"
```

```cmd
python scripts/profile_execution.py "performance_optimized\optimized_clearance_recovery.json"
```

The profiler analyses previously exported execution records.
It does not require additional LLM API requests.

## Regression Testing

Run the complete automated test suite:

```cmd
python -m unittest discover -s tests -p "test_*.py" -v
```

Regression checkpoint: 112 automated tests passed.

## Limitations

- External LLM latency varies with provider conditions.
- Provider rate limits can increase execution duration.
- Native tool-call availability depends on model behavior.
- Different session histories can affect available route
  candidates and alternative-route selection.
- Historical token telemetry is incomplete.
- Reported valid routes satisfy the modeled constraints;
  they do not constitute certification for real-world
  autonomous vehicle operation.
- The recommended route is the best-ranked returned candidate,
  not necessarily a mathematically proven global optimum.

## Conclusion

The optimization work demonstrates that combining LLM-based
instruction interpretation with deterministic planning,
validation and execution control can substantially reduce
unnecessary agent decisions and improve observed performance.

NAVION preserves its core navigation behavior while providing
greater execution transparency, mathematical failure detection
and measurable API usage accounting.