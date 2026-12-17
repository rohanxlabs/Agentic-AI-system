export type Theme = "light" | "dark" | "system";

export type RunRequest = {
  goal: string;
  session_id?: string;
  enable_tools?: boolean;
};

export type ToolResult = {
  ok: boolean;
  content: string;
  error_type: string | null;
  error_message: string | null;
  retry_after_s: number | null;
  truncated: boolean;
  latency_ms: number;
  attempts: number;
};

export type ToolCallRecord = {
  id: string;
  name: string;
  arguments: Record<string, unknown>;
  result: ToolResult;
  status: "ok" | "error" | "blocked";
  error_type: string | null;
  attempts: number;
};

export type Verdict = {
  verdict: "accept" | "revise";
  issues: string[];
  confidence: number;
};

export type StepRecord = {
  id: string;
  description: string;
  status: "done" | "failed" | "skipped";
  result_summary: string;
  tool_calls: ToolCallRecord[];
  revisions: number;
  verdict: Verdict | null;
  critique_unresolved: boolean;
};

export type RunResult = {
  run_id: string;
  trace_id: string;
  mode: "plain" | "full";
  status: "success" | "partial" | "failed" | "cancelled";
  failure_type: string | null;
  answer: string | null;
  answerable: boolean | null;
  confidence: number | null;
  steps: StepRecord[];
  usage: {
    llm_calls: number;
    tool_calls: number;
    tokens_in: number;
    tokens_out: number;
    cost_usd: number | null;
    wall_seconds: number;
  };
};

export type StreamEvent = {
  v: 2;
  seq: number;
  ts: string;
  run_id: string;
  type: string;
  data: Record<string, unknown>;
};

export type TraceSpan = {
  trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  name: string;
  start_time_ns: number;
  end_time_ns: number;
  status: string;
  attributes: Record<string, unknown>;
};

export type TraceResponse = {
  run_id: string;
  trace_id: string;
  spans: TraceSpan[];
  tree: unknown[];
};

export type NavItem = {
  label: string;
  href: string;
  icon?: React.ComponentType<{ className?: string }>;
  disabled?: boolean;
};

export type Breadcrumb = { label: string; href?: string };
