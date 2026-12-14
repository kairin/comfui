"""Prepare one verified copy and execute a reviewed notebook locally exactly once."""

import ast
import hashlib
import json
import os
import re
from copy import deepcopy
from pathlib import Path
from time import monotonic

import nbformat
from nbclient import NotebookClient
from nbclient.exceptions import CellTimeoutError
from papermill.parameterize import parameterize_notebook

from .profiles import digest
from .storage import atomic_write, opaque_id, private_root, safe_child

ALLOWED = {
    "local_proof": bool,
    "run_id": str,
    "phase": str,
    "workflow": str,
    "drive_root": str,
    "input_set": str,
    "variation_mode": str,
    "seed": int,
    "generate": bool,
    "move_originals": bool,
    "approved_plan_hash": str,
}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_HASH = re.compile(r"^[0-9a-f]{64}$")
_ENUM = {
    "phase": {"prepare", "execute"},
    "workflow": {"ideogram-person-transfer"},
    "variation_mode": {"comparison"},
}


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise TypeError("profile must be an object")
    unknown = set(profile) - set(ALLOWED)
    if unknown:
        raise ValueError(f"unknown keys: {sorted(unknown)}")
    for k, v in profile.items():
        t = ALLOWED[k]
        if type(v) is not t:
            raise ValueError(f"{k} must be {t.__name__}")
        if k in _ENUM and v not in _ENUM[k]:
            raise ValueError(f"{k} is not on the allowlist")
        if k in ("run_id", "drive_root", "input_set") and not _ID.fullmatch(v):
            raise ValueError(
                f"{k} has a disallowed form (paths, URLs and shell text are refused)"
            )
        if k == "seed" and v < 0:
            raise ValueError("seed must be non-negative")
        if k == "approved_plan_hash" and v and not _HASH.fullmatch(v):
            raise ValueError("approved_plan_hash must be 64 hex characters")
    if profile.get("phase", "prepare") == "prepare" and (
        profile.get("generate") or profile.get("move_originals")
    ):
        raise ValueError("prepare phase cannot generate or move originals")
    if profile.get("phase") == "execute" and profile.get("local_proof"):
        raise ValueError("local proof requires prepare phase")
    return profile


def _load(path: Path):
    raw = path.read_bytes()
    doc = nbformat.from_dict(json.loads(raw))
    ids = [cell.get("id") for cell in doc.cells]
    if not all(ids) or len(ids) != len(set(ids)):
        raise ValueError("missing or duplicate notebook cell IDs")
    nbformat.validate(doc)
    doc = nbformat.reads(raw.decode(), as_version=4)
    code = [cell for cell in doc.cells if cell.cell_type == "code"]
    tagged = [
        cell for cell in doc.cells if "parameters" in cell.metadata.get("tags", [])
    ]
    if not code or tagged != [code[0]] or code[0].id != "parameters":
        raise ValueError("expected one initial parameters cell")
    if any(
        "injected-parameters" in cell.metadata.get("tags", []) for cell in doc.cells
    ):
        raise ValueError("already parameterized")
    if any(cell.outputs or cell.execution_count is not None for cell in code):
        raise ValueError("notebook source must be clean")
    if doc.metadata.get("kernelspec", {}).get("name") != "python3":
        raise ValueError("unsupported notebook kernel")
    return doc, {"source_sha256": hashlib.sha256(raw).hexdigest(), "cells": len(ids)}


def validate_notebook(path: Path) -> dict:
    return _load(path)[1]


def _prepare(path, profile, out, suffix):
    validate_profile(profile)
    source, record = _load(path)
    copy = deepcopy(source)
    copy.metadata["papermill"] = {}
    untagged = {c.id for c in copy.cells if "tags" not in c.metadata}
    for cell in copy.cells:
        cell.metadata.setdefault("tags", [])
    prepared = parameterize_notebook(copy, profile)
    prepared.metadata = deepcopy(source.metadata)
    index = next(i for i, c in enumerate(source.cells) if c.id == "parameters") + 1
    cells = prepared.cells
    for cell in cells:
        if cell.id in untagged and cell.metadata.get("tags") == []:
            del cell.metadata["tags"]
    if (
        len(cells) != len(source.cells) + 1
        or cells[index].metadata.get("tags") != ["injected-parameters"]
        or cells[:index] + cells[index + 1 :] != source.cells
    ):
        raise ValueError("unexpected notebook injection changes")
    assignments = {}
    for node in ast.parse(cells[index].source).body:
        if (
            not isinstance(node, ast.Assign)
            or len(node.targets) != 1
            or not isinstance(node.targets[0], ast.Name)
        ):
            raise ValueError("unexpected injection code")
        key = node.targets[0].id
        if key in assignments:
            raise ValueError("duplicate injection")
        assignments[key] = ast.literal_eval(node.value)
    if digest(assignments) != digest(profile):
        raise ValueError("injection values differ from approved profile")
    cells[index].id = "injected-parameters"
    nbformat.validate(prepared)
    encoded = nbformat.writes(prepared).encode()
    name = f"{path.stem}.{suffix}.ipynb"
    record.update(
        profile_sha256=digest(profile),
        prepared_sha256=hashlib.sha256(encoded).hexdigest(),
        output=name,
    )
    atomic_write(out / name, encoded)
    atomic_write(
        out / "prepare-record.json", json.dumps(record, sort_keys=True).encode()
    )
    return prepared, record


