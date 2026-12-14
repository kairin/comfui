"""Pure reconciliation of a saved run with a fresh, trusted adapter inspection.

An inspection is collected by the worker, never accepted as a browser request.
Grants are normalized for this attempt after policy and budget evaluation.
The caller must recheck them immediately before any subsequent submission.
"""

import math
import re
import time
from collections import defaultdict

_IDENTITY = ("run_id", "attempt_id", "revision", "plan_digest")
_JOB = ("item_id", "job_id", "prompt_id")


def _text(value):
    return isinstance(value, str) and bool(value)


def _has_valid_optional_identity(row):
    present = [field in row for field in _IDENTITY]
    if not any(present):
        # Older trusted adapters supplied the shared identity only at the
        # inspection level. Keep accepting that complete legacy shape.
        return True
    return all(present) and all(
        _text(row[field]) if field != "revision" else type(row[field]) is int
        for field in _IDENTITY
    )


def _valid_history(row):
    return (
        isinstance(row, dict)
        and all(_text(row.get(field)) for field in (*_JOB, "state"))
        and _has_valid_optional_identity(row)
    )


def _valid_receipt(row):
    files = row.get("files") if isinstance(row, dict) else None
    return (
        isinstance(row, dict)
        and all(_text(row.get(field)) for field in ("receipt_id", *_JOB))
        and _has_valid_optional_identity(row)
        and isinstance(files, dict)
        and all(
            _text(file_id)
            and isinstance(digest, str)
            and re.fullmatch("[0-9a-f]{64}", digest)
            for file_id, digest in files.items()
        )
    )


def _valid_grant(row):
    item_ids = row.get("item_ids") if isinstance(row, dict) else None
    action = row.get("action") if isinstance(row, dict) else None
    return (
        isinstance(row, dict)
        and _has_valid_optional_identity(row)
        and _text(action)
        and action in {"launch", "preview", "batch"}
        and type(row.get("revoked")) is bool
        and _valid_deadline(row.get("expires_at"))
        and isinstance(item_ids, list)
        and all(_text(item_id) for item_id in item_ids)
    )


def _valid_item(item):
    expected = item.get("expected_file_ids", []) if isinstance(item, dict) else None
    return (
        isinstance(item, dict)
        and _text(item.get("item_id"))
        and _text(item.get("state"))
        and _text(item.get("action", "batch"))
        and all(
            item.get(field) is None or _text(item[field])
            for field in ("job_id", "prompt_id")
        )
        and isinstance(expected, list)
        and all(_text(file_id) for file_id in expected)
    )


def _valid_deadline(value):
    return (type(value) is int and 0 <= value < 2**63) or (
        type(value) is float and math.isfinite(value) and value >= 0
    )


def _matches(source, other, fields):
    return all(
        source.get(k) not in (None, "") and source[k] == other.get(k) for k in fields
    )


def _authorized(snapshot, observed, item, now):
    action = item.get("action", "batch")
    if action not in {"batch", "preview"} or now >= snapshot["deadline"]:
        return False
    current = {
        grant["action"]
        for grant in observed.get("grants", [])
        if _matches(snapshot, grant, _IDENTITY)
        and grant.get("revoked") is False
        and grant.get("expires_at", 0) > now
        and item["item_id"] in grant.get("item_ids", [])
    }
    return {"launch", action} <= current


def _complete(snapshot, observed, item, receipt):
    expected = item.get("expected_file_ids", [])
    files = receipt.get("files", {})
    return (
        _matches(snapshot, receipt, _IDENTITY)
        and _matches(item, receipt, _JOB)
        and receipt.get("receipt_id")
        and files
        and set(files) == set(expected)
        and len(files) == len(expected)
        and all(
            re.fullmatch("[0-9a-f]{64}", digest)
            and observed.get("verified_files", {}).get(key) == digest
            for key, digest in files.items()
        )
    )


