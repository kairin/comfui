"""Prove a trusted, registered ComfyUI API graph against a local server."""

import io
import re
import time
from graphlib import TopologicalSorter
from hashlib import sha256
from pathlib import Path

import httpx
from PIL import Image

from ..storage import atomic_write, private_root, safe_child


def _validate_graph(graph, catalog):
    """Check the exact submitted links and loader choices before capacity deferral."""
    order = TopologicalSorter()
    outputs = set()
    for key, node in graph.items():
        info = catalog.get(node["class_type"])
        if not info:
            raise ValueError("Missing workflow dependency")
        if info.get("output_node"):
            outputs.add(key)
        required = info["input"].get("required", {})
        fields = {**required, **info["input"].get("optional", {})}
        inputs = node["inputs"]
        if not required.keys() <= inputs.keys():
            raise ValueError("Missing required node input")
        order.add(key)
        for name, value in inputs.items():
            if name not in fields:
                raise ValueError("Unknown node input")
            spec = fields[name]
            kind = spec[0]
            if isinstance(value, list):
                if (
                    len(value) != 2
                    or value[0] not in graph
                    or type(value[1]) is not int
                    or value[1] < 0
                ):
                    raise ValueError("Invalid graph connection")
                source, index = value
                order.add(key, source)
                types = catalog[graph[source]["class_type"]].get("output", [])
                if index >= len(types):
                    raise ValueError("Missing graph output")
                if (
                    isinstance(kind, str)
                    and "*" not in (kind, types[index])
                    and not (set(kind.split(",")) & set(types[index].split(",")))
                ):
                    raise ValueError("Incompatible graph connection")
            else:
                choices = kind if isinstance(kind, list) else None
                if kind == "COMBO":
                    choices = spec[1]["options"]
                if choices is not None and value not in choices:
                    raise ValueError("Unavailable loader or option")
    order.prepare()
    if not outputs:
        raise ValueError("No output node")
    return outputs


class SelectionHold(ValueError):
    """The selected input could not be bound to the graph and verified."""


def _verify_input_bindings(client, graph, bindings):
    """Prove each selected graph input is the declared bytes before submission."""
    if not isinstance(bindings, list) or not bindings:
        raise SelectionHold("Missing graph input bindings")
    bound = set()
    verified = []
    for binding in bindings:
        if not isinstance(binding, dict):
            raise SelectionHold("Invalid graph input binding")
        node_id = binding.get("node_id")
        input_name = binding.get("input_name")
        filename = binding.get("filename")
        asset_name = binding.get("asset_name")
        size = binding.get("size")
        fingerprint = binding.get("sha256")
        if (
            not all(
                isinstance(value, str) and value
                for value in (node_id, input_name, filename, asset_name)
            )
            or "/" in filename
            or "\\" in filename
            or filename in (".", "..")
            or type(size) is not int
            or size < 0
            or not isinstance(fingerprint, str)
            or not re.fullmatch(r"[a-f0-9]{64}", fingerprint)
            or (node_id, input_name) in bound
            or node_id not in graph
            or graph[node_id].get("inputs", {}).get(input_name) != filename
        ):
            raise SelectionHold("Invalid graph input binding")
        bound.add((node_id, input_name))
        data = (
            client.get(
                "/view", params={"filename": filename, "subfolder": "", "type": "input"}
            )
            .raise_for_status()
            .content
        )
        if len(data) != size or sha256(data).hexdigest() != fingerprint:
            raise SelectionHold("Graph input bytes do not match selected asset")
        verified.append(
            {"asset_name": asset_name, "node_id": node_id, "input_name": input_name}
        )
    load_nodes = {
        (node_id, "image")
        for node_id, node in graph.items()
        if node.get("class_type") == "LoadImage" and "image" in node.get("inputs", {})
    }
    if load_nodes != bound:
        raise SelectionHold("Unbound graph image input")
    return verified


