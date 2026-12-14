import json
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient

from ideogram_manager.api import create_app
from ideogram_manager.local import local_handlers
from ideogram_manager.worker import Worker

pytestmark = pytest.mark.offline


def test_worker_round_trip(private_root):
    app = create_app(private_root, "k" * 48)
    url = "http://127.0.0.1:8765"
    with TestClient(
        app, base_url=url, headers={"Authorization": "Bearer " + "k" * 48}
    ) as c:
        c.headers.update(
            {"Origin": url, "X-CSRF-Token": c.get("/v1/session").json()["csrf"]}
        )
        payload = {
            "profile": "local",
            "workflow": "ideogram-person-transfer",
            "input_set": "fixture-a",
            "devices": ["local"],
            "variants": 1,
            "seed": 42,
        }
        run = c.post(
            "/v1/runs", headers={"Idempotency-Key": "new"}, json=payload
        ).json()["run_id"]
        worker = Worker(app.state.journal, local_handlers(private_root, {}))
        for revision, mode in enumerate(("validate", "dry_run"), 1):
            path = "/v1/runs/" + run
            action = c.post(
                path + "/actions",
                headers={"Idempotency-Key": mode},
                json={"mode": mode, "expected_revision": revision},
            )
            assert action.status_code == 202
            assert worker.run_once()
            data = c.get(path).json()
            assert data["state"] == ("validated" if revision == 1 else "rehearsed"), (
                data
            )
            assert not data["paid_launch_enabled"]
        assert any(
            e.get("cell") == "ch9-ver" for e in c.get(path + "/events").json()["events"]
        )
        assert list(private_root.glob("runs/*/*/ideogram.out.ipynb"))


@pytest.mark.parametrize("proof_state", ["deferred", "verified"])
def test_real_prepare_boundary(private_root, proof_state, monkeypatch):
    from types import SimpleNamespace

    from ideogram_manager import staging
    from ideogram_manager.adapters import comfyui
    from ideogram_manager.journal import Journal
    from ideogram_manager.profiles import digest

    graph = {
        "0": {"class_type": "LoadImage", "inputs": {"image": "selected.png"}},
        "1": {"class_type": "Sample", "inputs": {"seed": 42}},
    }
    selected = b"selected source"
    config = {
        "proof": {
            "graph": graph,
            "required_vram_bytes": 100,
            "input_bindings": [
                {
                    "node_id": "0",
                    "input_name": "image",
                    "role": "input",
                    "asset_name": "selected.png",
                    "filename": "selected.png",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                }
            ],
        },
        "manifest": {
            "assets": [
                {"role": "model", "name": "model"},
                {
                    "role": "input",
                    "name": "selected.png",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                },
            ],
            "drive_root": "ideogram:Ideogram",
        },
    }
    events = []
    ctx = SimpleNamespace(
        journal=Journal(private_root / "journal.sqlite"),
        claim=SimpleNamespace(mode="prepare"),
        run_id="run1",
        operation_id="op1",
        emit=events.append,
        check_cancelled=lambda: None,
    )
    payload = {
        "profile": {
            "seed": 42,
            "workflow": "ideogram-person-transfer",
            "input_set": "photos",
        },
        "mode": "prepare",
        "config_digest": digest(config),
    }
    monkeypatch.setattr(
        comfyui,
        "prove",
        lambda cfg, out: {
            "state": proof_state,
            "prompt_id": "prompt-001",
            "pending": ["generation"] if proof_state == "deferred" else [],
            "input_bindings_verified": [
                {"asset_name": "selected.png", "node_id": "0", "input_name": "image"}
            ],
        },
    )

    def verify(root, manifest):
        assert manifest["run_id"] == "run1"
        sources = [root / a["source"] for a in manifest["assets"] if "source" in a]
        assert any(p.suffix == ".ipynb" and p.exists() for p in sources)
        assert any(
            p.suffix == ".json" and json.loads(p.read_text()) == graph for p in sources
        )
        return {
            "transfers": 2,
            "planned_downloads": [],
            "assets": [
                {
                    "role": "input",
                    "name": "selected.png",
                    "disposition": "reused",
                    "persistence": "drive",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                }
            ],
        }

    monkeypatch.setattr(staging, "stage", verify)
    handler = local_handlers(private_root, {"photos": config})["prepare"]
    result = handler(payload, ctx)
    receipt = ctx.journal.receipts("run1")[0]
    assert receipt["selection_digest"] == digest(config["proof"]["input_bindings"])
    assert receipt["plan_digest"] == result["plan_digest"]
    assert receipt["attempt_id"] == "op1" and receipt["job_id"] == "run1"
    assert receipt.get("prompt_id") == (
        "prompt-001" if proof_state == "verified" else None
    )
    assert result["state"] == "ready"
    assert ("generation" in result["pending_checks"]) == (proof_state == "deferred")
    assert "hosted_runtime" in result["pending_checks"]
    assert not {"drive", "inventory", "selection"}.intersection(
        result["pending_checks"]
    )
    config["proof"]["required_vram_bytes"] = 200
    with pytest.raises(ValueError):
        handler(payload, ctx)


