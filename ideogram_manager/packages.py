"""Offline, immutable conditioning packages. The expected digest comes from the manager."""

import hashlib
import json
import re
from pathlib import Path

from .compatibility import check_evidence
from .profiles import digest
from .storage import atomic_write, private_root, safe_child

_MANIFEST = "manifest.json"
_RECEIPT = "receipt.json"
_CONDITIONING = "conditioning.json"


def _binding(run_id, attempt_id, plan_digest):
    if (
        not all(
            isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", value)
            for value in (run_id, attempt_id)
        )
        or not isinstance(plan_digest, str)
        or not re.fullmatch("[a-f0-9]{64}", plan_digest)
    ):
        raise ValueError("invalid package identity")
    return {
        "schema_version": 1,
        "run_id": run_id,
        "attempt_id": attempt_id,
        "plan_digest": plan_digest,
    }


def _encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _describe(artifacts):
    if not isinstance(artifacts, dict) or _CONDITIONING not in artifacts:
        raise ValueError("conditioning is missing")
    files = {}
    for name, data in artifacts.items():
        if (
            not isinstance(name, str)
            or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name)
            or name in (_MANIFEST, _RECEIPT)
            or not isinstance(data, bytes)
            or not data
        ):
            raise ValueError("invalid package file")
        files[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    return files


def _check_provenance(evidence, provenance, artifacts):
    check_evidence(evidence, provenance, artifacts[_CONDITIONING])
    if (
        "caption.txt" in artifacts
        and hashlib.sha256(artifacts["caption.txt"]).hexdigest()
        != provenance["caption_sha256"]
    ):
        raise ValueError("caption mismatch")


def export_package(
    root: Path, *, run_id, attempt_id, plan_digest, provenance, artifacts, evidence
) -> str:
    binding = _binding(run_id, attempt_id, plan_digest)
    files = _describe(artifacts)
    _check_provenance(evidence, provenance, artifacts)
    manifest = {
        **binding,
        "provenance": provenance,
        "evidence": evidence,
        "files": files,
    }
    expected = digest(manifest)
    private_root(root.parent)
    root.mkdir(mode=0o700)
    for name, data in artifacts.items():
        atomic_write(root / name, data)
    atomic_write(root / _MANIFEST, _encode(manifest))
    atomic_write(root / _RECEIPT, _encode({**binding, "manifest_sha256": expected}))
    return expected


def _read(root, name):
    file = safe_child(root, name)
    if not file.is_file():
        raise ValueError("missing package file")
    return file.read_bytes()


def verify_package(
    root: Path, *, run_id, attempt_id, plan_digest, provenance, manifest_digest
) -> dict[str, bytes]:
    """Return the exact verified bytes, avoiding a second read from mutable storage."""
    binding = _binding(run_id, attempt_id, plan_digest)
    if root.is_symlink() or not root.is_dir():
        raise ValueError("missing package directory")
    if _read(root, _RECEIPT) != _encode(
        {**binding, "manifest_sha256": manifest_digest}
    ):
        raise ValueError("package receipt mismatch")
    raw = _read(root, _MANIFEST)
    if hashlib.sha256(raw).hexdigest() != manifest_digest:
        raise ValueError("untrusted package manifest")
    manifest = json.loads(raw)
    if (
        not isinstance(manifest, dict)
        or manifest.get("provenance") != provenance
        or not isinstance(manifest.get("files"), dict)
        or any(manifest.get(k) != v for k, v in binding.items())
    ):
        raise ValueError("incompatible package identity or destination")
    names = manifest["files"].keys()
    if {p.name for p in root.iterdir()} != set(names) | {_MANIFEST, _RECEIPT}:
        raise ValueError("unexpected or missing package entries")
    artifacts = {name: _read(root, name) for name in names}
    if _describe(artifacts) != manifest["files"]:
        raise ValueError("corrupt package file")
    _check_provenance(manifest.get("evidence"), provenance, artifacts)
    return artifacts
