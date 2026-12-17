"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { getRunTrace } from "@/services/api";
import type { TraceResponse, TraceSpan } from "@/types";

export default function RunTracePage() {
  const params = useParams<{ id: string }>();
  const runId = params.id;
  const [trace, setTrace] = useState<TraceResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    getRunTrace(runId)
      .then((value) => { if (active) setTrace(value); })
      .catch((cause: unknown) => { if (active) setError((cause as Error).message); });
    return () => { active = false; };
  }, [runId]);

  const timeline = useMemo(() => {
    if (!trace?.spans.length) return [];
    const start = Math.min(...trace.spans.map((span) => span.start_time_ns));
    const end = Math.max(...trace.spans.map((span) => span.end_time_ns));
    const total = Math.max(end - start, 1);
    return [...trace.spans]
      .sort((a, b) => a.start_time_ns - b.start_time_ns)
      .map((span) => ({
        span,
        left: ((span.start_time_ns - start) / total) * 100,
        width: Math.max(((span.end_time_ns - span.start_time_ns) / total) * 100, 0.6),
        durationMs: (span.end_time_ns - span.start_time_ns) / 1_000_000,
      }));
  }, [trace]);

  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 p-4 sm:p-8">
      <div>
        <Link href="/workspace" className="text-sm text-primary underline">Back to workspace</Link>
        <h1 className="mt-3 text-2xl font-semibold">Run trace</h1>
        <p className="mt-1 break-all text-xs text-muted-foreground">Run {runId}</p>
      </div>
      {error && <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm">{error}</p>}
      {!trace && !error && <p className="text-sm text-muted-foreground">Loading trace…</p>}
      {trace && (
        <section className="space-y-4 rounded-xl border border-border bg-card p-4">
          <div>
            <h2 className="font-semibold">Span timeline</h2>
            <p className="break-all text-xs text-muted-foreground">Trace {trace.trace_id}</p>
          </div>
          {!timeline.length && <p className="text-sm text-muted-foreground">No spans were recorded for this run.</p>}
          <ol className="space-y-3">
            {timeline.map(({ span, left, width, durationMs }) => (
              <TraceRow key={span.span_id} span={span} left={left} width={width} durationMs={durationMs} />
            ))}
          </ol>
        </section>
      )}
    </main>
  );
}

function TraceRow({ span, left, width, durationMs }: { span: TraceSpan; left: number; width: number; durationMs: number }) {
  return (
    <li className="rounded-md border border-border p-3">
      <div className="flex flex-wrap justify-between gap-2 text-sm">
        <span className="font-medium">{span.name}</span>
        <span className={span.status === "error" ? "text-destructive" : "text-muted-foreground"}>
          {durationMs.toFixed(2)} ms · {span.status}
        </span>
      </div>
      <div className="relative mt-3 h-2 overflow-hidden rounded bg-muted" aria-label={`${span.name} duration bar`}>
        <div className="absolute h-full rounded bg-primary" style={{ left: `${left}%`, width: `${Math.min(width, 100 - left)}%` }} />
      </div>
      {span.parent_span_id && <p className="mt-2 break-all text-xs text-muted-foreground">Parent span: {span.parent_span_id}</p>}
      {Object.keys(span.attributes).length > 0 && (
        <details className="mt-2 text-xs">
          <summary className="cursor-pointer text-muted-foreground">Attributes</summary>
          <pre className="mt-2 whitespace-pre-wrap break-words">{JSON.stringify(span.attributes, null, 2)}</pre>
        </details>
      )}
    </li>
  );
}
