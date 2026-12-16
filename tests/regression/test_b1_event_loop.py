"""B1 repro: a synchronous streaming manager must not block the ASGI loop."""

import asyncio
import time

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.mark.asyncio
async def test_health_endpoint_stays_responsive_during_stream(monkeypatch):
    """A three-second async fake step must not stall GET / on the ASGI loop."""
    import api

    started = asyncio.Event()
    step_started_at = []

    class BlockingManager:
        async def run_streaming(self, _goal, **_kwargs):
            step_started_at.append(time.perf_counter())
            started.set()
            await asyncio.sleep(3)
            yield {
                "v": 2,
                "seq": 0,
                "type": "run_end",
                "data": {"result": {"status": "success"}},
            }

    monkeypatch.setattr(api, "_build_manager", lambda *_args: BlockingManager())
    transport = ASGITransport(app=api.app)

    async with AsyncClient(transport=transport, base_url="http://test") as client:
        stream_task = asyncio.create_task(
            client.post("/run/stream", json={"goal": "slow fake step"})
        )
        await asyncio.wait_for(started.wait(), timeout=1)
        health_task = asyncio.create_task(client.get("/"))
        response = await health_task
        elapsed = time.perf_counter() - step_started_at[0]
        await stream_task

    assert response.status_code == 200
    assert elapsed < 0.5
