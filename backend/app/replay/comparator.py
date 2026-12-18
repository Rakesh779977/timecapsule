from __future__ import annotations

import fnmatch
from typing import Any


def _normalize_ignored_path(path: str) -> str:
    cleaned = path.strip()
    if cleaned.startswith("$."):
        cleaned = cleaned[2:]
    elif cleaned.startswith("$"):
        cleaned = cleaned[1:]
    return cleaned


def _is_ignored(path: str, ignored_patterns: list[str]) -> bool:
    if not path or not ignored_patterns:
        return False
    norm_path = _normalize_ignored_path(path)
    for pattern in ignored_patterns:
        norm_pat = _normalize_ignored_path(pattern)
        if norm_path == norm_pat or fnmatch.fnmatch(norm_path, norm_pat):
            return True
    return False


def diff_json_values(
    original: Any,
    replayed: Any,
    *,
    path: str = "$",
    ignored_paths: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Compute structured JSON path differences between original and replayed payloads."""
    ignored = ignored_paths or []
    if path != "$" and _is_ignored(path, ignored):
        return []

    if type(original) is not type(replayed):
        # Allow int vs float numeric comparison if numerically equal
        if (
            isinstance(original, int | float)
            and isinstance(replayed, int | float)
            and not isinstance(original, bool)
            and not isinstance(replayed, bool)
            and float(original) == float(replayed)
        ):
            return []
        return [
            {
                "path": path,
                "type": "type_mismatch",
                "original": original,
                "replayed": replayed,
            }
        ]

    if isinstance(original, dict):
        diffs: list[dict[str, Any]] = []
        orig_keys = set(original.keys())
        rep_keys = set(replayed.keys())

        for key in sorted(orig_keys - rep_keys):
            child_path = f"{path}.{key}" if path != "$" else f"$.{key}"
            if not _is_ignored(child_path, ignored):
                diffs.append(
                    {
                        "path": child_path,
                        "type": "missing",
                        "original": original[key],
                        "replayed": None,
                    }
                )

        for key in sorted(rep_keys - orig_keys):
            child_path = f"{path}.{key}" if path != "$" else f"$.{key}"
            if not _is_ignored(child_path, ignored):
                diffs.append(
                    {
                        "path": child_path,
                        "type": "unexpected",
                        "original": None,
                        "replayed": replayed[key],
                    }
                )

        for key in sorted(orig_keys & rep_keys):
            child_path = f"{path}.{key}" if path != "$" else f"$.{key}"
            diffs.extend(
                diff_json_values(
                    original[key],
                    replayed[key],
                    path=child_path,
                    ignored_paths=ignored,
                )
            )
        return diffs

    if isinstance(original, list):
        diffs = []
        max_len = max(len(original), len(replayed))
        for idx in range(max_len):
            item_path = f"{path}[{idx}]"
            if _is_ignored(item_path, ignored):
                continue
            if idx >= len(original):
                diffs.append(
                    {
                        "path": item_path,
                        "type": "unexpected",
                        "original": None,
                        "replayed": replayed[idx],
                    }
                )
            elif idx >= len(replayed):
                diffs.append(
                    {
                        "path": item_path,
                        "type": "missing",
                        "original": original[idx],
                        "replayed": None,
                    }
                )
            else:
                diffs.extend(
                    diff_json_values(
                        original[idx],
                        replayed[idx],
                        path=item_path,
                        ignored_paths=ignored,
                    )
                )
        return diffs

    if original != replayed:
        return [
            {
                "path": path,
                "type": "changed",
                "original": original,
                "replayed": replayed,
            }
        ]
    return []


def extract_comparable_body(response_snapshot: dict[str, Any]) -> Any:
    body = response_snapshot.get("body")
    if isinstance(body, dict):
        if body.get("json") is not None:
            return body["json"]
        if body.get("text") is not None:
            return body["text"]
        if body.get("captured") is False:
            return None
    return response_snapshot.get("json") or response_snapshot.get("text")


def compare_executions(
    *,
    original_status: int,
    replayed_status: int,
    original_response_snapshot: dict[str, Any],
    replayed_response_snapshot: dict[str, Any],
    ignored_json_paths: list[str] | None = None,
) -> tuple[bool, list[dict[str, Any]]]:
    """Compare original and replayed execution status codes and bodies."""
    differences: list[dict[str, Any]] = []
    if original_status != replayed_status:
        differences.append(
            {
                "path": "$.http.status_code",
                "type": "status_changed",
                "original": original_status,
                "replayed": replayed_status,
            }
        )

    orig_body = extract_comparable_body(original_response_snapshot)
    rep_body = extract_comparable_body(replayed_response_snapshot)
    if orig_body is not None or rep_body is not None:
        differences.extend(
            diff_json_values(
                orig_body,
                rep_body,
                path="$",
                ignored_paths=ignored_json_paths,
            )
        )

    response_match = original_status == replayed_status and len(differences) == 0
    return response_match, differences
