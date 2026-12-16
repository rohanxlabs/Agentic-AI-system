# M3 GATE-2 report — Async agent loop

## Outcome

M3 acceptance checks pass. The async planner → executor → critic loop, plain mode, typed failures, budgets, and versioned event stream are implemented. API callers use the new async manager. The project remains on the owner-selected `main` branch. This is a hard stop before M4.

## Acceptance evidence

| Check | Evidence |
| --- | --- |
| Two accepted steps execute once and synthesize once | `tests/test_core_manager.py` |
| A rejected first step is revised once, then execution proceeds | `tests/test_core_manager.py` |
| Later step receives earlier result summary | `tests/test_core_manager.py` |
| Invalid plan gets one repair then typed `PLAN_INVALID` | `tests/test_core_manager.py` |
| Hanging LLM call bounded by 1s per-call timeout and fails within 2s | `tests/test_core_manager.py` |
| Wall, LLM-call, tool-call, and token budgets independently return `BUDGET_EXCEEDED` | `tests/test_core_manager.py` |
| Plain tool task bypasses planner and critic | `tests/test_core_manager.py` |
| Event sequence is monotonic and `run_end` includes `RunResult` | `tests/test_core_manager.py` |
| `ruff check .` | Passed |
| `ruff format --check .` | Passed (47 files formatted) |
| mypy on existing targets (`agents tools llm`) | Passed (16 source files) |
| `pytest -q` | Passed: 160 passed, 8 xfailed |

The `reliability/`, `observability/`, and `evals/` directories are absent at this milestone. The guarded `scripts/check.sh` skips missing mypy targets. No live provider or web calls were used.

## Changed

- Added Pydantic run contracts, `ToolResult`, async role implementations, and the event-driven manager.
- Migrated API and CLI usage to async calls; API recall and accepted-summary persistence run off the event loop.
- Removed legacy agent modules, synchronous Groq client, and obsolete ad-hoc verification scripts.
- Converted B1–B4 regressions from expected failures into passing tests.

## Left for later milestones

- Tool implementations still have their prior internal return values; the executor adapts them to `ToolResult`. Direct tool contract migration is M4.
- B5–B8 expected failures remain for M4/M5 work.
- API response contract and frontend migration remain scheduled for M5.
- Historical documentation references to removed iteration settings remain for the planned M10 documentation cleanup.

## Risks and unsure

- The API retains its existing non-stream response shape until M5; streaming now emits the M3 event envelope.
- The M3 executor’s adapter keeps old tools callable during the transition, so their internal errors are normalized only at the executor boundary until M4.
- No real provider behavior or evaluation quality is claimed by offline tests.

## Sequence

```mermaid
sequenceDiagram
    actor Client
    participant API
    participant Manager
    participant Planner
    participant Executor
    participant Tools
    participant Critic
    participant LLM

    Client->>API: POST /run/stream(goal)
    API->>Manager: run_streaming(goal, budgets)
    Manager-->>API: run_start(seq=0)
    Manager->>Planner: make_plan(goal, context)
    Planner->>LLM: JSON plan request
    LLM-->>Planner: Plan
    Planner-->>Manager: validated Plan
    Manager-->>API: plan, step_start
    loop Each planned step
        Manager->>Executor: execute(step, prior summaries)
        Executor->>LLM: tool-enabled request
        LLM-->>Executor: tool call or answer
        opt Tool requested
            Executor->>Tools: invoke allowlisted tool
            Tools-->>Executor: ToolResult
            Executor-->>API: tool_call, tool_result
            Executor->>LLM: tool result as untrusted data
            LLM-->>Executor: step result
        end
        Executor-->>Manager: result summary
        Manager->>Critic: review(step, result)
        Critic->>LLM: JSON verdict request
        LLM-->>Critic: accept or revise
        Critic-->>Manager: Verdict
        Manager-->>API: critique, step_end
    end
    Manager->>LLM: synthesize final answer
    LLM-->>Manager: final answer
    Manager-->>API: run_end(RunResult)
    API-->>Client: SSE v2 events
```
