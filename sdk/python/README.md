# TimeCapsule Python SDK (`timecapsule-sdk`)

Production execution trace recorder and HTTPX instrumentation for Python FastAPI/Starlette services.

## Installation

```bash
pip install -e sdk/python
```

## Quickstart

```python
import httpx
from fastapi import FastAPI
from timecapsule import TimeCapsule
from timecapsule.transport import TimeCapsuleTransport

app = FastAPI()
capsule = TimeCapsule(
    service_name="checkout-service",
    api_url="http://localhost:8000",
    api_key="tc_live_...",
    capture_request_body=True,
    capture_response_body=True,
)
capsule.instrument(app)

http_client = httpx.AsyncClient(
    transport=TimeCapsuleTransport(base_transport=httpx.AsyncHTTPTransport())
)
```
