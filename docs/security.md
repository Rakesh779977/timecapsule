# Security & Privacy Architecture

## Authorization Notice

> [!IMPORTANT]
> Operators must obtain explicit authorization and ensure compliance with applicable privacy policies before recording production request or response payloads.

## Privacy & Redaction Controls

1. **Opt-In Body Capture**: Both `capture_request_body` and `capture_response_body` default to `False` in `TimeCapsuleConfig` and must be explicitly enabled.
2. **Mandatory Header Redaction**: `Authorization`, `Proxy-Authorization`, `Cookie`, `Set-Cookie`, `X-API-Key`, `X-Auth-Token`, `X-CSRF-Token`, and `X-Session-Token` are always replaced with `[REDACTED]` in both the SDK and backend ingestion layer.
3. **Sensitive JSON Field Redaction**: Keys containing `password`, `passwd`, `secret`, `token`, `api_key`, `access_token`, `refresh_token`, `private_key`, `card_number`, `cvv`, or `ssn` (plus per-project configured `redacted_fields`) are recursively redacted.
4. **Payload Caps & Binary Skipping**: Payloads exceeding `max_payload_bytes` are truncated, and binary/streaming MIME types (`application/octet-stream`, `image/*`, `multipart/form-data`, `text/event-stream`, etc.) are never captured.
5. **Data Deletion & Retention**: Individual traces can be deleted via `DELETE /api/v1/traces/{id}` and expired traces can be purged per project retention policy via `POST /api/v1/projects/{id}/retention/purge`.

## Authentication & API Security

- **Admin Sessions**: Signed `itsdangerous` tokens stored in `HttpOnly` cookies (`SameSite=Lax` in development, `SameSite=None; Secure` in cross-origin HTTPS production).
- **CSRF Protection**: State-changing authenticated endpoints (`POST`, `PUT`, `PATCH`, `DELETE`) require a valid `X-CSRF-Token` header matching the signed session claim.
- **Ingestion Keys**: Project API keys (`tc_live_...`) are returned once at creation and stored solely as SHA-256 digests (`key_hash`). Revocation takes effect immediately.
- **Production Guardrails**: When `TIMECAPSULE_ENV=production`, startup aborts if `TIMECAPSULE_SECRET_KEY` (< 32 chars or default), `TIMECAPSULE_ADMIN_PASSWORD` (< 12 chars or default), or `TIMECAPSULE_COOKIE_SECURE=false` are detected.
- **Rate Limiting & ORM**: Sliding-window rate limits protect `/api/v1/auth/login` and `/api/v1/ingest/traces`. All database queries use parameterized SQLAlchemy 2 ORM expressions.