def prepare_copy(path: Path, profile: dict, out: Path) -> dict:
    return _prepare(path, profile, private_root(out), "remote")[1]


def _identifier(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid receipt identifier")
    return value


def _write_receipt(out, record):
    payload = {k: v for k, v in record.items() if k != "digest"}
    payload["digest"] = digest(payload)
    atomic_write(out / "receipt.json", json.dumps(payload, sort_keys=True).encode())
    return payload


def bind_selection(
    out: Path, *, job_id: str, attempt_id: str, plan_digest: str, bindings: list
) -> None:
    """Attach the verified selection to this attempt, including measured deferrals."""
    receipt = json.loads(safe_child(private_root(out), "receipt.json").read_bytes())
    checksum = receipt.pop("digest")
    if (
        digest(receipt) != checksum
        or receipt["job_id"] != job_id
        or receipt["attempt_id"] != attempt_id
        or not receipt["local_proof"]
        or not bindings
        or "selection_digest" in receipt
        or not _HASH.fullmatch(plan_digest)
    ):
        raise ValueError("Selection receipt mismatch")
    receipt.update(selection_digest=digest(bindings), plan_digest=plan_digest)
    _write_receipt(out, receipt)


def bind_prompt(out: Path, *, job_id: str, prompt_id: str) -> dict:
    """Bind an observed local proof prompt before importing the receipt into the journal."""
    receipt = json.loads(safe_child(private_root(out), "receipt.json").read_bytes())
    checksum = receipt.pop("digest")
    if digest(receipt) != checksum or receipt["job_id"] != _identifier(job_id):
        raise ValueError("receipt mismatch")
    if not receipt["local_proof"] or receipt.get("prompt_id", prompt_id) != prompt_id:
        raise ValueError("unexpected prompt binding")
    receipt["prompt_id"] = _identifier(prompt_id)
    return _write_receipt(out, receipt)


def execute_local(
    path: Path,
    profile: dict,
    out: Path,
    *,
    emit,
    proof=False,
    timeout=120,
    job_id=None,
    attempt_id=None,
) -> dict:
    if profile.get("phase", "prepare") != "prepare":
        raise ValueError("local execution requires prepare phase")
    if type(timeout) is not int or timeout < 1:
        raise ValueError("invalid timeout")
    out = private_root(out)
    profile = {**profile, "local_proof": proof}
    run_id = profile.get("run_id", "local-001")
    job_id = _identifier(run_id if job_id is None else job_id)
    attempt_id = _identifier(opaque_id() if attempt_id is None else attempt_id)
    doc, record = _prepare(path, profile, out, "prepared")
    work = private_root(out / "scratch")
    target = out / f"{path.stem}.out.ipynb"
    current = None
    started = monotonic()
    events = []

    def report(state):
        ident = current.id if current is not None else "kernel"
        chapter = (
            ident.split("-")[0].removeprefix("ch")
            if ident.startswith("ch")
            else "parameters"
        )
        event = {
            "host": "local",
            "chapter": chapter,
            "cell": ident,
            "state": state,
            "elapsed": round(monotonic() - started, 6),
        }
        events.append(event)
        atomic_write(out / "progress.json", json.dumps(events).encode())
        emit(event)

    def start(cell, **kwargs):
        nonlocal current, started
        current, started = cell, monotonic()
        report("started")

    def finish(cell, execute_reply, **kwargs):
        if execute_reply["content"]["status"] != "ok":
            return
        save()
        pending = re.fullmatch(r"ch[1-7]-ver", cell.id)
        report("pending" if pending else "completed")

    def save():
        # Persist a diagnostic copy without raw streams, tracebacks or attachments.
        clean = deepcopy(doc)
        for cell in clean.cells:
            if cell.cell_type == "code":
                cell.outputs = []
        atomic_write(target, nbformat.writes(clean).encode())

    client = NotebookClient(
        doc,
        timeout=timeout,
        force_raise_errors=True,
        on_cell_execute=start,
        on_cell_executed=finish,
    )
    try:
        client.execute(cwd=str(work), env={**os.environ, "IDEOGRAM_SCRATCH": str(work)})
        for name in ("events.jsonl", "report.json"):
            atomic_write(out / name, safe_child(work, name).read_bytes())
        summary = json.loads((out / "report.json").read_bytes())
        receipt = json.loads(safe_child(work, "receipt.json").read_bytes())
        if (
            receipt["run_id"] != run_id
            or summary["run_id"] != run_id
            or receipt["plan_hash"] != summary["plan_hash"]
        ):
            raise ValueError("inconsistent run evidence")
        receipt.update(
            schema_version=1,
            job_id=job_id,
            attempt_id=attempt_id,
            local_proof=proof,
            receipt_id=opaque_id(),
            chapter="local",
            expected_file_ids=[],
            prepared_sha256=record["prepared_sha256"],
        )
        _write_receipt(out, receipt)
    except Exception as exc:  # noqa: BLE001 - save partial progress for every kernel failure
        state = "timeout" if isinstance(exc, CellTimeoutError) else "failed"
        save()
        report(state)
        raise RuntimeError(f"notebook {state} at {events[-1]['cell']}") from None
    save()
    return {
        **record,
        "output": target.name,
        "job_id": job_id,
        "attempt_id": attempt_id,
        "phase": "prepare",
        "local_proof": proof,
        "pending_checks": summary["pending_checks"],
        "verified_stages": summary["verified_stages"],
    }
