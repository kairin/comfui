"""Check transported conditioning against an independently produced reference."""

import hashlib
import json
import math
import re
import struct

from .profiles import digest

_POLICY = "float32-abs1e-3-rel1e-3-v1"
_DIGESTS = {
    "workflow_sha256",
    "caption_sha256",
    "tokenizer_sha256",
    "settings_sha256",
    "capability_sha256",
}


def _sha(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _review(review):
    if (
        not isinstance(review, dict)
        or set(review) != {"seed", "reviewer", "accepted", "image_sha256"}
        or review["accepted"] is not True
        or type(review["seed"]) is not int
        or review["seed"] < 0
        or not isinstance(review["reviewer"], str)
        or not review["reviewer"].strip()
        or not _sha(review["image_sha256"])
    ):
        raise ValueError("fixed-seed edit review missing or rejected")


def _provenance(data):
    if (
        not isinstance(data, dict)
        or set(data) != _DIGESTS | {"encoder_revision", "destination"}
        or not all(_sha(data[key]) for key in _DIGESTS)
        or not all(
            isinstance(data[key], str) and data[key].strip()
            for key in ("destination", "encoder_revision")
        )
    ):
        raise ValueError("incomplete conditioning provenance")
    return digest(data)


def _float32(value):
    if type(value) not in (int, float):
        raise ValueError("invalid conditioning value")
    try:
        number = struct.unpack("<f", struct.pack("<f", value))[0]
    except (OverflowError, struct.error) as exc:
        raise ValueError("conditioning value outside float32 range") from exc
    if not math.isfinite(number):
        raise ValueError("nonfinite conditioning value")
    return number


def tensor_bytes(tensors: dict) -> bytes:
    """Canonical, non-executable v1 transfer format for flattened tensor values."""
    if not isinstance(tensors, dict) or not tensors:
        raise ValueError("missing tensors")
    for name, tensor in tensors.items():
        if (
            not isinstance(name, str)
            or not name
            or not isinstance(tensor, dict)
            or set(tensor) != {"shape", "dtype", "metadata", "mask", "values"}
            or tensor["dtype"] not in ("float16", "float32", "bfloat16")
            or not isinstance(tensor["metadata"], dict)
            or not isinstance(tensor["mask"], list)
            or not all(type(bit) is int and bit in (0, 1) for bit in tensor["mask"])
            or not isinstance(tensor["shape"], list)
            or not tensor["shape"]
            or not all(type(n) is int and n > 0 for n in tensor["shape"])
            or not isinstance(tensor["values"], list)
            or math.prod(tensor["shape"]) != len(tensor["values"])
        ):
            raise ValueError("invalid tensor metadata or size")
        for value in tensor["values"]:
            _float32(value)
    return json.dumps(
        tensors,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def compare(
    reference: dict, candidate: dict, *, review: dict, provenance: dict
) -> dict:
    """Return evidence only after all elements and the fixed-seed review pass."""
    _review(review)
    source = _provenance(provenance)
    first, second = tensor_bytes(reference), tensor_bytes(candidate)
    if reference.keys() != candidate.keys():
        raise ValueError("tensor names differ")
    errors = {}
    for name, expected in reference.items():
        received = candidate[name]
        if any(
            digest({"value": expected[k]}) != digest({"value": received[k]})
            for k in expected
            if k != "values"
        ):
            raise ValueError("incompatible tensor metadata")
        worst = 0.0
        for a, b in zip(expected["values"], received["values"], strict=True):
            original = _float32(a)
            error = abs(original - _float32(b))
            if error > 0.001 + 0.001 * abs(original):
                raise ValueError(f"conditioning exceeds tolerance for {name}")
            worst = max(error, worst)
        errors[name] = worst
    return {
        "policy": _POLICY,
        "provenance_sha256": source,
        "reference_sha256": hashlib.sha256(first).hexdigest(),
        "conditioning_sha256": hashlib.sha256(second).hexdigest(),
        "review": dict(review),
        "max_error": errors,
    }


def check_evidence(evidence, provenance, data: bytes):
    """Validate a verdict already pinned by the trusted manager's manifest digest."""
    if (
        not isinstance(evidence, dict)
        or set(evidence)
        != {
            "policy",
            "provenance_sha256",
            "reference_sha256",
            "conditioning_sha256",
            "review",
            "max_error",
        }
        or evidence["policy"] != _POLICY
        or evidence["provenance_sha256"] != _provenance(provenance)
        or not _sha(evidence["reference_sha256"])
        or evidence["conditioning_sha256"] != hashlib.sha256(data).hexdigest()
    ):
        raise ValueError("conditioning evidence mismatch")
    _review(evidence["review"])
    candidate = json.loads(data)
    errors = evidence["max_error"]
    if (
        tensor_bytes(candidate) != data
        or not isinstance(errors, dict)
        or errors.keys() != candidate.keys()
        or any(
            type(n) not in (float, int) or not math.isfinite(n) or n < 0
            for n in errors.values()
        )
    ):
        raise ValueError("invalid numerical evidence")