def reconcile(snapshot: dict, observations: dict, *, now=None) -> dict:
    """Classify work without allocating, submitting or treating a lost response as failure.

    Each inspection has a new ID, target endpoint and kernel ID. An unknown
    session blocks all dispatch. A changed kernel requires reconstruction and
    another inspection before work can start.
    """
    now = time.time() if now is None else now
    held = {}
    result = {
        "state": "hold",
        "held": held,
        "ready": [],
        "verified": [],
        "active": [],
        "rebuild": [],
    }
    if (
        not isinstance(snapshot, dict)
        or not isinstance(observations, dict)
        or not _valid_deadline(now)
        or not _text(snapshot.get("state", "running"))
        or not _matches(
            snapshot, observations, (*_IDENTITY, "inspection_id", "endpoint")
        )
        or observations.get("session_state") != "active"
        or observations.get("readiness") != "verified"
        or not observations.get("kernel_id")
        or not isinstance(observations.get("history"), list)
        or not isinstance(observations.get("receipts"), list)
        or not isinstance(observations.get("verified_files"), dict)
    ):
        held["run"] = "refresh_session_and_readiness"
        return result
    grants = observations.get("grants", [])
    if not isinstance(grants, list) or not all(_valid_grant(grant) for grant in grants):
        held["run"] = "malformed_grant"
        return result
    if snapshot.get("state") in {"cancelled", "hold", "finished"}:
        held["run"] = "review_run_state"
    if not _valid_deadline(snapshot.get("deadline")):
        held["run"] = "invalid_deadline"
        return result
    items = snapshot.get("items")
    if not isinstance(items, list) or not all(_valid_item(item) for item in items):
        held["run"] = "invalid_items"
        return result
    item_ids = [item["item_id"] for item in items]
    ids = set(item_ids)
    if not ids or len(ids) != len(items):
        held["run"] = "invalid_items"
        return result
    for key in ("job_id", "prompt_id"):
        values = [item[key] for item in items if item.get(key)]
        if not all(_text(value) for value in values):
            held["run"] = "invalid_items"
            return result
        if len(set(values)) != len(values):
            held["run"] = "duplicate_submission_identity"
            return result

    if snapshot.get("kernel_id") != observations["kernel_id"]:
        result["rebuild"] = [
            "environment",
            "storage",
            "dependencies",
            "models",
            "workflow",
        ]
    history = defaultdict(list)
    receipts = defaultdict(list)
    seen = {}
    for row in observations.get("history", []):
        if not _valid_history(row):
            held["run"] = "malformed_history"
            return result
        key = row["item_id"]
        if key not in ids or any(
            field in row and row[field] != snapshot[field] for field in _IDENTITY
        ):
            held["run"] = "unmatched_prompt"
            return result
        if row not in history[key]:
            history[key].append(row)
    for row in observations.get("receipts", []):
        if not _valid_receipt(row):
            held["run"] = "malformed_receipt"
            return result
        key = row["item_id"]
        rid = row.get("receipt_id")
        if key not in ids or not rid:
            held["run"] = "unmatched_receipt"
            return result
        if rid in seen and row != seen[rid]:
            held[seen[rid]["item_id"]] = held[key] = "conflicting_receipts"
        elif rid not in seen:
            seen[rid] = row
            receipts[key].append(row)

    for item in items:
        key = item["item_id"]
        if key in held:
            continue
        jobs, records = history[key], receipts[key]
        if item["state"] == "queued" and not (
            item.get("job_id") or item.get("prompt_id") or jobs or records
        ):
            if result["rebuild"]:
                held[key] = "rebuild_kernel"
            elif not _authorized(snapshot, observations, item, now):
                held[key] = "refresh_grants"
            else:
                result["ready"].append(key)
        elif item["state"] in {"held", "hold", "cancelled", "failed"}:
            held[key] = "review_required"
        elif len(jobs) != 1 or not _matches(item, jobs[0], _JOB):
            held[key] = "uncertain_submission"
        elif jobs[0]["state"] in {"queued", "running"} and not records:
            result["active"].append(key)
        elif (
            jobs[0]["state"] == "completed"
            and len(records) == 1
            and _complete(snapshot, observations, item, records[0])
        ):
            result["verified"].append(key)
        else:
            held[key] = "reconcile_outputs"

    if held:
        # A partial inspection must never provide a list usable for dispatch.
        result["ready"].clear()
    else:
        result["state"] = (
            "complete" if len(result["verified"]) == len(items) else "reconciled"
        )
    return result
