# Python SDK Integration Guide (`timecapsule-sdk`)

## Installation

From the repository root:

```bash
pip install -e sdk/python
```

## Instrumenting a FastAPI Application

```python
import httpx
from fastapi import FastAPI
from timecapsule import TimeCapsule
from timecapsule.transport import TimeCapsuleTransport

app = FastAPI()

capsule = TimeCapsule(
    service_name="checkout-service",
    environment="production",
    api_url="https://timecapsule-api.example.com",
    api_key="tc_live_...",
    capture_request_body=True,
    capture_response_body=True,
    max_payload_bytes=65536,
    redacted_fields=["ssn", "card_number", "cvv"],
)
capsule.instrument(app)

# Reuse this transport for outgoing HTTPX AsyncClient calls
http_client = httpx.AsyncClient(
    transport=TimeCapsuleTransport(base_transport=httpx.AsyncHTTPTransport())
)
```

For synchronous `httpx.Client` calls, wrap `httpx.HTTPTransport()` with `SyncTimeCapsuleTransport`.

## Recording Internal Spans

```python
with capsule.span("checkout.calculate_total", attributes={"currency": "USD"}):
    total = compute_total(items)
```

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `TIMECAPSULE_SERVICE_NAME` | `python-service` | Logical service name |
| `TIMECAPSULE_ENVIRONMENT` | `development` | Deployment environment |
| `TIMECAPSULE_API_URL` | `http://localhost:8000` | TimeCapsule API base URL |
| `TIMECAPSULE_API_KEY` | `""` | Scoped project ingestion key |
| `TIMECAPSULE_ENABLED` | `true` | Master enable/disable flag |
| `TIMECAPSULE_CAPTURE_REQUEST_BODY` | `false` | Opt-in inbound body capture |
| `TIMECAPSULE_CAPTURE_RESPONSE_BODY` | `false` | Opt-in response body capture |
| `TIMECAPSULE_MAX_PAYLOAD_BYTES` | `65536` | Truncation threshold per payload |
| `TIMECAPSULE_QUEUE_SIZE` | `500` | Bounded async exporter queue capacity |
| `TIMECAPSULE_REDACTED_FIELDS` | `""` | Comma-separated JSON field names to redact |
