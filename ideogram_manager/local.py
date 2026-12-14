"""Local worker handlers. No Colab adapter is reachable from these modes."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

from . import notebook
from .adapters.comfyui import SelectionHold
from .profiles import digest
from .storage import atomic_write, private_root, safe_child

NOTEBOOK = Path(__file__).resolve().parents[1] / "notebooks/ideogram.ipynb"


def _generated(root, path, run_id, attempt_id, role):
    data = path.read_bytes()
    fingerprint = hashlib.sha256(data).hexdigest()
    return {
        "role": role,
        "name": f"{attempt_id}-{role}",
        "revision": fingerprint,
        "source": path.relative_to(root).as_posix(),
        "size": len(data),
        "sha256": fingerprint,
        "path": f"Runs/{run_id}/{attempt_id}/{path.name}",
    }


def proof_config(config, seed):
    """Only registered graphs are executable. Never mutate the original."""
    proof = deepcopy(config["proof"])
    assets = config["manifest"]["assets"]
    roles = {item["role"] for item in assets}
    if not {"model", "input"} <= roles:
        raise ValueError("Register a model and a selected source photo")
    graph = proof["graph"]
    target = proof.pop("seed_node", None)
    choices = [
        (node["inputs"], field)
        for key, node in graph.items()
        if target is None or key == target
        for field in ("seed", "noise_seed")
        if type(node["inputs"].get(field)) is int
    ]
    if len(choices) != 1:
        raise ValueError("Register one unambiguous sampler seed node")
    inputs, field = choices[0]
    inputs[field] = seed
    bindings = proof.get("input_bindings")
    if not isinstance(bindings, list) or not bindings:
        raise SelectionHold("Register every graph input binding")
    selected = {
        (item["role"], item.get("name")): item
        for item in assets
        if item.get("role") in ("input", "reference")
    }
    if len(selected) != sum(a["role"] in ("input", "reference") for a in assets):
        raise SelectionHold("Duplicate selection identity")
    covered = set()
    bound = set()
    for binding in bindings:
        if not isinstance(binding, dict):
            raise SelectionHold("Invalid graph input binding")
        node_id, input_name = binding.get("node_id"), binding.get("input_name")
        filename, name = binding.get("filename"), binding.get("asset_name")
        identity = (binding.get("role"), name)
        asset = selected.get(identity)
        covered.add(identity)
        if (
            not all(
                isinstance(value, str) and value
                for value in (node_id, input_name, filename, name)
            )
            or (node_id, input_name) in bound
            or node_id not in graph
            or graph[node_id].get("inputs", {}).get(input_name) != filename
            or not asset
            or binding.get("role") != asset.get("role")
            or binding.get("size") != asset.get("size")
            or binding.get("sha256") != asset.get("sha256")
        ):
            raise SelectionHold("Invalid graph input binding")
        bound.add((node_id, input_name))
    load_nodes = {
        (node_id, "image")
        for node_id, node in graph.items()
        if node.get("class_type") == "LoadImage" and "image" in node.get("inputs", {})
    }
    if load_nodes != bound or covered != set(selected):
        raise SelectionHold("Unbound graph input binding")
    return proof


def _verify_staged_bindings(staged, bindings):
    """A readiness result needs the exact selected identities in the staged manifest."""
    staged_assets = {
        (asset.get("role"), asset.get("name")): asset
        for asset in staged.get("assets", [])
    }
    for binding in bindings:
        staged_asset = staged_assets.get((binding["role"], binding["asset_name"]))
        if (
            not staged_asset
            or staged_asset.get("persistence") != "drive"
            or staged_asset.get("disposition") not in ("reused", "transferred")
            or (staged_asset.get("size"), staged_asset.get("sha256"))
            != (binding["size"], binding["sha256"])
        ):
            raise SelectionHold("Staged graph input identity mismatch")


def _prepare(root, out, config, params, result, payload, ctx, proof_settings):
    from .adapters.comfyui import prove
    from .staging import stage

    graph = proof_settings["graph"]
    manifest = config["manifest"]
    if manifest.get("workflow", params["workflow"]) != params["workflow"]:
        raise ValueError("Workflow registration mismatch")
    if not graph or not manifest["assets"]:
        raise ValueError("Incomplete registration")
    ctx.check_cancelled()
    ctx.emit({"chapter": "local_image", "state": "started"})
    proof = prove(proof_settings, out)
    if proof["state"] not in ("verified", "deferred"):
        raise ValueError("Unverified local image")
    if proof.get("input_bindings_verified") != [
        {
            "asset_name": binding["asset_name"],
            "node_id": binding["node_id"],
            "input_name": binding["input_name"],
        }
        for binding in proof_settings["input_bindings"]
    ]:
        raise SelectionHold("Graph input binding evidence mismatch")
    if proof["state"] == "verified":
        notebook.bind_prompt(out, job_id=ctx.run_id, prompt_id=proof["prompt_id"])
    ctx.emit({"chapter": "local_image", "state": proof["state"]})
    plan = digest(
        {
            "profile": payload["profile"],
            "config": payload["config_digest"],
            "notebook": hashlib.sha256(NOTEBOOK.read_bytes()).hexdigest(),
        }
    )
    graph_file = out / "workflow.json"
    atomic_write(
        graph_file, json.dumps(graph, sort_keys=True, allow_nan=False).encode()
    )
    copy = notebook.prepare_copy(NOTEBOOK, params | {"phase": "execute"}, out)
    files = [
        _generated(root, path, ctx.run_id, ctx.operation_id, role)
        for path, role in [(graph_file, "workflow"), (out / copy["output"], "notebook")]
    ]
    ctx.check_cancelled()
    ctx.emit({"chapter": "staging", "state": "started"})
    staged = stage(
        root,
        manifest
        | {
            "assets": [*manifest["assets"], *files],
            "plan_digest": plan,
            "run_id": ctx.run_id,
            "attempt_id": ctx.operation_id,
        },
    )
    _verify_staged_bindings(staged, proof_settings["input_bindings"])
    pending = set(result["pending_checks"]) - {
        "drive",
        "inventory",
        "workflow",
    }
    notebook.bind_selection(
        out,
        job_id=ctx.run_id,
        attempt_id=ctx.operation_id,
        plan_digest=plan,
        bindings=proof_settings["input_bindings"],
    )
    _record(out, ctx)
    pending.discard("selection")
    if proof["state"] == "verified":
        pending.difference_update(
            {"generation", "outputs", "model_loading", "workflow"}
        )
    pending.update(proof.get("pending", []))
    ctx.emit({"chapter": "staging", "state": "verified"})
    return {
        "state": "ready",
        "plan_digest": plan,
        "proof": proof,
        "transfers": staged["transfers"],
        "planned_downloads": staged["planned_downloads"],
        "pending_checks": sorted(pending),
    }


def _record(out, ctx):
    receipt = json.loads((out / "receipt.json").read_bytes())
    checksum = receipt.pop("digest")
    if (
        receipt["job_id"] != ctx.run_id
        or receipt["run_id"] != ctx.run_id
        or receipt["attempt_id"] != ctx.operation_id
        or digest(receipt) != checksum
    ):
        raise ValueError("Local evidence does not match this job")
    ctx.journal.import_receipt(receipt | {"digest": checksum})


def local_handlers(root: Path, registrations: dict):
    root = private_root(root)

    def handle(payload, ctx):
        mode = payload["mode"]
        if mode != ctx.claim.mode or mode not in ("validate", "dry_run", "prepare"):
            raise ValueError("Unregistered action")
        profile = payload["profile"]
        params = {key: profile[key] for key in ("workflow", "seed", "input_set")}
        params["run_id"] = ctx.run_id
        ctx.emit({"chapter": "structure", "state": "started"})
        notebook.validate_profile(params)
        report = notebook.validate_notebook(NOTEBOOK)
        ctx.emit({"chapter": "structure", "state": "verified"})
        if mode == "validate":
            return {"state": "validated", "notebook": report}
        proof = mode == "prepare"
        config = registrations.get(profile["input_set"])
        if proof and (not config or digest(config) != payload["config_digest"]):
            raise ValueError("Registration changed")
        out = private_root(safe_child(root, f"runs/{ctx.run_id}/{ctx.operation_id}"))
        try:
            settings = proof_config(config, params["seed"]) if proof else None
            result = notebook.execute_local(
                NOTEBOOK,
                params,
                out,
                emit=ctx.emit,
                proof=proof,
                job_id=ctx.run_id,
                attempt_id=ctx.operation_id,
            )
            if not proof:
                _record(out, ctx)
                return {
                    "state": "rehearsed",
                    "pending_checks": result["pending_checks"],
                }
            ready = _prepare(root, out, config, params, result, payload, ctx, settings)
            atomic_write(
                out / "readiness.json", json.dumps(ready, sort_keys=True).encode()
            )
            return ready
        except SelectionHold:
            hold = {
                "state": "hold",
                "pending_checks": ["selection"],
                "action": "Check the selected source and reference bindings, filenames and fingerprints before preparing again.",
            }
            ctx.emit({"chapter": "selection", **hold})
            return hold
        except Exception:
            ctx.emit(
                {
                    "chapter": "readiness",
                    "state": "failed",
                    "action": "Inspect the previous chapter and private run evidence before retrying.",
                }
            )
            raise

    return dict.fromkeys(("validate", "dry_run", "prepare"), handle)
