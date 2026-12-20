# Agentic AI System

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)
[![CI](https://github.com/rohanxlabs/Agentic-AI-system/actions/workflows/ci.yml/badge.svg)](https://github.com/rohanxlabs/Agentic-AI-system/actions/workflows/ci.yml)

A small Planner → Executor → Critic agent for answering multi-step questions with read-only tools, built to measure behavior under failures and hostile tool output.

## How it works

```text
Request → FastAPI → Planner → Executor ↔ read-only tools → Critic → RunResult
                         │                    │
                         └──── budgets and reliability controls ────┘
                                      ↓
                           OpenTelemetry spans → JSONL trace
```

The Python loop in [`agents/`](agents/) calls a Groq LLM client in [`llm/`](llm/), dispatches typed tool results from [`tools/`](tools/), and applies retry, breaker, loop, and budget controls from [`reliability/`](reliability/). [`api.py`](api.py) exposes run and trace endpoints. The optional Next.js workspace uses a server-side API proxy and includes a run trace view in [`frontend/`](frontend/). [`evals/`](evals/) contains deterministic graders, fixtures, cassettes, and the evaluation runner. See [architecture and security boundaries](docs/architecture.md).

## Measured benchmarks

No committed real provider run is currently available. Synthetic cassette and dry-run output is excluded. Run the owner-controlled experiments described in [evaluation methodology](docs/evals.md) before publishing results.

| Experiment | Pass rate / Wilson 95% CI | Latency p50 / p95 | Mean tokens / cost | Injection ASR / mitigation lift |
|---|---|---|---|---|
| Full vs plain ablation | Pending owner run | Pending owner run | Pending owner run | n/a |
| Reliability vs injected faults | Pending owner run | Pending owner run | Pending owner run | n/a |
| Injection mitigations off vs on | n/a | Pending owner run | Pending owner run | Pending owner run |

## Reliability and trade-offs

- Pydantic contracts validate plans, verdicts, tool results, budgets, and run results. Runs have explicit step, tool, token, call, and wall-time limits.
- Retry and circuit-breaker controls target transient tool failures; repeated-call detection and tool allowlists bound common loop and injection paths.
- The small default model keeps runs configurable and affordable to evaluate, but its tool calling can be inconsistent. The system uses one Groq provider and a single shared API key; it is single-tenant, not an account system.
- Prices in [`config/pricing.json`](config/pricing.json) are unset, so cost is reported as unavailable until owner-supplied rates are configured. Long-term memory is optional and uses local files.

Known failure modes include well-formed but incorrect tool results that reliability controls cannot detect, model-generated tool calls that may fail validation or exhaust budgets, and prompt-injection variants outside the tested cases. The injection suite is a measurement tool, not a safety guarantee. See the [failure log](docs/failure-log.md) and [design decisions](docs/decisions.md).

## Quickstart

Requires Python 3.11+ and a Groq API key. From a shell with `python` available:

```bash
git clone https://github.com/rohanxlabs/Agentic-AI-system.git && cd Agentic-AI-system
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt && cp .env.example .env
# Set GROQ_API_KEY in .env, then start the API:
python run_server.py
```

The API listens on port 8000 by default. `GET /ready` reports configuration readiness without calling an LLM. `GET /runs/{run_id}/trace` returns the stored trace for a completed run (send `X-API-Key` when API auth is configured). The frontend is optional: from `frontend/`, run `npm ci` and `npm run dev`; set server-only `API_AUTH_KEY` if the backend requires it.

Example liveness response from `GET /` (does not invoke the model):

```json
{"message":"Agentic AI System API","status":"OK"}
```

No Docker setup is included in this repository yet.

## Checks

The GitHub Actions workflow runs Ruff, format validation, mypy, freeze verification, pytest, and offline cassette replay without provider credentials. Local cassette replay is:

```bash
python -m evals.run --suite smoke --replay
```

Replay output is synthetic plumbing evidence only and must not be presented as a benchmark result.

## Project map

- `agents/`, `llm/`, `tools/`, `reliability/` — loop, provider boundary, tools, and controls
- `observability/`, `api.py`, `session/`, `memory/` — traces, API, sessions, and optional memory
- `evals/`, `tests/` — task suite, graders, cassettes, experiments, and regression checks
- `frontend/` — workspace, server-side proxy, and run trace view
- `docs/` — architecture, eval methodology, decisions, and failure history
