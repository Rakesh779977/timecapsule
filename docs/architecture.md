# TimeCapsule Architecture

**"Replay the bug, not the guess."**

TimeCapsule separates **trace collection** (inside instrumented FastAPI services), **storage & query** (FastAPI API + PostgreSQL), **isolated deterministic replay** (independent Replay Worker + Replay Engine), and **developer inspection** (React + TypeScript dashboard).

## High-Level Architecture

```mermaid
flowchart LR
    Client["Client / Caller"] -->|"HTTP Request"| DemoApp["Instrumented FastAPI App\n(e.g. checkout-service)"]
    DemoApp -->|"Outgoing HTTPX"| SDKTransport["TimeCapsuleTransport"]
    SDKTransport -->|"Live Mode"| Upstreams["External / Simulated Dependencies"]
    DemoApp -->|"Bounded Async Queue"| API["TimeCapsule API\n(FastAPI)"]
    API -->|"SQLAlchemy 2"| DB[("PostgreSQL 16\nTraces, Spans, ReplayJobs")]
    Worker["Replay Worker\n(FOR UPDATE SKIP LOCKED)"] -->|"Claim Jobs & Load Fixtures"| DB
    Worker -->|"Isolated ASGITransport"| ReplayEngine["Replay Engine\n+ ReplayTransport"]
    ReplayEngine -->|"Replay Mode (No Network)"| TargetASGI["Registered ASGI App"]
    Dashboard["React / TypeScript UI"] -->|"Cookie + CSRF Session"| API
```

## Trace Recording Sequence

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant MW as TimeCapsuleMiddleware
    participant App as FastAPI Endpoint
    participant HT as TimeCapsuleTransport
    participant Dep as Upstream Service
    participant Exp as AsyncTraceExporter
    participant API as TimeCapsule API

    Caller->>MW: POST /orders/checkout
    MW->>MW: Generate trace_id & root_span_id, set ContextVar
    MW->>App: Forward ASGI scope
    App->>HT: POST http://inventory.internal/v1/inventory/check
    HT->>Dep: Forward request with traceparent header
    Dep-->>HT: HTTP 200 / 503 / Timeout
    HT->>HT: Redact & record child client SpanRecord
    App-->>MW: JSONResponse
    MW->>MW: Build root server SpanRecord + sanitized snapshots
    MW-->>Caller: HTTP Response + X-TimeCapsule-Trace-Id
    MW->>Exp: queue.put_nowait(trace_payload)
    Exp->>API: POST /api/v1/ingest/traces (X-API-Key, async retries)
```

## Database Relationships

```mermaid
erDiagram
    PROJECT ||--o{ SERVICE : owns
    PROJECT ||--o{ API_KEY : scopes
    PROJECT ||--o{ TRACE : contains
    SERVICE ||--o{ TRACE : emits
    TRACE ||--o{ SPAN : contains
    TRACE ||--o{ REPLAY_JOB : triggers
    REPLAY_JOB ||--o| REPLAY_RESULT : produces

    PROJECT {
        string id PK
        string name
        jsonb capture_config
        int retention_days
        datetime created_at
    }
    SERVICE {
        string id PK
        string project_id FK
        string name
        string environment
        string sdk_version
        datetime last_seen_at
    }
    TRACE {
        string id PK
        string project_id FK
        string service_id FK
        string trace_id
        string root_span_id
        string request_method
        string request_path
        int request_status
        float duration_ms
        string status
    }
    SPAN {
        string id PK
        string trace_id FK
        string span_id
        string parent_span_id
        string name
        string kind
        string status
        float duration_ms
    }
    REPLAY_JOB {
        string id PK
        string trace_id FK
        string status
        jsonb fault_configuration
        string worker_id
        int attempts
        datetime lease_expires_at
    }
    REPLAY_RESULT {
        string id PK
        string replay_job_id FK
        int original_status
        int replayed_status
        bool response_match
        jsonb differences
        jsonb dependency_matches
    }
    API_KEY {
        string id PK
        string project_id FK
        string key_hash
        string key_prefix
        datetime revoked_at
    }
```

## Design Trade-Offs

1. **PostgreSQL as both primary store and replay job queue**: Using `SELECT ... FOR UPDATE SKIP LOCKED` with lease expiration and worker heartbeats avoids adding Redis/RabbitMQ to the operational footprint while guaranteeing atomic single-claim semantics across concurrent workers.
2. **Scoped FastAPI + HTTPX replay rather than VM/syscall replay**: Universal syscall-level deterministic replay of arbitrary Python programs introduces fragile kernel hooks. Restricting v1 to ASGI HTTP endpoints + instrumented HTTPX dependencies makes replay fast (~5ms), portable across Linux/macOS/Windows, and honest about boundaries.
3. **Pure ASGI middleware over Starlette `BaseHTTPMiddleware`**: Pure ASGI wrapping avoids Starlette's well-known `ContextVar` isolation issues and response streaming buffering overhead, preserving accurate parent-child span trees across async tasks.
