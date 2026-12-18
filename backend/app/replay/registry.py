from __future__ import annotations

from collections.abc import Callable
from typing import Any

ASGIAppFactory = Callable[[], Any]


class ReplayAppRegistry:
    """Registry mapping service names to isolated ASGI application factories for replay."""

    def __init__(self) -> None:
        self._factories: dict[str, ASGIAppFactory] = {}

    def register(self, service_name: str, factory: ASGIAppFactory) -> None:
        self._factories[service_name.strip().lower()] = factory

    def get_app(self, service_name: str) -> Any:
        key = service_name.strip().lower()
        if key in self._factories:
            return self._factories[key]()

        # Lazy default registration for the built-in checkout-service demo
        if key in {"checkout-service", "checkout_service"}:
            from demo.checkout_service.app.main import create_app

            return create_app(replay_mode=True)

        raise KeyError(
            f"No replayable ASGI application registered for service '{service_name}'. "
            "Supported registered targets: checkout-service."
        )


replay_registry = ReplayAppRegistry()
