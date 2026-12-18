from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from timecapsule import TimeCapsule
from timecapsule.transport import TimeCapsuleTransport

from demo.checkout_service.app.transports import SimulatedUpstreamTransport


class OrderItem(BaseModel):
    sku: str = Field(..., min_length=2)
    quantity: int = Field(default=1, ge=1, le=100)


class CheckoutRequest(BaseModel):
    order_id: str = Field(default="ORD-101")
    customer_id: str = Field(default="CUST-42")
    items: list[OrderItem] = Field(
        default_factory=lambda: [OrderItem(sku="SKU-ENT-500", quantity=1)]
    )
    promo_code: str | None = None
    scenario: str = Field(default="healthy")


def create_app(*, replay_mode: bool = False, capsule: TimeCapsule | None = None) -> FastAPI:
    """Create the instrumented checkout-service FastAPI application."""
    api_url = os.environ.get("DEMO_TIMECAPSULE_API_URL", "http://localhost:8000")
    api_key = os.environ.get("DEMO_TIMECAPSULE_API_KEY", "")
    service_name = os.environ.get("DEMO_SERVICE_NAME", "checkout-service")
    environment = os.environ.get("DEMO_SERVICE_ENV", "development")

    tc = capsule or TimeCapsule(
        service_name=service_name,
        environment=environment,
        api_url=api_url,
        api_key=api_key,
        enabled=not replay_mode,
        capture_request_body=True,
        capture_response_body=True,
    )

    app = FastAPI(
        title="TimeCapsule Demo — Checkout Service",
        version="0.1.0",
    )
    tc.instrument(app)

    upstream_transport = TimeCapsuleTransport(
        base_transport=SimulatedUpstreamTransport(),
        capture_request_body=True,
        capture_response_body=True,
    )

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    @app.post("/orders/checkout")
    async def checkout(order: CheckoutRequest) -> JSONResponse:
        headers = {"x-demo-scenario": order.scenario}
        inventory_attempts = 0

        async with httpx.AsyncClient(transport=upstream_transport, timeout=2.0) as client:
            # 1. Check inventory with 1 automatic retry on HTTP 503
            inventory_resp: httpx.Response | None = None
            for attempt in range(2):
                inventory_attempts = attempt + 1
                try:
                    inventory_resp = await client.post(
                        "http://inventory.internal/v1/inventory/check",
                        json={
                            "order_id": order.order_id,
                            "items": [item.model_dump() for item in order.items],
                        },
                        headers=headers,
                    )
                    if inventory_resp.status_code < 500:
                        break
                except httpx.TimeoutException as exc:
                    return JSONResponse(
                        status_code=504,
                        content={
                            "order_id": order.order_id,
                            "status": "failed",
                            "reason": "inventory_timeout",
                            "detail": str(exc),
                            "total": 0,
                        },
                    )
                except httpx.HTTPError as exc:
                    return JSONResponse(
                        status_code=502,
                        content={
                            "order_id": order.order_id,
                            "status": "failed",
                            "reason": "inventory_connection_error",
                            "detail": str(exc),
                            "total": 0,
                        },
                    )

            if inventory_resp is None or inventory_resp.status_code >= 500:
                status = inventory_resp.status_code if inventory_resp is not None else 503
                return JSONResponse(
                    status_code=status,
                    content={
                        "order_id": order.order_id,
                        "status": "failed",
                        "reason": "inventory_unavailable",
                        "attempts": inventory_attempts,
                        "total": 0,
                    },
                )

            inv_data = inventory_resp.json()
            if not inv_data.get("available", False):
                return JSONResponse(
                    status_code=409,
                    content={
                        "order_id": order.order_id,
                        "status": "rejected",
                        "reason": "out_of_stock",
                        "unavailable_skus": inv_data.get("unavailable_skus", []),
                        "total": 0,
                    },
                )

            # 2. Calculate pricing via upstream pricing service
            try:
                pricing_resp = await client.post(
                    "http://pricing.internal/v1/pricing/calculate",
                    json={
                        "order_id": order.order_id,
                        "items": [item.model_dump() for item in order.items],
                        "promo_code": order.promo_code,
                    },
                    headers=headers,
                )
            except httpx.TimeoutException as exc:
                return JSONResponse(
                    status_code=504,
                    content={
                        "order_id": order.order_id,
                        "status": "failed",
                        "reason": "pricing_timeout",
                        "detail": str(exc),
                        "total": 0,
                    },
                )
            except httpx.HTTPError as exc:
                return JSONResponse(
                    status_code=502,
                    content={
                        "order_id": order.order_id,
                        "status": "failed",
                        "reason": "pricing_connection_error",
                        "detail": str(exc),
                        "total": 0,
                    },
                )

            if pricing_resp.status_code >= 500:
                return JSONResponse(
                    status_code=502,
                    content={
                        "order_id": order.order_id,
                        "status": "failed",
                        "reason": "pricing_upstream_error",
                        "upstream_status": pricing_resp.status_code,
                        "total": 0,
                    },
                )

            pricing_data: dict[str, Any] = pricing_resp.json()
            if "total" not in pricing_data or pricing_data.get("total") is None:
                return JSONResponse(
                    status_code=502,
                    content={
                        "order_id": order.order_id,
                        "status": "failed",
                        "reason": "invalid_pricing_response",
                        "total": 0,
                    },
                )

        # 3. Internal aggregation span
        with tc.span("checkout.finalize_order", attributes={"order_id": order.order_id}):
            total = pricing_data["total"]
            result = {
                "order_id": order.order_id,
                "customer_id": order.customer_id,
                "status": "success",
                "warehouse": inv_data.get("warehouse", "us-east-1"),
                "subtotal": pricing_data.get("subtotal", total),
                "discount": pricing_data.get("discount", 0.0),
                "total": total,
                "currency": pricing_data.get("currency", "USD"),
                "inventory_attempts": inventory_attempts,
                "scenario": order.scenario,
            }
        return JSONResponse(status_code=200, content=result)

    @app.post("/scenarios/trigger/{scenario_name}")
    async def trigger_scenario(scenario_name: str) -> JSONResponse:
        allowed = {
            "healthy",
            "inventory_503",
            "pricing_timeout",
            "slow_dependency",
            "unexpected_response",
            "retry_recovered",
        }
        if scenario_name not in allowed:
            raise HTTPException(status_code=400, detail=f"Unknown scenario '{scenario_name}'")
        order = CheckoutRequest(
            order_id=f"ORD-{scenario_name.upper()[:6]}",
            items=[OrderItem(sku="SKU-ENT-500", quantity=1)],
            promo_code="CAPSULE15" if scenario_name == "healthy" else None,
            scenario=scenario_name,
        )
        return await checkout(order)

    return app


app = create_app()
