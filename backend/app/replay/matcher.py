from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse


def normalize_url(raw_url: str) -> str:
    """Normalize scheme, host, path, and sorted query params for matching."""
    parsed = urlparse(raw_url)
    scheme = parsed.scheme.lower() or "http"
    netloc = parsed.netloc.lower()
    path = parsed.path or "/"
    query_pairs = sorted(parse_qsl(parsed.query, keep_blank_values=True))
    query = urlencode(query_pairs)
    return urlunparse((scheme, netloc, path, "", query, ""))


def compute_body_fingerprint(body_snapshot: dict[str, Any] | bytes | str | None) -> str:
    """Compute a deterministic SHA-256 fingerprint of a request body."""
    if body_snapshot is None:
        return "empty"
    if isinstance(body_snapshot, bytes):
        if not body_snapshot:
            return "empty"
        try:
            parsed = json.loads(body_snapshot.decode("utf-8"))
            canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"))
            return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        except Exception:
            return hashlib.sha256(body_snapshot).hexdigest()
    if isinstance(body_snapshot, str):
        if not body_snapshot:
            return "empty"
        return hashlib.sha256(body_snapshot.encode("utf-8")).hexdigest()
    if isinstance(body_snapshot, dict):
        if not body_snapshot.get("captured", True):
            return "uncaptured"
        if body_snapshot.get("json") is not None:
            canonical = json.dumps(body_snapshot["json"], sort_keys=True, separators=(",", ":"))
            return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        text = body_snapshot.get("text")
        if text:
            return hashlib.sha256(str(text).encode("utf-8")).hexdigest()
        return "empty"
    return "empty"


@dataclass
class RecordedDependencyFixture:
    index: int
    span_id: str
    span_name: str
    method: str
    raw_url: str
    normalized_url: str
    body_fingerprint: str
    status_code: int | None
    response_headers: dict[str, str]
    response_body_bytes: bytes
    error_details: dict[str, Any] | None
    consumed: bool = False


def _snapshot_to_bytes(response_snapshot: dict[str, Any] | None) -> bytes:
    if not response_snapshot:
        return b""
    body = response_snapshot.get("body")
    if not isinstance(body, dict):
        return b""
    if body.get("json") is not None:
        return json.dumps(body["json"]).encode("utf-8")
    text = body.get("text")
    if text is not None:
        return str(text).encode("utf-8")
    return b""


class FixtureMatcher:
    """Deterministic FIFO fixture matcher for recorded outbound HTTP dependency spans."""

    def __init__(self, fixtures: list[RecordedDependencyFixture]) -> None:
        self.fixtures = fixtures

    @classmethod
    def from_spans(cls, spans: list[Any]) -> FixtureMatcher:
        client_spans = [
            s
            for s in sorted(spans, key=lambda item: getattr(item, "started_at", 0))
            if getattr(s, "kind", "") == "client"
        ]
        fixtures: list[RecordedDependencyFixture] = []
        for idx, span in enumerate(client_spans):
            req_snap = getattr(span, "request_snapshot", None) or {}
            resp_snap = getattr(span, "response_snapshot", None) or {}
            attrs = getattr(span, "attributes", None) or {}

            method = str(req_snap.get("method") or attrs.get("http.method") or "GET").upper()
            raw_url = str(req_snap.get("url") or attrs.get("http.url") or "")
            norm_url = normalize_url(raw_url)
            fingerprint = compute_body_fingerprint(req_snap.get("body"))

            status_code = resp_snap.get("status_code")
            if status_code is None:
                status_code = attrs.get("http.status_code")

            raw_headers = resp_snap.get("headers") or {}
            headers = {
                str(k): str(v)
                for k, v in raw_headers.items()
                if str(k).lower() not in {"content-length", "transfer-encoding", "content-encoding"}
            }

            fixtures.append(
                RecordedDependencyFixture(
                    index=idx,
                    span_id=getattr(span, "span_id", f"span-{idx}"),
                    span_name=getattr(span, "name", f"{method} {norm_url}"),
                    method=method,
                    raw_url=raw_url,
                    normalized_url=norm_url,
                    body_fingerprint=fingerprint,
                    status_code=int(status_code) if status_code is not None else None,
                    response_headers=headers,
                    response_body_bytes=_snapshot_to_bytes(resp_snap),
                    error_details=getattr(span, "error_details", None),
                )
            )
        return cls(fixtures)

    def match(
        self,
        method: str,
        url: str,
        body_bytes: bytes,
    ) -> tuple[RecordedDependencyFixture | None, str]:
        """Match an outgoing HTTP call against unconsumed recorded fixtures in FIFO order."""
        req_method = method.upper()
        req_url = normalize_url(url)
        req_fp = compute_body_fingerprint(body_bytes)

        # Pass 1: exact method + normalized URL + body fingerprint (FIFO)
        for fixture in self.fixtures:
            if fixture.consumed:
                continue
            if (
                fixture.method == req_method
                and fixture.normalized_url == req_url
                and fixture.body_fingerprint == req_fp
            ):
                fixture.consumed = True
                return fixture, "exact_method_url_body_fifo"

        # Pass 2: method + normalized URL fallback (e.g., when body capture was disabled)
        for fixture in self.fixtures:
            if fixture.consumed:
                continue
            if fixture.method == req_method and fixture.normalized_url == req_url:
                fixture.consumed = True
                return fixture, "method_url_fifo_fallback"

        return None, "unmatched"