def test_prepare_requires_complete_registration_and_binds_seed():
    from ideogram_manager.local import proof_config

    selected = b"selected"
    config = {
        "proof": {
            "graph": {
                "0": {"class_type": "LoadImage", "inputs": {"image": "selected.png"}},
                "1": {"inputs": {"noise_seed": 1}},
            },
            "input_bindings": [
                {
                    "node_id": "0",
                    "input_name": "image",
                    "role": "input",
                    "asset_name": "selected.png",
                    "filename": "selected.png",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                }
            ],
        },
        "manifest": {
            "assets": [
                {
                    "role": "input",
                    "name": "selected.png",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                },
                {"role": "model"},
            ]
        },
    }
    proof = proof_config(config, 42)
    assert proof["graph"]["1"]["inputs"]["noise_seed"] == 42
    assert config["proof"]["graph"]["1"]["inputs"]["noise_seed"] == 1
    config["manifest"]["assets"].append({"role": "reference", "name": "missing.png"})
    with pytest.raises(ValueError, match="binding"):
        proof_config(config, 42)
    config["manifest"]["assets"].pop()
    config["manifest"]["assets"].pop()
    with pytest.raises(ValueError):
        proof_config(config, 42)


def test_prepare_rejects_selected_manifest_when_graph_loads_other_file():
    from ideogram_manager.local import proof_config

    selected = b"selected"
    config = {
        "proof": {
            "graph": {
                "0": {"inputs": {"image": "other.png"}},
                "1": {"inputs": {"seed": 1}},
            },
            "input_bindings": [
                {
                    "node_id": "0",
                    "input_name": "image",
                    "role": "input",
                    "asset_name": "selected.png",
                    "filename": "selected.png",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                }
            ],
        },
        "manifest": {
            "assets": [
                {
                    "role": "input",
                    "name": "selected.png",
                    "size": len(selected),
                    "sha256": sha256(selected).hexdigest(),
                },
                {"role": "model"},
            ]
        },
    }
    with pytest.raises(ValueError, match="binding"):
        proof_config(config, 1)


def test_hold_unbound_photo_before_notebook(private_root, monkeypatch):
    from ideogram_manager import notebook
    from ideogram_manager.journal import Journal
    from ideogram_manager.profiles import digest

    config = {
        "proof": {"graph": {"1": {"inputs": {"seed": 42}}}},
        "manifest": {
            "assets": [{"role": "model"}, {"role": "input", "name": "private_photo"}]
        },
    }
    payload = {
        "mode": "prepare",
        "profile": {
            "seed": 42,
            "workflow": "ideogram-person-transfer",
            "input_set": "photos",
        },
        "config_digest": digest(config),
    }
    journal = Journal(private_root / "journal.sqlite")
    with journal.transaction() as db:
        journal.enqueue(db, "run1", "prepare", payload)
    monkeypatch.setattr(
        notebook,
        "execute_local",
        lambda *a, **kw: pytest.fail("unbound photo reached kernel"),
    )
    assert Worker(journal, local_handlers(private_root, {"photos": config})).run_once()
    result = journal.operations("run1")[0]["result"]
    assert result["state"] == "hold" and "selection" in result["pending_checks"]
    assert "private_photo" not in str(result)
    assert journal.receipts("run1") == []


def test_staged_photos_must_be_verified_even_when_relocated():
    from ideogram_manager.local import _verify_staged_bindings

    entry = {
        "role": "input",
        "name": "photo",
        "size": 4,
        "sha256": "a" * 64,
        "path": "Shared/x.png",
        "disposition": "reused",
        "persistence": "drive",
    }
    binding = {"role": "input", "asset_name": "photo", "size": 4, "sha256": "a" * 64}
    _verify_staged_bindings({"assets": [entry]}, [binding])
    for change in (
        {"size": 5},
        {"sha256": "b" * 64},
        {"disposition": "planned_download"},
    ):
        with pytest.raises(ValueError):
            _verify_staged_bindings({"assets": [entry | change]}, [binding])
