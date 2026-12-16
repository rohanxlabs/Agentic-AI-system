"""B8 repro: metrics must count HTTP errors and remove synthetic agent status."""

from fastapi.testclient import TestClient

import api


def test_metrics_count_404_and_422_as_failed_requests():
    client = TestClient(api.app, raise_server_exceptions=False)
    before = client.get("/metrics").json()["failed_requests"]

    assert client.get("/missing-route-for-metrics").status_code == 404
    assert client.post("/run", json={}).status_code == 422
    after = client.get("/metrics").json()["failed_requests"]

    assert after - before == 2


def test_synthetic_agent_status_endpoint_is_removed():
    response = TestClient(api.app).get("/agents/status")

    assert response.status_code == 404
