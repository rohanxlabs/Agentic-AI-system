# Architecture note

## Deployment boundary

This application is single-tenant. A session ID is a capability that lets its
holder access the corresponding session; it is not an account or user identity.
The shared API key protects the API boundary. Deployments must keep that key on
the server and must not place it in browser bundles.

## M5 request path

```mermaid
sequenceDiagram
    participant Client
    participant API
    participant Session
    participant Manager
    Client->>API: POST /run or /run/stream
    API->>API: validate ID and API key
    API->>Session: acquire per-session lock
    API->>Manager: async run
    Manager-->>API: RunResult / SSE v2 events
    API->>Session: save accepted memory, release lock
    API-->>Client: result or event stream
```

## Security limits

Session IDs are syntax checked and their resolved memory paths are confined to
the session directory. Error responses contain an opaque `error_id`; details
remain in server logs. Forwarded client IP headers affect rate limiting only
when `TRUST_PROXY=true`, and then the deployment must ensure only a trusted
proxy can reach the application. The API key is shared by all clients, so this
design does not provide user-level isolation. Long-term memory is optional,
bounded, thresholded, and deleted with its session; old files expire by TTL.
