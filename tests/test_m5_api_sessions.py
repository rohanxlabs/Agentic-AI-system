"""M5 security, concurrency, cancellation, and long-term-memory acceptance."""

import asyncio
import json
import os
from dataclasses import replace

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from agents.models import RunResult, RunStatus, Usage
from memory.long_term import LongTermMemory
from session.session_manager import SessionStore


def _run_result(run_id: str = "run-123456") -> RunResult:
    return RunResult(
        run_id=run_id,
        trace_id="trace-123456",
        mode="plain",
        status=RunStatus.SUCCESS,
        failure_type=None,
        answer="done",
        answerable=True,
        confidence=0.9,
        steps=[],
        usage=Usage(
            llm_calls=1,
            tool_calls=0,
            tokens_in=1,
            tokens_out=1,
            cost_usd=None,
            wall_seconds=0.01,
        ),
    )


@pytest.mark.asyncio
async def test_concurrent_run_for_same_session_returns_409(monkeypatch, tmp_path):
    import api

    store = SessionStore(enable_ltm=False, session_dir=tmp_path / "sessions")
    monkeypatch.setattr(api, "session_store", store)
    started = asyncio.Event()
    release = asyncio.Event()

    class SlowManager:
        async def run(self, *_args, **_kwargs):
            started.set()
            await release.wait()
            return _run_result()

    monkeypatch.setattr(api, "_build_manager", lambda *_args: SlowManager())
    session_id, _session = store.get_or_create()
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        first = asyncio.create_task(
            client.post("/run", json={"goal": "first", "session_id": session_id})
        )
        await asyncio.wait_for(started.wait(), timeout=1)
        second = await client.post(
            "/run", json={"goal": "second", "session_id": session_id}
        )
        release.set()
        first_response = await first

    assert second.status_code == 409
    assert first_response.status_code == 200
    assert first_response.json()["run_id"] == "run-123456"


@pytest.mark.asyncio
async def test_stream_disconnect_cancels_manager_task(monkeypatch, tmp_path):
    import api

    store = SessionStore(enable_ltm=False, session_dir=tmp_path / "sessions")
    monkeypatch.setattr(api, "session_store", store)
    session_id, _session = store.get_or_create()
    started = asyncio.Event()
    cancelled = asyncio.Event()

    class HangingManager:
        async def run_streaming(self, *_args, **_kwargs):
            try:
                started.set()
                await asyncio.Event().wait()
                yield {"v": 2, "seq": 0, "type": "run_end", "data": {}}
            finally:
                cancelled.set()

    class CompletedManager:
        async def run_streaming(self, *_args, **_kwargs):
            result = _run_result()
            yield {
                "v": 2,
                "seq": 0,
                "ts": "now",
                "run_id": result.run_id,
                "type": "run_end",
                "data": {"result": result.model_dump(mode="json")},
            }

    manager_count = 0

    def manager_factory(*_args):
        nonlocal manager_count
        manager_count += 1
        return HangingManager() if manager_count == 1 else CompletedManager()

    monkeypatch.setattr(api, "_build_manager", manager_factory)
    transport = httpx.ASGITransport(app=api.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        request_task = asyncio.create_task(
            client.post(
                "/run/stream", json={"goal": "disconnect", "session_id": session_id}
            )
        )
        await asyncio.wait_for(started.wait(), timeout=1)
        request_task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request_task

        assert cancelled.is_set()
        response = await client.post(
            "/run/stream", json={"goal": "after disconnect", "session_id": session_id}
        )

    assert response.status_code == 200


def test_ready_is_false_without_an_api_key(monkeypatch):
    import api

    monkeypatch.setattr(api, "settings", replace(api.settings, api_auth_key=""))
    response = TestClient(api.app).get("/ready")
    assert response.status_code == 503
    assert response.json()["ready"] is False


def test_ltm_recall_threshold_omits_irrelevant_memories(tmp_path):
    memory = LongTermMemory(
        storage_file=str(tmp_path / "memory.json"), similarity_threshold=0.35
    )

    class FakeEmbedder:
        def encode(self, text):
            return (
                np.array([1.0, 0.0]) if text == "known fact" else np.array([0.0, 1.0])
            )

    memory._embedder = FakeEmbedder()
    memory.save("known fact")
    assert memory.recall_relevant("unrelated question") == []


def test_ltm_atomic_replace_failure_preserves_previous_file(tmp_path, monkeypatch):
    path = tmp_path / "memory.json"
    previous = '[{"content":"old entry"}]'
    path.write_text(previous, encoding="utf-8")
    memory = LongTermMemory(storage_file=str(path))
    memory.store = [{"content": "new entry", "timestamp": "now", "embedding": []}]

    def fail_replace(_source, _destination):
        raise OSError("simulated crash before atomic replace")

    monkeypatch.setattr(os, "replace", fail_replace)
    with pytest.raises(OSError, match="simulated crash"):
        memory._persist()
    assert path.read_text(encoding="utf-8") == previous
    assert json.loads(path.read_text(encoding="utf-8"))[0]["content"] == "old entry"


def test_ltm_entry_cap_evicts_oldest_entries(tmp_path):
    memory = LongTermMemory(storage_file=str(tmp_path / "memory.json"), entry_cap=2)

    class FakeEmbedder:
        def encode(self, _text):
            return np.array([1.0, 0.0])

    memory._embedder = FakeEmbedder()
    for content in ("old", "middle", "new"):
        memory.save(content)
    assert memory.recall() == "middle\nnew"


def test_delete_session_removes_ltm_file(tmp_path):
    store = SessionStore(enable_ltm=False, session_dir=tmp_path / "sessions")
    session_id, session = store.get_or_create()
    ltm_path = session["ltm"].storage_file
    ltm_path.parent.mkdir(parents=True, exist_ok=True)
    ltm_path.write_text("[]", encoding="utf-8")

    assert store.delete_session(session_id)
    assert not ltm_path.exists()


def test_session_store_rejects_path_traversal_id(tmp_path):
    store = SessionStore(enable_ltm=False, session_dir=tmp_path / "sessions")
    with pytest.raises(ValueError):
        store.get_or_create("../../escape")
