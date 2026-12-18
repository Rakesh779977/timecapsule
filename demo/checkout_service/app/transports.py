from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

SKU_CATALOG: dict[str, dict[str, Any]] = {
    "SKU-PRO-100": {"name": "TimeCapsule Pro License", "unit_price": 400.0, "stock": 50},
    "SKU-ENT-500": {"name": "Enterprise Replay Cluster", "unit_price": 1200.0, "stock": 15},
    "SKU-SDK-010": {"name": "SDK Support Pack", "unit_price": 150.0, "stock": 100},
}


class SimulatedUpstreamTransport(httpx.AsyncBaseTransport):
    """Deterministic in-memory transport simulating inventory and pricing microservices."""

    def __init__(self) -> None:
        self._attempt_counts: dict[str, int] = {}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        scenario = request.headers.get("x-demo-scenario", "healthy").lower()
        body_bytes = await request.aread()
        payload = json.loads(body_bytes.decode("utf-8")) if body_bytes else {}
        url_str = str(request.url)
        attempt_key = f"{payload.get('order_id', 'unknown')}:{request.url.path}"
        attempt = self._attempt_counts.get(attempt_key, 0) + 1
        self._attempt_counts[attempt_key] = attempt

        if "/inventory/check" in url_str:
            return await self._handle_inventory(request, payload, scenario, attempt)

        if "/pricing/calculate" in url_str:
            return await self._handle_pricing(request, payload, scenario, attempt)

        return httpx.Response(
            status_code=404,
            json={"error": f"Unknown simulated upstream endpoint: {url_str}"},
            request=request,
        )

    async def _handle_inventory(
        self,
        request: httpx.Request,
        payload: dict[str, Any],
        scenario: str,
        attempt: int,
    ) -> httpx.Response:
        if scenario == "inventory_503":
            return httpx.Response(
                status_code=503,
                json={
                    "service": "inventory-service",
                    "error": "Inventory shard unavailable",
                    "retryable": True,
                    "attempt": attempt,
                },
                request=request,
            )

        if scenario == "retry_recovered" and attempt == 1:
            return httpx.Response(
                status_code=503,
                json={
                    "service": "inventory-service",
                    "error": "Transient inventory lock contention",
                    "retryable": True,
                    "attempt": attempt,
                },
                request=request,
            )

        items = payload.get("items", [])
        unavailable = [
            item["sku"]
            for item in items
            if item.get("sku") not in SKU_CATALOG
            or int(item.get("quantity", 0)) > SKU_CATALOG[item["sku"]]["stock"]
        ]
        return httpx.Response(
            status_code=200,
            json={
                "service": "inventory-service",
                "available": len(unavailable) == 0,
                "unavailable_skus": unavailable,
                "warehouse": "us-east-1",
                "attempt": attempt,
            },
            request=request,
        )

    async def _handle_pricing(
        self,
        request: httpx.Request,
        payload: dict[str, Any],
        scenario: str,
        attempt: int,
    ) -> httpx.Response:
        if scenario == "pricing_timeout":
            raise httpx.ReadTimeout(
                "Pricing service did not respond within 1500ms",
                request=request,
            )

        if scenario == "slow_dependency":
            await asyncio.sleep(0.18)

        if scenario == "unexpected_response":
            return httpx.Response(
                status_code=200,
                json={
                    "service": "pricing-service",
                    "notice": "Schema v2 migration in progress",
                    "legacy_total_cents": None,
                },
                request=request,
            )

        items = payload.get("items", [])
        subtotal = 0.0
        for item in items:
            sku = item.get("sku", "")
            qty = int(item.get("quantity", 1))
            unit_price = float(SKU_CATALOG.get(sku, {"unit_price": 100.0})["unit_price"])
            subtotal += unit_price * qty

        promo = str(payload.get("promo_code") or "").upper()
        discount = round(subtotal * 0.15, 2) if promo == "CAPSULE15" else 0.0
        total = round(subtotal - discount, 2)

        return httpx.Response(
            status_code=200,
            json={
                "service": "pricing-service",
                "currency": "USD",
                "subtotal": round(subtotal, 2),
                "discount": discount,
                "total": total,
                "attempt": attempt,
            },
            request=request,
        )
