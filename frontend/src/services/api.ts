import type { RunRequest, RunResult, StreamEvent, TraceResponse } from "@/types";

export type { StreamEvent };

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api/agent${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...init?.headers,
    },
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { error?: string; error_id?: string }
      | null;
    throw new Error(
      body?.error_id
        ? `${body.error ?? "Request failed"} (${body.error_id})`
        : `Request failed (${response.status})`
    );
  }
  return (await response.json()) as T;
}

export async function getRunTrace(runId: string): Promise<TraceResponse> {
  return apiFetch<TraceResponse>(`/runs/${encodeURIComponent(runId)}/trace`);
}

export async function runSystem(payload: RunRequest): Promise<RunResult> {
  return apiFetch<RunResult>("/run", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function* runSystemStream(
  payload: RunRequest,
  options?: { signal?: AbortSignal; onSessionId?: (id: string) => void }
): AsyncGenerator<StreamEvent, void, unknown> {
  const response = await fetch("/api/agent/run/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: options?.signal,
  });
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as
      | { error?: string; error_id?: string }
      | null;
    throw new Error(
      body?.error_id
        ? `${body.error ?? "Stream failed"} (${body.error_id})`
        : `Stream failed (${response.status})`
    );
  }
  const sessionId = response.headers.get("x-session-id");
  if (sessionId) options?.onSessionId?.(sessionId);

  const reader = response.body?.getReader();
  if (!reader) throw new Error("The stream response has no body");
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? "";
      for (const block of blocks) {
        const data = block
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        if (data && data !== "[DONE]") yield JSON.parse(data) as StreamEvent;
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}

export type { RunRequest, RunResult };
