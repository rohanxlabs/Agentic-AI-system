"""FastAPI application for the Agentic AI System."""

import asyncio
import hmac
import json
import logging
import os
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, field_validator
from fastapi.exceptions import RequestValidationError
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from agents.manager import AgentManager
from agents.models import RunResult, RunStatus
from config.settings import load_settings
from llm.base import LLMError
from llm.groq_client import GroqLLMClient
from observability.tracing import build_span_tree, read_trace
from session.session_manager import session_store
from session.session_manager import validate_session_id
from tools.tool_registry import get_tool_schemas

# ---
settings = load_settings()
logger = logging.getLogger(__name__)


# ---
def _client_address(request: Request) -> str:
    if settings.trust_proxy:
        forwarded = request.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
        if forwarded:
            return forwarded
    return get_remote_address(request)


limiter = Limiter(key_func=_client_address)
_runs: OrderedDict[str, RunResult] = OrderedDict()
_RUN_CACHE_SIZE = 200


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.start_time = time.time()
    await asyncio.to_thread(
        session_store.cleanup_expired_files,
        ttl_seconds=settings.ltm_ttl_days * 24 * 60 * 60,
    )
    cleanup_task = asyncio.create_task(_cleanup_loop())
    logger.info("Agentic AI System API started.")
    yield
    cleanup_task.cancel()
    try:
        await cleanup_task
    except asyncio.CancelledError:
        pass


app = FastAPI(
    title="Agentic AI System API",
    version="1.0.0",
    description=(
        "A goal-driven agentic AI system: Plan -> Execute (with tools) -> "
        "Critique -> Refine, with session-isolated memory."
    ),
    lifespan=lifespan,
)
application = app  # ASGI alias for hosting compatibility

app.state.limiter = limiter


async def rate_limit_error_handler(
    request: Request, exc: RateLimitExceeded
) -> JSONResponse:
    del request, exc
    return JSONResponse(
        status_code=429,
        content={"error": "Rate limit exceeded", "error_id": str(uuid4())},
    )


