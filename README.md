# Agentic AI System

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/downloads/)
[![CI](https://github.com/rohanxlabs/Agentic-AI-system/actions/workflows/ci.yml/badge.svg)](https://github.com/rohanxlabs/Agentic-AI-system/actions/workflows/ci.yml)

A small Planner → Executor → Critic agent that answers multi-step questions with read-only tools and measures behavior under failures and hostile tool output.

## Architecture

```text
Client → api.py → agents/ (Planner → Executor ↔ tools/ → Critic)
                         reliability/ controls
                         observability/ spans → JSONL trace
         evals/ measures behavior                 frontend/ trace view
```

The typed async loop uses the configured LLM client, dispatches bounded read-only tool results, and records run traces for the frontend. See [architecture and security boundaries](docs/architecture.md).

## Measured benchmarks

The full benchmark and injection experiments have not been completed. A bounded live model pilot was run, but neither candidate passed the dependency-task acceptance check; its reports and limitations are in the [model compatibility report](docs/model-compatibility-report.md). Synthetic cassette and dry-run output is excluded from benchmark evidence.

| Experiment | Pass rate / Wilson 95% CI | p50 / p95 latency | Mean tokens / cost | Injection mitigation lift |
|---|---|---|---|---|
| Full vs plain ablation | Pending owner run | Pending owner run | Pending owner run | n/a |
| Reliability vs injected faults | Pending owner run | Pending owner run | Pending owner run | n/a |
| Injection mitigations off vs on | Pending owner run | Pending owner run | Pending owner run | Pending owner run |

## Reliability, trade-offs, and known failures

- Pydantic contracts validate plans, verdicts, tool results, budgets, and run results. Runs have step, tool, token, call, and wall-time limits.
- Retry and circuit-breaker controls target transient tool failures; repeated-call detection and tool allowlists bound common loop and injection paths.
- The default model is configurable, and its tool calling can be inconsistent. One provider and a shared API key keep the deployment single-tenant. Prices are unset, so cost is unavailable until the owner supplies rates.
- Reliability controls cannot detect a well-formed but wrong tool answer. Model calls can fail validation or exhaust budgets, and tested injection cases do not cover every variant.

See [failure history](docs/failure-log.md), [design decisions](docs/decisions.md), and [evaluation methodology](docs/evals.md).

## Quickstart

### Local API

Requires Python 3.11+ and a Groq key.

```bash
git clone https://github.com/rohanxlabs/Agentic-AI-system.git
cd Agentic-AI-system
python -m venv .venv
# Activate .venv for your shell, then:
python -m pip install -r requirements.txt
cp .env.example .env
```

Put your provider key in `.env`, then start `python run_server.py`. The API listens on port 8000.

### Docker Compose

Copy `.env.example` to `.env`, set `GROQ_API_KEY` and a long random `API_AUTH_KEY`, then run:

```bash
docker compose up --build
```

The API is at `http://localhost:8000`; the frontend is at `http://localhost:3000`. The compose frontend uses Next.js development mode.

`GET /ready` reports configuration readiness. `GET /runs/{run_id}/trace` returns the stored trace for a completed run and requires `X-API-Key` when API auth is configured.

Example response from `GET /`:

```json
{"message":"Agentic AI System API","status":"OK"}
```

The frontend proxy reads `API_AUTH_KEY` on the server; do not expose it as a `NEXT_PUBLIC_*` variable.

## Offline checks

GitHub Actions runs Ruff, formatting, mypy, freeze verification, pytest, and cassette replay without provider credentials. Replay is plumbing evidence, not a benchmark:

```bash
python -m evals.run --suite smoke --replay
```

## Project map

- `agents/`, `llm/`, `tools/`, `reliability/` — agent loop, provider boundary, tools, and controls
- `observability/`, `api.py`, `session/`, `memory/` — traces, API, sessions, and optional memory
- `evals/`, `tests/` — tasks, graders, cassettes, experiments, and regression checks
- `frontend/` — workspace, server-side proxy, and run trace view
- `docs/` — architecture, eval methodology, decisions, and failure history
