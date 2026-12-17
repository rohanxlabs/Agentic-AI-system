# M9 report - frontend

## Changed

- Added the catch-all Next.js route handler at `frontend/src/app/api/agent/[...path]/route.ts`. It sends API requests to the configured backend, adds `API_AUTH_KEY` server-side, and streams the upstream response body through. Browser code calls only same-origin `/api/agent/...` paths.
- Replaced the old frontend response/event types with the `RunResult` model and v2 SSE envelope. The workspace displays events during execution, final status and answer, step verdicts, tool results and attempts, usage totals, and a stop control backed by `AbortController`.
- Added `/runs/[id]` with an ordered span timeline from `/runs/{id}/trace`.
- Removed the public API-key setting, seven verified-unused dashboard hooks, and the listed unused UI components. Kept the non-streaming run hook and updated it to the new result contract.
- Removed unused direct frontend dependencies, including Axios, Recharts, and primitives used only by removed components. Updated the lockfile root dependencies.
- Removed `next/font/google` so the production build does not need a network fetch; system font stacks are used instead.

## Left for owner

- A manual streamed run against the configured live backend and a trace page opened for that finished run were not exercised here. No provider key was available, and no live provider was contacted.
- API proxy runtime configuration is server-only: `AGENT_API_URL` (defaults to `http://localhost:8000`) and optional `API_AUTH_KEY`.

## Checks

- `npm run lint`: passed with eight pre-existing unused-variable warnings outside the changed UI flow.
- `npm run build`: passed; Next generated `/api/agent/[...path]`, `/workspace`, and `/runs/[id]`.
- `scripts/check.sh`: passed after frontend changes.
- Source scan found no `NEXT_PUBLIC_API_KEY`, `NEXT_PUBLIC_API_URL`, Axios, Recharts, or deleted component imports in frontend source.

## Risks and uncertainty

- The run result/trace cache is process-local in the API, so a trace is available while that backend process retains the run, matching the current backend contract.
- Browser cancellation is passed through to the Next upstream fetch; a live disconnect/cancellation was not validated against a real agent run in this environment.