app.add_exception_handler(RateLimitExceeded, rate_limit_error_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---


async def verify_api_key(request: Request) -> None:
    """Verify X-API-Key header when API_AUTH_KEY is configured."""
    if not settings.api_auth_key:
        return
    api_key = request.headers.get("X-API-Key", "")
    if not hmac.compare_digest(
        api_key.encode("utf-8"), settings.api_auth_key.encode("utf-8")
    ):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ---


class RunRequest(BaseModel):
    goal: str
    session_id: Optional[str] = None
    enable_tools: bool = True

    @field_validator("session_id")
    @classmethod
    def validate_session(cls, value: str | None) -> str | None:
        if value is not None:
            validate_session_id(value)
        return value


class SessionData(BaseModel):
    id: str
    created_at: str
    last_used: str
    status: str = "idle"
    goal: Optional[str] = None


class CreateSessionRequest(BaseModel):
    goal: Optional[str] = None


# ---


def _build_manager(stm: Any, ltm: Any, enable_tools: bool) -> AgentManager:
    """Construct the async M3 agent manager for the existing session route."""
    del stm, ltm
    return AgentManager(GroqLLMClient())


# ---


@app.get("/", tags=["Health"])
async def root() -> Dict[str, str]:
    return {"message": "Agentic AI System API", "status": "OK"}


@app.get("/ready", tags=["Health"])
async def ready() -> JSONResponse:
    ready_state = settings.valid
    return JSONResponse(
        status_code=200 if ready_state else 503, content={"ready": ready_state}
    )


def _remember_run(result: RunResult) -> None:
    _runs[result.run_id] = result
    _runs.move_to_end(result.run_id)
    while len(_runs) > _RUN_CACHE_SIZE:
        _runs.popitem(last=False)


@app.get("/runs/{run_id}", tags=["Runs"])
async def get_run(run_id: str, _: Any = Depends(verify_api_key)) -> RunResult:
    if not _valid_run_id(run_id):
        raise HTTPException(status_code=422, detail="Invalid run id")
    result = _runs.get(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return result


@app.get("/runs/{run_id}/trace", tags=["Runs"])
async def get_run_trace(
    run_id: str, _: Any = Depends(verify_api_key)
) -> Dict[str, Any]:
    if not _valid_run_id(run_id):
        raise HTTPException(status_code=422, detail="Invalid run id")
    result = _runs.get(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Run not found")
    try:
        spans = read_trace(result.trace_id)
    except ValueError:
        spans = []
    return {
        "run_id": run_id,
        "trace_id": result.trace_id,
        "spans": spans,
        "tree": build_span_tree(spans),
    }


def _valid_run_id(value: str) -> bool:
    return 8 <= len(value) <= 64 and value.replace("-", "").replace("_", "").isalnum()


@app.post("/run", response_model=RunResult, tags=["Agent"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def run_system(
    request: Request,
    run_request: RunRequest,
    _: Any = Depends(verify_api_key),
) -> RunResult:
    """Run the async agent and return the canonical run contract."""
    goal = run_request.goal.strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty")
    if len(goal) > 2000:
        raise HTTPException(status_code=400, detail="Goal exceeds 2000 character limit")

    try:
        session_id, session = session_store.get_or_create(
            run_request.session_id, goal=goal
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid session id") from exc
    if session["lock"].locked():
        raise HTTPException(status_code=409, detail="Session already has an active run")
    await session["lock"].acquire()
    session["status"] = "running"

    try:
        manager = _build_manager(
            session["stm"], session["ltm"], run_request.enable_tools
        )
        logger.info("run  session=%s goal=%r", session_id, goal[:80])
        memories = await _memory_snippets(session, goal)
        result = await manager.run(
            goal,
            allowed_tools=None if run_request.enable_tools else [],
            memory_snippets=memories,
        )
        await _save_accepted_summaries(session, goal, result)
        _remember_run(result)
        session["status"] = (
            "completed"
            if result.status in (RunStatus.SUCCESS, RunStatus.PARTIAL)
            else "error"
        )
        logger.info("run  completed  session=%s", session_id)
        return JSONResponse(
            content=result.model_dump(mode="json"),
            headers={"X-Session-ID": session_id},
        )
    except LLMError as exc:
        session["status"] = "error"
        logger.error("LLM error in /run: %s", exc)
        raise HTTPException(status_code=502, detail="Agent provider error") from exc
    except Exception as exc:
        session["status"] = "error"
        logger.exception("Unexpected error in /run")
        raise HTTPException(status_code=500, detail="Agent run failed") from exc
    finally:
        if session.get("status") == "running":
            session["status"] = "idle"
        session["lock"].release()


@app.post("/run/stream", tags=["Agent"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
async def run_system_stream(
    request: Request,
    run_request: RunRequest,
    _: Any = Depends(verify_api_key),
) -> StreamingResponse:
    """Run the agent and stream structured SSE progress events.

    Event types:

    * ``plan``       - Planner produced or revised a plan.
    * ``step_start`` - About to execute a step.
    * ``tool_call``  - A tool was invoked (name / input / output / status).
    * ``step_result``- Step execution finished.
    * ``critique``   - Critic evaluated a step result.
    * ``complete``   - Final answer ready (also carries ``session_id``).
    * ``error``      - Something went wrong.
    """
    goal = run_request.goal.strip()
    if not goal:
        raise HTTPException(status_code=400, detail="Goal cannot be empty")
    if len(goal) > 2000:
        raise HTTPException(status_code=400, detail="Goal exceeds 2000 character limit")

    session_id, session = session_store.get_or_create(run_request.session_id, goal=goal)
    if session["lock"].locked():
        raise HTTPException(status_code=409, detail="Session already has an active run")
    await session["lock"].acquire()

    async def event_generator():
        session["status"] = "running"
        last_event: dict[str, Any] | None = None
        try:
            manager = _build_manager(
                session["stm"], session["ltm"], run_request.enable_tools
            )
            logger.info("stream  session=%s goal=%r", session_id, goal[:80])
            memories = await _memory_snippets(session, goal)
            async for event in manager.run_streaming(
                goal,
                allowed_tools=None if run_request.enable_tools else [],
                memory_snippets=memories,
            ):
                last_event = event
                if event.get("type") == "run_end":
                    run_result = RunResult.model_validate(event["data"]["result"])
                    await _save_accepted_summaries(session, goal, run_result)
                    _remember_run(run_result)
                    result_status = run_result.status.value
                    session["status"] = (
                        "completed"
                        if result_status in ("success", "partial")
                        else "error"
                    )
                yield f"data: {json.dumps(event)}\n\n"
        except LLMError as exc:
            session["status"] = "error"
            logger.error("LLM error in /run/stream: %s", exc)
            error_event = _stream_error_event(
                last_event, "Agent provider error", str(uuid4())
            )
            yield f"data: {json.dumps(error_event)}\n\n"
        except Exception:
            session["status"] = "error"
            error_id = str(uuid4())
            logger.exception("Unexpected error in /run/stream (%s)", error_id)
            error_event = _stream_error_event(last_event, "Agent run failed", error_id)
            yield f"data: {json.dumps(error_event)}\n\n"
        finally:
            if session.get("status") == "running":
                session["status"] = "cancelled"
            if session["lock"].locked():
                session["lock"].release()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"X-Session-ID": session_id},
    )


def _stream_error_event(
    last_event: dict[str, Any] | None, message: str, error_id: str
) -> dict[str, Any]:
    """Build an API-level error in the v2 event envelope and sequence."""
    return {
        "v": 2,
        "seq": int(last_event["seq"]) + 1 if last_event is not None else 0,
        "ts": datetime.now(timezone.utc).isoformat(),
        "run_id": last_event.get("run_id") if last_event else str(uuid4()),
        "type": "error",
        "data": {"error_id": error_id, "message": message},
    }


async def _memory_snippets(session: dict[str, Any], goal: str) -> list[str]:
    """Recall context without blocking the event loop; skip unavailable memory."""
    try:
        memories = await asyncio.to_thread(session["ltm"].recall_relevant, goal)
    except Exception:
        logger.warning("Long-term memory recall failed; continuing without context.")
        return []
    return [str(memory) for memory in memories]


async def _save_accepted_summaries(
    session: dict[str, Any], goal: str, result: RunResult
) -> None:
    """Persist only Critic-accepted summaries without blocking the event loop."""
    if result.mode != "full" or result.status is not RunStatus.SUCCESS:
        return
    accepted = [
        step.result_summary
        for step in result.steps
        if step.verdict is not None and step.verdict.verdict == "accept"
    ]
    if not accepted:
        return
    memory = f"Goal: {goal}\n" + "\n".join(accepted)
    try:
        await asyncio.to_thread(session["ltm"].save, memory)
    except Exception:
        logger.warning("Long-term memory save failed; run result is unchanged.")


# ---


@app.get("/sessions", tags=["Sessions"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def list_sessions(
    request: Request, _: Any = Depends(verify_api_key)
) -> List[SessionData]:
    """List all active sessions."""
    return [SessionData(**s) for s in session_store.list_sessions()]


@app.post("/sessions", response_model=SessionData, tags=["Sessions"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def create_session_endpoint(
    request: Request,
    body: CreateSessionRequest,
    _: Any = Depends(verify_api_key),
) -> SessionData:
    """Create a new isolated session."""
    session_id, session = session_store.get_or_create(goal=body.goal)
    return SessionData(
        id=session_id,
        created_at=datetime.fromtimestamp(session["created_at"]).isoformat(),
        last_used=datetime.fromtimestamp(session["last_used"]).isoformat(),
        status=session.get("status", "idle"),
        goal=session.get("goal"),
    )


@app.get("/sessions/{session_id}", response_model=SessionData, tags=["Sessions"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def get_session_endpoint(
    request: Request,
    session_id: str,
    _: Any = Depends(verify_api_key),
) -> SessionData:
    try:
        session = session_store.get_session(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid session id") from exc
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return SessionData(
        id=session_id,
        created_at=datetime.fromtimestamp(session["created_at"]).isoformat(),
        last_used=datetime.fromtimestamp(session["last_used"]).isoformat(),
        status=session.get("status", "idle"),
        goal=session.get("goal"),
    )


@app.delete("/sessions/{session_id}", status_code=204, tags=["Sessions"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def delete_session_endpoint(
    request: Request,
    session_id: str,
    _: Any = Depends(verify_api_key),
) -> None:
    try:
        deleted = session_store.delete_session(session_id)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid session id") from exc
    except RuntimeError as exc:
        raise HTTPException(
            status_code=409, detail="Session has an active run"
        ) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")


# ---


@app.get("/memory/stats", tags=["Memory"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def get_memory_stats(
    request: Request, _: Any = Depends(verify_api_key)
) -> Dict[str, Any]:
    """Aggregate memory statistics across all active sessions."""
    sessions = session_store.list_sessions()

    stm_count = 0
    stm_max_size = 0
    ltm_count = 0
    growth_rate = 0.0

    for s in sessions:
        data = session_store.get_session(s["id"])
        if not data:
            continue
        stm = data.get("stm")
        if stm:
            stm_count += len(stm.buffer)
            stm_max_size = max(stm_max_size, stm.buffer_size)
        ltm = data.get("ltm")
        if ltm:
            ltm_count += len(ltm.store)
            if ltm.store:
                oldest = ltm.store[0].get("timestamp")
                if oldest:
                    try:
                        from datetime import datetime as _dt

                        days = max(
                            (_dt.now() - _dt.fromisoformat(oldest)).total_seconds()
                            / 86400,
                            1,
                        )
                        growth_rate += round(len(ltm.store) / days, 2)
                    except Exception:
                        pass

    effective_max = stm_max_size or 10
    return {
        "short_term": {
            "count": stm_count,
            "max_size": effective_max,
            "usage_percent": round(stm_count / effective_max * 100, 1),
        },
        "long_term": {
            "count": ltm_count,
            "growth_rate": round(growth_rate, 2),
        },
    }


# ---


# ---


@app.get("/tools", tags=["Tools"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def get_tools(
    request: Request, _: Any = Depends(verify_api_key)
) -> List[Dict[str, Any]]:
    """Return the available tool schemas."""
    return [
        {
            "name": schema["function"]["name"],
            "description": schema["function"]["description"],
            "parameters": schema["function"]["parameters"],
            "is_enabled": True,
            "usage_count": sum(
                1
                for result in _runs.values()
                for step in result.steps
                for call in step.tool_calls
                if call.name == schema["function"]["name"]
            ),
        }
        for schema in get_tool_schemas()
    ]


# ---


@app.get("/metrics", tags=["Metrics"])
@limiter.limit(f"{settings.rate_limit_per_minute}/minute")
def get_metrics(request: Request, _: Any = Depends(verify_api_key)) -> Dict[str, Any]:
    """Return basic system metrics."""
    uptime_s = time.time() - getattr(app.state, "start_time", time.time())
    h = int(uptime_s // 3600)
    m = int((uptime_s % 3600) // 60)
    s = int(uptime_s % 60)

    memory_used = 0
    memory_total = 0
    try:
        import psutil, os as _os

        proc = psutil.Process(_os.getpid())
        memory_used = proc.memory_info().rss
        memory_total = psutil.virtual_memory().total
    except Exception:
        pass

    return {
        "uptime": f"{h}h {m}m {s}s",
        "total_requests": getattr(app.state, "total_requests", 0),
        "successful_requests": getattr(app.state, "successful_requests", 0),
        "failed_requests": getattr(app.state, "failed_requests", 0),
        "avg_response_time": round(getattr(app.state, "avg_response_time", 0.0), 3),
        "active_sessions": session_store.get_session_count(),
        "memory_usage": {
            "used": memory_used,
            "total": memory_total,
            "unit": "bytes",
        },
    }


# ---


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.time()
    try:
        response = await call_next(request)
        key = "successful_requests" if response.status_code < 400 else "failed_requests"
        setattr(app.state, key, getattr(app.state, key, 0) + 1)
        return response
    except Exception:
        app.state.failed_requests = getattr(app.state, "failed_requests", 0) + 1
        raise
    finally:
        app.state.total_requests = getattr(app.state, "total_requests", 0) + 1
        elapsed = time.time() - start
        count = app.state.total_requests
        prev_avg = getattr(app.state, "avg_response_time", 0.0)
        app.state.avg_response_time = (
            (prev_avg * (count - 1) + elapsed) / count if count else elapsed
        )


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    del request
    error_id = str(uuid4())
    logger.info("HTTP error %s (%s)", exc.status_code, error_id)
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": "Request failed", "error_id": error_id},
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    del request, exc
    return JSONResponse(
        status_code=422,
        content={"error": "Invalid request", "error_id": str(uuid4())},
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
    del request
    error_id = str(uuid4())
    logger.exception("Unhandled request error (%s)", error_id, exc_info=exc)
    return JSONResponse(
        status_code=500,
        content={"error": "Internal server error", "error_id": error_id},
    )


# ---


async def _cleanup_loop() -> None:
    """Periodically evict idle sessions and expired LTM files."""
    while True:
        await asyncio.sleep(600)
        removed = session_store.cleanup_stale(max_age_seconds=3600)
        expired = session_store.cleanup_expired_files(
            ttl_seconds=settings.ltm_ttl_days * 24 * 60 * 60
        )
        if removed:
            logger.info("Session cleanup removed %d stale session(s).", removed)
        if expired:
            logger.info("Session cleanup removed %d expired memory file(s).", expired)
