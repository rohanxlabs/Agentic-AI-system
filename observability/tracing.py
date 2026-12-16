"""OpenTelemetry spans with one local JSONL trace file per run."""

import json
import logging
import os
import threading
from collections.abc import Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ReadableSpan,
    SpanExportResult,
    SpanExporter,
)
from opentelemetry.trace import Span, Status, StatusCode

logger = logging.getLogger(__name__)
TRACE_DIR = Path("logs/traces")
PRICING_FILE = Path("config/pricing.json")


class JsonlSpanExporter(SpanExporter):
    """Append completed spans to a trace-specific JSON Lines file."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._lock = threading.Lock()
        self.records: list[dict[str, Any]] = []

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        try:
            with self._lock:
                for span in spans:
                    context = span.context
                    if context is None:
                        continue
                    trace_id = f"{context.trace_id:032x}"
                    parent_context = span.parent
                    record = {
                        "trace_id": trace_id,
                        "span_id": f"{context.span_id:016x}",
                        "parent_span_id": (
                            f"{parent_context.span_id:016x}"
                            if parent_context is not None
                            else None
                        ),
                        "name": span.name,
                        "start_time_ns": span.start_time,
                        "end_time_ns": span.end_time,
                        "status": span.status.status_code.name.lower(),
                        "attributes": _json_safe(dict(span.attributes or {})),
                    }
                    self.directory.mkdir(parents=True, exist_ok=True)
                    path = self.directory / f"{trace_id}.jsonl"
                    with path.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(record, separators=(",", ":")) + "\n")
                    self.records.append(record)
        except OSError:
            logger.exception("Could not write an OpenTelemetry trace file")
            return SpanExportResult.FAILURE
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        del timeout_millis
        return True


class TraceSession:
    """Own a tracer provider/exporter for one run and derive its usage totals."""

    def __init__(self, directory: Path | None = None) -> None:
        self.exporter = JsonlSpanExporter(directory or TRACE_DIR)
        self.provider = TracerProvider(
            resource=Resource.create({"service.name": "agentic-ai-system"})
        )
        self.provider.add_span_processor(
            BatchSpanProcessor(
                self.exporter,
                max_queue_size=512,
                schedule_delay_millis=500,
                export_timeout_millis=2000,
            )
        )
        endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
        self.otlp_enabled = bool(endpoint)
        if endpoint:
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import (
                OTLPSpanExporter,
            )

            self.provider.add_span_processor(
                BatchSpanProcessor(
                    OTLPSpanExporter(endpoint=endpoint),
                    max_queue_size=512,
                    schedule_delay_millis=500,
                    export_timeout_millis=2000,
                )
            )
        self.tracer = self.provider.get_tracer("agentic-ai-system")
        self.trace_id = ""
        self._root_span: Span | None = None

    @property
    def root_span(self) -> Span | None:
        return self._root_span

    @contextmanager
    def start_run(self) -> Iterator[Span]:
        """Create the root run span and flush it when the run finishes."""
        try:
            with self.tracer.start_as_current_span("run") as span:
                self._root_span = span
                self.trace_id = f"{span.get_span_context().trace_id:032x}"
                yield span
        finally:
            self.provider.force_flush()
            self.provider.shutdown()

    def span(self, name: str, attributes: dict[str, Any] | None = None):
        """Start a child span under the active run or step."""
        return self.tracer.start_as_current_span(name, attributes=attributes)

    def usage_totals(self) -> dict[str, int | float | None]:
        """Calculate token, call, latency, and configured cost totals from spans."""
        llm_spans = [
            record for record in self.exporter.records if record["name"] == "llm_call"
        ]
        tool_spans = [
            record for record in self.exporter.records if record["name"] == "tool_call"
        ]
        tokens_in = sum(int(row["attributes"].get("tokens_in", 0)) for row in llm_spans)
        tokens_out = sum(
            int(row["attributes"].get("tokens_out", 0)) for row in llm_spans
        )
        wall_seconds = 0.0
        for record in self.exporter.records:
            if record["name"] == "run":
                wall_seconds = max(
                    0.0,
                    (record["end_time_ns"] - record["start_time_ns"]) / 1_000_000_000,
                )
        return {
            "llm_calls": len(llm_spans),
            "tool_calls": sum(
                int(row["attributes"].get("attempts", 1)) for row in tool_spans
            ),
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "wall_seconds": wall_seconds,
            "cost_usd": _cost(self.exporter.records, tokens_in, tokens_out),
        }


def read_trace(trace_id: str) -> list[dict[str, Any]]:
    """Read a completed trace while rejecting path-like identifiers."""
    if len(trace_id) != 32 or any(char not in "0123456789abcdef" for char in trace_id):
        raise ValueError("invalid trace id")
    path = TRACE_DIR / f"{trace_id}.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def build_span_tree(spans: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a nested view while preserving the exported span attributes."""
    nodes = {span["span_id"]: {**span, "children": []} for span in spans}
    roots: list[dict[str, Any]] = []
    for node in nodes.values():
        parent = nodes.get(node["parent_span_id"])
        if parent is None:
            roots.append(node)
        else:
            parent["children"].append(node)
    roots.sort(key=lambda node: node["start_time_ns"])
    return roots


def mark_failed(span: Span, *, error_type: str) -> None:
    """Mark a span failed without attaching exception text or prompt content."""
    span.set_attribute("status", "error")
    span.set_attribute("error_type", error_type)
    span.set_status(Status(StatusCode.ERROR))


def _cost(
    records: list[dict[str, Any]], tokens_in: int, tokens_out: int
) -> float | None:
    try:
        pricing = json.loads(PRICING_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    models = {
        str(record["attributes"].get("model"))
        for record in records
        if record["name"] == "llm_call"
    }
    if len(models) != 1:
        return None
    rates = pricing.get(next(iter(models)))
    if not isinstance(rates, dict):
        return None
    input_rate = rates.get("input_per_mtok")
    output_rate = rates.get("output_per_mtok")
    if not isinstance(input_rate, (int, float)) or not isinstance(
        output_rate, (int, float)
    ):
        return None
    return (tokens_in * input_rate + tokens_out * output_rate) / 1_000_000


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_json_safe(item) for item in value]
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)
