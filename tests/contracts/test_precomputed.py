"""Synthetic tensors exercise transport decisions without any live encoder or GPU."""

import hashlib
import json
from copy import deepcopy

import pytest

from ideogram_manager.compatibility import compare, tensor_bytes
from ideogram_manager.packages import export_package, verify_package

pytestmark = pytest.mark.offline

PROVENANCE = {
    "workflow_sha256": "1" * 64,
    "encoder_revision": "abc123",
    "tokenizer_sha256": "2" * 64,
    "settings_sha256": "3" * 64,
    "caption_sha256": hashlib.sha256(b"example").hexdigest(),
    "destination": "colab-l4",
    "capability_sha256": "5" * 64,
}
BINDING = {
    "run_id": "r1",
    "attempt_id": "a1",
    "plan_digest": "f" * 64,
    "provenance": PROVENANCE,
}
REFERENCE = {
    "positive": {
        "shape": [1, 2],
        "dtype": "float32",
        "mask": [1, 1],
        "metadata": {"layout": "test"},
        "values": [0, 10],
    }
}
CANDIDATE = deepcopy(REFERENCE)
CANDIDATE["positive"]["values"] = [0.0009, 10.01]
REVIEW = {
    "seed": 42,
    "reviewer": "operator",
    "accepted": True,
    "image_sha256": "e" * 64,
}


def evidence():
    return compare(REFERENCE, CANDIDATE, review=REVIEW, provenance=PROVENANCE)


@pytest.fixture
def package(private_root):
    root = private_root / "prepared"
    key = export_package(
        root,
        **BINDING,
        artifacts={
            "conditioning.json": tensor_bytes(CANDIDATE),
            "caption.txt": b"example",
        },
        evidence=evidence(),
    )
    return root, key


def test_sealed_round_trip(package):
    root, key = package
    assert evidence()["max_error"]["positive"] == pytest.approx(0.01, abs=0.00001)
    assert verify_package(root, **BINDING, manifest_digest=key)[
        "conditioning.json"
    ] == tensor_bytes(CANDIDATE)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("shape", [2]),
        ("metadata", {}),
        ("dtype", "float16"),
        ("mask", [0, 1]),
        ("values", [0.0011, 10]),
        ("values", [0, 10.012]),
        ("values", [0, float("nan")]),
        ("values", [float("inf"), 10]),
        ("values", [1e40, 10]),
        ("values", [0]),
    ],
)
def test_reject_incompatible_tensor(field, value):
    bad = deepcopy(CANDIDATE)
    bad["positive"][field] = value
    with pytest.raises(ValueError):
        compare(REFERENCE, bad, review=REVIEW, provenance=PROVENANCE)


@pytest.mark.parametrize(
    "review", [{}, REVIEW | {"accepted": False}, REVIEW | {"seed": None}]
)
def test_fixed_seed_review_required(review):
    with pytest.raises(ValueError):
        compare(REFERENCE, CANDIDATE, review=review, provenance=PROVENANCE)


@pytest.mark.parametrize(
    "name", ["manifest.json", "receipt.json", "conditioning.json", "caption.txt"]
)
@pytest.mark.parametrize("damage", ["missing", "corrupt", "symlink"])
def test_reject_damaged_package(package, name, damage):
    root, key = package
    target = root / name
    if damage == "missing":
        target.unlink()
    elif damage == "symlink":
        outside = root.parent / "outside"
        target.rename(outside)
        target.symlink_to(outside)
    else:
        target.write_bytes(b"bad")
    with pytest.raises(ValueError):
        verify_package(root, **BINDING, manifest_digest=key)


@pytest.mark.parametrize("field", list(PROVENANCE))
def test_require_exact_provenance(package, field):
    root, key = package
    wrong = PROVENANCE | {field: "b" * 64}
    with pytest.raises(ValueError):
        verify_package(root, **(BINDING | {"provenance": wrong}), manifest_digest=key)


def test_receipt_bound_to_attempt(package):
    root, key = package
    receipt = root / "receipt.json"
    receipt.write_text(
        json.dumps(json.loads(receipt.read_text()) | {"attempt_id": "a2"})
    )
    with pytest.raises(ValueError):
        verify_package(root, **BINDING, manifest_digest=key)


@pytest.mark.parametrize(
    "bad",
    [
        {"name": "../escape"},
        {"name": "receipt.json"},
        {"data": b"unreviewed"},
        {"evidence": {}},
        {"provenance": PROVENANCE | {"encoder_revision": "different"}},
    ],
)
def test_refuse_unreviewed_or_unsafe_export(private_root, bad):
    root = private_root / "new"
    assets = {
        "conditioning.json": bad.get("data", tensor_bytes(CANDIDATE)),
        bad.get("name", "caption.txt"): b"example",
    }
    with pytest.raises(ValueError):
        export_package(
            root,
            **(BINDING | {"provenance": bad.get("provenance", PROVENANCE)}),
            artifacts=assets,
            evidence=bad.get("evidence", evidence()),
        )
    assert not (root / "receipt.json").exists()


def test_embedded_caption_must_match_encoding(private_root):
    with pytest.raises(ValueError, match="caption"):
        export_package(
            private_root / "new",
            **BINDING,
            artifacts={
                "conditioning.json": tensor_bytes(CANDIDATE),
                "caption.txt": b"edited",
            },
            evidence=evidence(),
        )


def test_rewritten_manifest_and_receipt_cannot_replace_manager_pin(package):
    root, key = package
    manifest = json.loads((root / "manifest.json").read_bytes())
    manifest["evidence"]["review"]["accepted"] = False
    rewritten = json.dumps(manifest).encode()
    receipt = json.loads((root / "receipt.json").read_bytes())
    receipt["manifest_sha256"] = hashlib.sha256(rewritten).hexdigest()
    (root / "manifest.json").write_bytes(rewritten)
    (root / "receipt.json").write_text(
        json.dumps(receipt, sort_keys=True, separators=(",", ":"))
    )
    with pytest.raises(ValueError):
        verify_package(root, **BINDING, manifest_digest=key)
