"""M6 trace export, span structure, and usage accounting checks."""

import json
from pathlib import Path

import pytest

import observability.tracing as tracing
from agents.manager import AgentManager
from llm.base import DEFAULT_MODEL, LLMResponse, ToolCallRequest
from llm.fake import ScriptedLLM


@pytest.mark.asyncio
async def test_scripted_run_exports_span_tree_and_usage_from_spans(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(tracing, "TRACE_DIR", tmp_path)
    llm = ScriptedLLM(
        [
            LLMResponse(
                text=None,
                model=DEFAULT_MODEL,
                tool_calls=[
                    ToolCallRequest(
                        id="calc-call",
                        name="calculator",
                        raw_arguments='{"expression":"1/0"}',
                        parsed_arguments={"expression": "1/0"},
                    )
                ],
                tokens_in=3,
                tokens_out=1,
            ),
            LLMResponse(
                text="The expression failed.",
                model=DEFAULT_MODEL,
                tokens_in=5,
                tokens_out=2,
            ),
            LLMResponse(
                text='{"answer":"The expression failed.","answerable":false,"confidence":0.3}',
                model=DEFAULT_MODEL,
                tokens_in=2,
                tokens_out=2,
            ),
        ]
    )

    result = await AgentManager(llm, mode="plain", reliability=False).run(
        "calculate 1/0"
    )

    trace_file = tmp_path / f"{result.trace_id}.jsonl"
    spans = [json.loads(line) for line in trace_file.read_text().splitlines()]
    names = {span["name"] for span in spans}
    failed_tool = next(span for span in spans if span["name"] == "tool_call")
    llm_spans = [span for span in spans if span["name"] == "llm_call"]
    span_by_id = {span["span_id"]: span for span in spans}
    assert {"run", "step", "llm_call", "tool_call"} <= names
    assert all(span["parent_span_id"] for span in llm_spans)
    assert failed_tool["attributes"]["error_type"] == "non_finite"
    assert failed_tool["attributes"]["attempts"] == 1
    assert span_by_id[failed_tool["parent_span_id"]]["name"] == "step"
    assert result.usage.tokens_in == sum(
        span["attributes"]["tokens_in"] for span in llm_spans
    )
    assert result.usage.tokens_in == 10
    assert result.usage.cost_usd is None

    import api
    from fastapi.testclient import TestClient

    api._remember_run(result)
    response = TestClient(api.app).get(f"/runs/{result.run_id}/trace")
    assert response.status_code == 200
    assert response.json()["trace_id"] == result.trace_id
    assert len(response.json()["spans"]) == len(spans)
    assert response.json()["tree"][0]["name"] == "run"


def test_pricing_configuration_has_no_unapproved_prices():
    pricing = json.loads(
        (Path(__file__).resolve().parents[1] / "config/pricing.json").read_text()
    )
    assert pricing
    assert all(
        rate is None
        for model_rates in pricing.values()
        for rate in model_rates.values()
    )


def test_otlp_export_is_opt_in(tmp_path, monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ENDPOINT", raising=False)
    local = tracing.TraceSession(tmp_path)
    assert not local.otlp_enabled
    local.provider.shutdown()

    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://collector:4317")
    configured = tracing.TraceSession(tmp_path)
    assert configured.otlp_enabled
    configured.provider.shutdown()
