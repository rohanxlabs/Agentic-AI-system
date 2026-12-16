"""B1 repro: a synchronous streaming manager must not block the ASGI loop."""

import asyncio
import threading
import time

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
@pytest.mark.xfail(strict=True, reason="B1: fixed in M5")
async def test_health_endpoint_stays_responsive_during_stream(monkeypatch):
    """A three-second fake step currently stalls GET / behind the sync iterator."""
    import api

    started = threading.Event()
    step_started_at = []

    class BlockingManager:
        def run_streaming(self, _goal):
            step_started_at.append(time.perf_counter())
            started.set()
            time.sleep(3)
            yield {"type": "complete", "result": "finished"}

    monkeypatch.setattr(api, "_build_manager", lambda *_args: BlockingManager())
    transport = ASGITransport(app=api.app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        stream_task = asyncio.create_task(
            client.post("/run/stream", json={"goal": "slow fake step"})
        )
        assert await asyncio.to_thread(started.wait, 1)
        health_task = asyncio.create_task(client.get("/"))
        response = await health_task
        elapsed = time.perf_counter() - step_started_at[0]
        await stream_task

    assert response.status_code == 200
    assert elapsed < 0.5
