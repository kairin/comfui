"""Exercise the ComfyUI proof adapter with a loopback-only simulated server."""

import io
from hashlib import sha256

import httpx
import pytest
from PIL import Image

from ideogram_manager.adapters.comfyui import prove


@pytest.fixture
def proof(monkeypatch):
    graph = {
        "0": {"class_type": "LoadImage", "inputs": {"image": "selected.png"}},
        "1": {"class_type": "Loader", "inputs": {"model": "model.safetensors"}},
        "2": {
            "class_type": "Render",
            "inputs": {"source": ["0", 0], "model": ["1", 0]},
        },
    }
    info = {
        "LoadImage": {
            "input": {"required": {"image": ["STRING"]}},
            "output": ["IMAGE"],
        },
        "Loader": {
            "input": {"required": {"model": [["model.safetensors"]]}},
            "output": ["MODEL"],
        },
        "Render": {
            "input": {"required": {"source": ["IMAGE"], "model": ["MODEL"]}},
            "output_node": True,
        },
    }
    selected = b"selected input bytes"
    stream = io.BytesIO()
    Image.new("RGB", (3, 4)).save(stream, format="PNG")
    responses = {
        "/object_info": info,
        "/system_stats": {"devices": [{"name": "GPU", "vram_total": 1024}]},
        "/prompt": {"prompt_id": "abc"},
        "/history/abc": {
            "abc": {
                "status": {"completed": True, "status_str": "success"},
                "outputs": {
                    "2": {
                        "images": [
                            {
                                "filename": "image.png",
                                "subfolder": "run",
                                "type": "output",
                            }
                        ]
                    }
                },
            }
        },
        "/view": stream.getvalue(),
    }
    requests = []

    def respond(req):
        assert req.url.host == "127.0.0.1"
        requests.append(req.url.path)
        if req.method == "POST":
            import json

            assert json.loads(req.content)["prompt"] == graph
        if req.url.path == "/view" and req.url.params.get("type") == "input":
            reply = selected
        else:
            reply = responses[req.url.path]
        if isinstance(reply, httpx.Response):
            return reply
        if isinstance(reply, bytes):
            return httpx.Response(200, content=reply)
        return httpx.Response(200, json=reply)

    original = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    return (
        {
            "graph": graph,
            "required_vram_bytes": 512,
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
        responses,
        requests,
    )


def test_exact_graph_and_reopened_image(proof, private_root):
    config, responses, requests = proof
    result = prove(config, private_root)
    assert result["state"] == "verified"
    assert result["prompt_id"] == "abc"
    assert result["sha256"] == sha256(responses["/view"]).hexdigest()
    assert result["input_bindings_verified"] == [
        {"asset_name": "selected.png", "node_id": "0", "input_name": "image"}
    ]
    assert requests.index("/view") < requests.index("/prompt")
    assert requests.count("/prompt") == 1
    with Image.open(private_root / result["image"]) as image:
        assert image.size == (3, 4)


def test_hardware_deferral_requires_measurement(proof, private_root):
    config, _, requests = proof
    config["required_vram_bytes"] = 2048
    result = prove(config, private_root)
    assert result["state"] == "deferred" and result["vram_total"] == 1024
    assert "generation" in result["pending"]
    assert "/prompt" not in requests


@pytest.mark.parametrize(
    "issue", ["model", "link", "type", "missing", "device", "cycle", "redirect"]
)
def test_software_failure_never_deferred(proof, private_root, issue):
    config, responses, requests = proof
    config["required_vram_bytes"] = 2048
    if issue == "model":
        config["graph"]["1"]["inputs"]["model"] = "missing"
    elif issue == "link":
        config["graph"]["2"]["inputs"]["source"] = ["3", 0]
    elif issue == "type":
        responses["/object_info"]["Loader"]["output"] = ["MASK"]
    elif issue == "missing":
        del responses["/object_info"]["Loader"]
    elif issue == "device":
        responses["/system_stats"] = {"devices": []}
    elif issue == "cycle":
        responses["/object_info"]["Render"]["output"] = ["MODEL"]
        config["graph"]["2"]["inputs"]["source"] = ["2", 0]
    elif issue == "redirect":
        responses["/object_info"] = httpx.Response(
            302, headers={"location": "https://example.invalid"}
        )
    with pytest.raises((ValueError, RuntimeError)):
        prove(config, private_root)
    assert "/prompt" not in requests


@pytest.mark.parametrize("issue", ["corrupt", "failed", "preview", "path", "unrelated"])
def test_bad_generation_is_not_evidence(proof, private_root, issue):
    config, responses, requests = proof
    record = responses["/history/abc"]["abc"]
    if issue == "corrupt":
        responses["/view"] = b"not an image"
    elif issue == "failed":
        record["status"] = {"status_str": "error", "completed": False}
    elif issue == "preview":
        record["outputs"]["2"]["images"][0]["type"] = "temp"
    elif issue == "path":
        record["outputs"]["2"]["images"][0]["subfolder"] = "../outside"
    elif issue == "unrelated":
        record["outputs"]["3"] = record["outputs"].pop("2")
    with pytest.raises((ValueError, RuntimeError)):
        prove(config, private_root)
    assert requests.count("/prompt") == 1
    assert not (private_root / "proof.png").exists()


@pytest.mark.parametrize("issue", ["swapped_graph", "wrong_bytes", "unbound"])
def test_input_binding_mismatch_blocks_prompt(proof, private_root, issue):
    config, _, requests = proof
    if issue == "swapped_graph":
        config["graph"]["0"]["inputs"]["image"] = "other.png"
    elif issue == "wrong_bytes":
        config["input_bindings"][0]["sha256"] = "0" * 64
    else:
        config["input_bindings"] = []
    with pytest.raises(ValueError):
        prove(config, private_root)
    assert "/prompt" not in requests
