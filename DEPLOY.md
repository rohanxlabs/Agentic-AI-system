# Deployment notes

The supported shape is one Docker host for the FastAPI backend and one Node.js
host for the Next.js frontend. Keep the backend private to the frontend host or
restrict direct API access at the network edge. The API uses one shared key and
does not provide per-user isolation.

## Backend host

Build the repository Dockerfile and deploy the image with port `8000` reachable
from the frontend host. Set these environment variables in the host's secret
manager or deployment settings; do not copy secrets into the image:

| Variable | Production setting |
|---|---|
| `APP_ENV` | `production` |
| `API_AUTH_KEY` | Long random secret; required and validated at startup |
| `GROQ_API_KEY` | Provider key supplied by the owner |
| `PORT` | Host-assigned port, or `8000` |
| `ENABLE_LTM` | `false` by default; enable only when local persistent storage is configured |
| `CORS_ORIGINS` | Exact frontend origin(s), comma-separated |
| `TRUST_PROXY` | `true` only when a trusted proxy is the only path to the API |
| `WEB_SEARCH_ENABLED` | `false` unless demo-only live search is intentionally enabled |

Use `/ready` as the platform readiness probe. It reports configuration
readiness and does not call the provider. Keep a writable persistent volume for
`logs/` if trace retention across restarts is required. The included image does
not declare a volume, so traces otherwise use container-local storage.

## Frontend host

Build and run the `frontend/` app with Node.js 20. Configure these server-side
variables in the frontend host:

| Variable | Setting |
|---|---|
| `AGENT_API_URL` | Backend base URL reachable from the frontend server |
| `API_AUTH_KEY` | Same secret as the backend; server-only, never `NEXT_PUBLIC_*` |
| `NEXT_PUBLIC_APP_URL` | Public frontend origin, if needed for metadata |

The Next.js route handler injects `X-API-Key` while proxying requests to the
backend. Do not expose the backend key to browser code. Configure the backend
`CORS_ORIGINS` with the public frontend origin and use HTTPS at both public
boundaries.

## Local Compose

For local review, copy `.env.example` to `.env`, provide a real provider key and
a long random `API_AUTH_KEY`, then run `docker compose up --build`. Compose
starts the API and a Next.js development server; it is a local demonstration
setup, not the production frontend build configuration.
