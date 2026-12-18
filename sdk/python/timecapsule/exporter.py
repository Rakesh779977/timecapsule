from __future__ import annotations

import contextlib
import logging
import queue
import threading
import time
from typing import Any

import httpx

logger = logging.getLogger("timecapsule.exporter")


class AsyncTraceExporter:
    """Bounded, non-blocking background trace exporter with retry handling."""

    def __init__(
        self,
        *,
        api_url: str,
        api_key: str,
        queue_size: int = 500,
        timeout_seconds: float = 5.0,
        max_retries: int = 3,
        enabled: bool = True,
        client: httpx.Client | None = None,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.enabled = enabled
        self._queue: queue.Queue[dict[str, Any] | None] = queue.Queue(maxsize=max(1, queue_size))
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._started = False
        self._worker: threading.Thread | None = None
        self._external_client = client
        self._client: httpx.Client | None = client

        # Observability counters for SDK health & testing
        self.exported_count = 0
        self.dropped_count = 0
        self.failed_count = 0

    def start(self) -> None:
        with self._lock:
            if self._started or not self.enabled:
                return
            if self._client is None:
                self._client = httpx.Client(
                    transport=httpx.HTTPTransport(retries=0),
                    timeout=self.timeout_seconds,
                )
            self._stop_event.clear()
            self._worker = threading.Thread(
                target=self._run_loop,
                name="timecapsule-exporter",
                daemon=True,
            )
            self._worker.start()
            self._started = True

    def enqueue(self, trace_payload: dict[str, Any]) -> bool:
        """Enqueue a trace without blocking the request path."""
        if not self.enabled or not self.api_key:
            return False
        if not self._started:
            self.start()
        try:
            self._queue.put_nowait(trace_payload)
            return True
        except queue.Full:
            self.dropped_count += 1
            logger.warning("TimeCapsule exporter queue full; dropping trace.")
            return False

    def flush(self, timeout: float = 5.0) -> bool:
        """Wait until all queued traces have been processed or timeout expires."""
        if not self._started:
            return True
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._queue.unfinished_tasks == 0:
                return True
            time.sleep(0.02)
        return self._queue.unfinished_tasks == 0

    def shutdown(self, timeout: float = 5.0) -> None:
        with self._lock:
            if not self._started:
                return
            self._stop_event.set()
            with contextlib.suppress(queue.Full):
                self._queue.put(None, timeout=0.5)
            worker = self._worker
            self._started = False

        if worker is not None:
            worker.join(timeout=timeout)
        if self._external_client is None and self._client is not None:
            self._client.close()
            self._client = None

    def _run_loop(self) -> None:
        while True:
            try:
                item = self._queue.get(timeout=0.25)
            except queue.Empty:
                if self._stop_event.is_set():
                    break
                continue

            if item is None:
                self._queue.task_done()
                break

            try:
                self._send_with_retries(item)
            except Exception as exc:  # pragma: no cover - defensive guard
                self.failed_count += 1
                logger.warning("Unexpected TimeCapsule export error: %s", type(exc).__name__)
            finally:
                self._queue.task_done()

    def _send_with_retries(self, payload: dict[str, Any]) -> None:
        if self._client is None:
            return
        endpoint = f"{self.api_url}/api/v1/ingest/traces"
        headers = {
            "X-API-Key": self.api_key,
            "Content-Type": "application/json",
        }

        for attempt in range(self.max_retries + 1):
            try:
                response = self._client.post(endpoint, json=payload, headers=headers)
                if 200 <= response.status_code < 300:
                    self.exported_count += 1
                    return
                if response.status_code < 500 and response.status_code != 429:
                    self.failed_count += 1
                    logger.warning("TimeCapsule rejected trace (%s)", response.status_code)
                    return
            except httpx.HTTPError:
                pass

            if attempt < self.max_retries:
                backoff = min(2.0, 0.1 * (2**attempt))
                time.sleep(backoff)

        self.failed_count += 1
        logger.warning("TimeCapsule failed to export trace after retries.")