def _run(client, graph, outputs, deadline):
    result = client.post("/prompt", json={"prompt": graph}).raise_for_status().json()
    prompt = result.get("prompt_id")
    if (
        result.get("node_errors")
        or not isinstance(prompt, str)
        or not re.fullmatch(r"[\w-]+", prompt)
    ):
        raise RuntimeError("Graph submission failed")
    while time.monotonic() < deadline:
        history = client.get(f"/history/{prompt}").raise_for_status().json()
        if prompt not in history:
            time.sleep(0.25)
            continue
        record = history[prompt]
        status = record["status"]
        if not status.get("completed") or status.get("status_str") != "success":
            raise RuntimeError("Generation failed")
        for key, output in record["outputs"].items():
            if key not in outputs:
                continue
            for entry in output.get("images", []):
                if entry.get("type") != "output":
                    continue
                filename = entry["filename"]
                folder = entry.get("subfolder", "")
                if "/" in filename or not filename:
                    raise ValueError("Invalid output name")
                relative = f"{folder}/{filename}" if folder else filename
                # Validate the remote relative path without resolving any server path locally.
                if "\\" in relative or any(
                    part in ("", ".", "..") for part in relative.split("/")
                ):
                    raise ValueError("Invalid output subfolder")
                params = {"filename": filename, "subfolder": folder, "type": "output"}
                return prompt, client.get(
                    "/view", params=params
                ).raise_for_status().content
        raise RuntimeError("No generated output image")
    raise RuntimeError("Local generation timeout")


def prove(config: dict, out: Path) -> dict:
    """Use trusted operator settings only. A missing server is a software failure."""
    port = config.get("port", 8188)
    timeout = config.get("timeout", 300)
    required = config.get("required_vram_bytes")
    graph = config.get("graph")
    if (
        type(port) is not int
        or not 1 <= port <= 65535
        or type(timeout) not in (float, int)
        or not 0 < timeout <= 86400
        or type(required) is not int
        or required <= 0
        or not isinstance(graph, dict)
        or not graph
    ):
        raise ValueError("Invalid proof profile")
    target = safe_child(private_root(out), "proof.png")
    if target.exists():
        raise ValueError("Proof output already exists")
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            follow_redirects=False,
            trust_env=False,
            timeout=min(timeout, 30),
        ) as client:
            catalog = client.get("/object_info").raise_for_status().json()
            outputs = _validate_graph(graph, catalog)
            verified_inputs = _verify_input_bindings(
                client, graph, config.get("input_bindings")
            )
            devices = client.get("/system_stats").raise_for_status().json()["devices"]
            device = devices[0]
            capacity = device["vram_total"]
            if type(capacity) is not int or capacity < 0 or not device["name"]:
                raise ValueError("Invalid capacity measurement")
            evidence = {
                "device": device["name"],
                "vram_total": capacity,
                "required_vram_bytes": required,
            }
            if capacity < required:
                return {
                    **evidence,
                    "state": "deferred",
                    "reason": "insufficient_vram",
                    "pending": ["generation", "image_verification"],
                    "input_bindings_verified": verified_inputs,
                }
            prompt_id, data = _run(client, graph, outputs, time.monotonic() + timeout)
        with Image.open(io.BytesIO(data)) as decoded:
            decoded.load()
            png = io.BytesIO()
            decoded.save(png, format="PNG")
        digest = sha256(png.getvalue()).hexdigest()
        atomic_write(target, png.getvalue())
        with Image.open(target) as saved:
            saved.load()
        if sha256(target.read_bytes()).hexdigest() != digest:
            raise RuntimeError("Local output changed")
        return {
            **evidence,
            "state": "verified",
            "prompt_id": prompt_id,
            "image": target.name,
            "sha256": digest,
            "input_bindings_verified": verified_inputs,
        }
    except (
        httpx.HTTPError,
        OSError,
        KeyError,
        IndexError,
        AttributeError,
        TypeError,
    ) as exc:
        raise RuntimeError("Local ComfyUI proof failed") from exc
