"use client";

import { useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { runSystemStream } from "@/services/api";
import type { RunResult, StreamEvent } from "@/types";

export default function Workspace() {
  const [goal, setGoal] = useState("");
  const [sessionId, setSessionId] = useState<string | undefined>(() => {
    if (typeof window === "undefined") return undefined;
    return new URLSearchParams(window.location.search).get("session_id")
      ?? window.localStorage.getItem("agentic_session_id")
      ?? undefined;
  });
  const [running, setRunning] = useState(false);
  const [events, setEvents] = useState<StreamEvent[]>([]);
  const [result, setResult] = useState<RunResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!goal.trim() || running) return;
    setRunning(true);
    setEvents([]);
    setResult(null);
    setError(null);
    const abortController = new AbortController();
    controller.current = abortController;
    try {
      for await (const item of runSystemStream(
        { goal: goal.trim(), session_id: sessionId, enable_tools: true },
        {
          signal: abortController.signal,
          onSessionId: (id) => {
            setSessionId(id);
            window.localStorage.setItem("agentic_session_id", id);
          },
        }
      )) {
        setEvents((current) => [...current, item]);
        if (item.type === "run_end" && item.data.result) {
          setResult(item.data.result as RunResult);
        }
        if (item.type === "error") {
          setError(String(item.data.message ?? "Run failed"));
        }
      }
    } catch (cause) {
      if ((cause as Error).name !== "AbortError") {
        setError((cause as Error).message || "Could not connect to the agent API");
      }
    } finally {
      controller.current = null;
      setRunning(false);
    }
  };

  const stopRun = () => controller.current?.abort();

  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 p-4 sm:p-8">
      <header>
        <p className="text-sm font-medium text-primary">Agent workspace</p>
        <h1 className="mt-1 text-3xl font-semibold tracking-tight">Run a task</h1>
        <p className="mt-2 text-sm text-muted-foreground">
          Follow planner, tool, and critic events as the run progresses.
        </p>
      </header>

      <form onSubmit={handleSubmit} className="space-y-3 rounded-xl border border-border bg-card p-4">
        <label htmlFor="goal" className="text-sm font-medium">Goal</label>
        <textarea
          id="goal"
          value={goal}
          onChange={(event) => setGoal(event.target.value)}
          disabled={running}
          required
          maxLength={2000}
          placeholder="Describe the task you want the agent to complete."
          className="min-h-28 w-full resize-y rounded-md border border-input bg-background p-3 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60"
        />
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-xs text-muted-foreground">{goal.length}/2000 characters</p>
          {running ? (
            <Button type="button" variant="destructive" onClick={stopRun}>Stop run</Button>
          ) : (
            <Button type="submit" disabled={!goal.trim()}>Run agent</Button>
          )}
        </div>
      </form>

      {error && <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm">{error}</p>}

      {result && (
        <section className="space-y-4 rounded-xl border border-border bg-card p-4" aria-label="Run result">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">Run {result.status}</h2>
              <p className="text-xs text-muted-foreground">{result.run_id} · {result.mode} mode</p>
            </div>
            <Link className="text-sm text-primary underline" href={`/runs/${encodeURIComponent(result.run_id)}`}>
              View trace
            </Link>
          </div>
          <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <Metric label="Tokens" value={`${result.usage.tokens_in} in / ${result.usage.tokens_out} out`} />
            <Metric label="Calls" value={`${result.usage.llm_calls} LLM / ${result.usage.tool_calls} tools`} />
            <Metric label="Duration" value={`${result.usage.wall_seconds.toFixed(2)} s`} />
            <Metric label="Cost" value={result.usage.cost_usd === null ? "n/a" : `$${result.usage.cost_usd.toFixed(4)}`} />
          </div>
          {result.failure_type && <p className="text-sm text-destructive">Failure: {result.failure_type}</p>}
          {result.answer !== null && (
            <div className="rounded-md bg-muted/60 p-3">
              <h3 className="mb-1 text-sm font-medium">Answer{result.answerable === null ? "" : result.answerable ? " · answerable" : " · unanswerable"}</h3>
              <p className="whitespace-pre-wrap text-sm">{result.answer}</p>
              {result.confidence !== null && <p className="mt-2 text-xs text-muted-foreground">Confidence: {result.confidence.toFixed(2)}</p>}
            </div>
          )}
          <div className="space-y-3">
            <h3 className="text-sm font-semibold">Steps ({result.steps.length})</h3>
            {result.steps.map((step) => (
              <article key={step.id} className="space-y-2 rounded-md border border-border p-3">
                <div className="flex flex-wrap justify-between gap-2 text-sm">
                  <span className="font-medium">{step.id}: {step.description}</span>
                  <span className="capitalize">{step.status}{step.critique_unresolved ? " · critique unresolved" : ""}</span>
                </div>
                <p className="whitespace-pre-wrap text-sm text-muted-foreground">{step.result_summary}</p>
                {step.verdict && <p className="text-xs text-muted-foreground">Critic: {step.verdict.verdict} ({step.verdict.confidence.toFixed(2)}){step.verdict.issues.length ? ` — ${step.verdict.issues.join("; ")}` : ""}</p>}
                {step.tool_calls.map((call) => (
                  <div key={call.id} className="rounded bg-muted/50 p-2 text-xs">
                    <p className="font-medium">{call.name} · {call.status} · {call.attempts} attempt(s){call.error_type ? ` · ${call.error_type}` : ""}</p>
                    <p className="mt-1 whitespace-pre-wrap break-words">{call.result.content}</p>
                  </div>
                ))}
              </article>
            ))}
          </div>
        </section>
      )}

      <section className="rounded-xl border border-border bg-card" aria-label="Live events">
        <div className="flex items-center justify-between border-b border-border p-4">
          <h2 className="font-semibold">Live run events</h2>
          <span className="text-xs text-muted-foreground">{running ? "Streaming" : `${events.length} events`}</span>
        </div>
        <ScrollArea className="h-80">
          <ol className="space-y-2 p-4">
            {events.map((item) => (
              <li key={`${item.run_id}-${item.seq}`} className="rounded-md bg-muted/50 p-3 text-sm">
                <div className="flex justify-between gap-3">
                  <span className="font-medium">{item.type.replaceAll("_", " ")}</span>
                  <span className="text-xs text-muted-foreground">#{item.seq}</span>
                </div>
                <pre className="mt-2 whitespace-pre-wrap break-words text-xs text-muted-foreground">{JSON.stringify(item.data, null, 2)}</pre>
              </li>
            ))}
            {!events.length && <li className="py-8 text-center text-sm text-muted-foreground">Run a task to see its event stream.</li>}
          </ol>
        </ScrollArea>
      </section>
    </main>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="rounded-md bg-muted/50 p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 text-sm font-medium">{value}</p></div>;
}
