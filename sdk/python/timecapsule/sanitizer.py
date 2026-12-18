from __future__ import annotations

import json
from collections.abc import Iterable
from typing import Any

REDACTED_PLACEHOLDER = "[REDACTED]"

DEFAULT_SENSITIVE_HEADERS = {
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "x-auth-token",
    "x-csrf-token",
    "x-session-token",
}

DEFAULT_SENSITIVE_FIELDS = {
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_token",
    "refresh_token",
    "private_key",
    "client_secret",
    "card_number",
    "cvv",
    "ssn",
}

BINARY_OR_STREAMING_PREFIXES = (
    "application/octet-stream",
    "image/",
    "video/",
    "audio/",
    "multipart/form-data",
    "text/event-stream",
    "application/pdf",
    "application/zip",
)


def is_binary_or_streaming(content_type: str | None) -> bool:
    if not content_type:
        return False
    lowered = content_type.split(";", 1)[0].strip().lower()
    return any(lowered.startswith(prefix) for prefix in BINARY_OR_STREAMING_PREFIXES)


def sanitize_headers(
    headers: Iterable[tuple[str | bytes, str | bytes]] | dict[str, str],
    extra_redacted_headers: Iterable[str] = (),
) -> dict[str, str]:
    sensitive = DEFAULT_SENSITIVE_HEADERS | {h.lower() for h in extra_redacted_headers}
    items = headers.items() if isinstance(headers, dict) else headers
    sanitized: dict[str, str] = {}
    for raw_k, raw_v in items:
        k = raw_k.decode("latin-1") if isinstance(raw_k, bytes) else str(raw_k)
        v = raw_v.decode("latin-1") if isinstance(raw_v, bytes) else str(raw_v)
        if k.lower() in sensitive:
            sanitized[k] = REDACTED_PLACEHOLDER
        else:
            sanitized[k] = v
    return sanitized


def sanitize_data(
    value: Any,
    extra_redacted_fields: Iterable[str] = (),
    *,
    max_depth: int = 12,
) -> Any:
    if max_depth <= 0:
        return "[TRUNCATED_DEPTH]"
    sensitive = DEFAULT_SENSITIVE_FIELDS | {f.lower() for f in extra_redacted_fields}

    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            key_lower = str(k).lower()
            if any(tok in key_lower for tok in sensitive):
                result[str(k)] = REDACTED_PLACEHOLDER
            else:
                result[str(k)] = sanitize_data(v, extra_redacted_fields, max_depth=max_depth - 1)
        return result
    if isinstance(value, list):
        return [
            sanitize_data(item, extra_redacted_fields, max_depth=max_depth - 1) for item in value
        ]
    return value


def sanitize_body(
    raw_bytes: bytes | None,
    content_type: str | None,
    *,
    capture_enabled: bool,
    max_payload_bytes: int,
    extra_redacted_fields: Iterable[str] = (),
) -> dict[str, Any]:
    """Convert raw HTTP payload bytes into a safe, bounded, redacted snapshot."""
    if not capture_enabled:
        return {"captured": False, "reason": "capture_disabled"}
    if not raw_bytes:
        return {"captured": True, "size_bytes": 0, "json": None, "text": None}
    if is_binary_or_streaming(content_type):
        return {
            "captured": False,
            "reason": "binary_or_streaming_skipped",
            "content_type": content_type,
            "size_bytes": len(raw_bytes),
        }

    total_size = len(raw_bytes)
    truncated = total_size > max_payload_bytes
    sliced = raw_bytes[:max_payload_bytes]

    try:
        decoded = sliced.decode("utf-8")
    except UnicodeDecodeError:
        return {
            "captured": False,
            "reason": "non_utf8_payload_skipped",
            "size_bytes": total_size,
        }

    is_json = bool(content_type and "json" in content_type.lower()) or decoded.lstrip().startswith(
        ("{", "[")
    )
    if is_json and not truncated:
        try:
            parsed = json.loads(decoded)
            return {
                "captured": True,
                "size_bytes": total_size,
                "truncated": False,
                "json": sanitize_data(parsed, extra_redacted_fields),
            }
        except json.JSONDecodeError:
            pass

    return {
        "captured": True,
        "size_bytes": total_size,
        "truncated": truncated,
        "text": decoded,
    }
