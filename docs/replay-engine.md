# Replay Engine & Worker Design

## Replay Sequence

```mermaid
sequenceDiagram
    autonumber
    participant UI as Developer Console
    participant API as TimeCapsule API
    participant DB as PostgreSQL
    participant W as Replay Worker
    participant Eng as ReplayEngine
    participant ASGI as Isolated ASGI App

    UI->>API: POST /api/v1/traces/{id}/replays (fault_configuration)
    API->>DB: Insert ReplayJob (status=pending)
    API-->>UI: 202 Accepted (job_id)
    W->>DB: SELECT ... FOR UPDATE SKIP LOCKED
    DB-->>W: Claimed ReplayJob (status=running, lease_expires_at)
    W->>DB: Load Trace + Child Client Spans
    W->>Eng: execute_replay(trace, spans, fault_config)
    Eng->>Eng: Build FixtureMatcher (FIFO) & ReplayTransport
    Eng->>Eng: Enable block_real_network_calls() + ContextVar override
    Eng->>ASGI: In-process ASGITransport request (x-timecapsule-replay: 1)
    ASGI->>Eng: Outgoing HTTPX call intercepted by ReplayTransport
    Eng-->>ASGI: Recorded fixture response or injected fault
    ASGI-->>Eng: Replayed HTTP response
    Eng->>Eng: Structural JSON & status comparison
    W->>DB: Save ReplayResult + mark job completed
    UI->>API: Poll GET /api/v1/replays/{job_id}
    API-->>UI: Completed ReplayResult + differences
```

## Worker Job State Machine

```mermaid
flowchart TD
    Pending["pending"] -->|"Worker claims via FOR UPDATE SKIP LOCKED"| Running["running\n(worker_id, lease_expires_at)"]
    Running -->|"Periodic heartbeat extends lease"| Running
    Running -->|"ReplayEngine succeeds"| Completed["completed\n(ReplayResult persisted)"]
    Running -->|"Exception & attempts < max_attempts"| Pending
    Running -->|"Exception & attempts >= max_attempts"| Failed["failed\n(error_message saved)"]
    Running -->|"Lease expires (worker crash)"| Recovery["recover_expired_leases()"]
    Recovery -->|"attempts < max_attempts"| Pending
    Recovery -->|"attempts >= max_attempts"| Failed
```

## Deterministic Fixture Matching

For every recorded `client` span sorted chronologically by `started_at`:
1. Normalize URL: lowercase scheme and host, preserve path, sort query parameters lexicographically.
2. Compute canonical request body fingerprint: SHA-256 of compact sorted-key JSON (`separators=(",", ":")`) or raw UTF-8 text.
3. During replay, incoming HTTPX calls are matched in **FIFO order**:
   - **Pass 1 (`exact_method_url_body_fifo`)**: first unconsumed fixture matching `(method, normalized_url, body_fingerprint)`.
   - **Pass 2 (`method_url_fifo_fallback`)**: first unconsumed fixture matching `(method, normalized_url)` (supports traces recorded with `capture_request_body=False`).
   - **Unmatched**: returns HTTP `502` with `X-TimeCapsule-Replay-Mismatch: true` and records diagnostic metadata without ever touching the real network.

## Fault Injection Profiles

| Profile | Behavior |
|---|---|
| `normal` | Returns recorded fixture response or replays recorded transport exception. |
| `http_500` | Overrides matched dependency call with HTTP `500` JSON error. |
| `connection_error` | Raises `httpx.ConnectError` on dependency calls. |
| `timeout` | Raises `httpx.ReadTimeout` on dependency calls. |
| `injected_latency` | Awaits configurable `delay_ms` (capped at `TIMECAPSULE_REPLAY_MAX_INJECTED_DELAY_MS`, default 10,000ms) before returning fixture. |
| `custom_status` | Returns `custom_status_code` and optional `custom_response_body`. |
| `selected_dependency_failure` | Applies failure (`http_status`, `connection_error`, or `timeout`) only when `call_index == target_span_index` or `target_url_contains` matches the request URL. |

## Known Limitations

- Arbitrary local filesystem mutations, direct SQL queries, Redis/gRPC/socket calls not routed through `TimeCapsuleTransport`, and external side effects are **not** captured or virtualized in v1.
- Nondeterministic response fields (timestamps, generated UUIDs) should be listed in `ignored_json_paths` during replay comparison.
