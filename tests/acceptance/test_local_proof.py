"""The notebook proves execution of local chapters, never GPU capability by itself."""

import json
import os
from pathlib import Path

import nbformat
import pytest

from ideogram_manager.notebook import (
    bind_prompt,
    execute_local,
    prepare_copy,
    validate_notebook,
)

NB = Path(__file__).resolve().parents[2] / "notebooks/ideogram.ipynb"


@pytest.mark.offline
@pytest.mark.parametrize("iteration", range(10))
def test_offline_rehearsal(private_root, iteration):
    original = NB.read_bytes()
    events = []
    result = execute_local(
        NB,
        {"run_id": f"trial-{iteration}"},
        private_root,
        emit=events.append,
        proof=iteration == 9,
    )
    assert result["local_proof"] == (iteration == 9)
    assert {"hosted_runtime", "generation", "outputs"} <= set(result["pending_checks"])
    assert not {"3", "4", "5", "6", "7"} & set(result["verified_stages"])
    assert NB.read_bytes() == original
    assert (private_root / result["output"]).is_file()
    assert (private_root / "report.json").is_file()
    receipt = json.loads((private_root / "receipt.json").read_bytes())
    assert receipt["job_id"] == f"trial-{iteration}" and "prompt_id" not in receipt
    if iteration == 9:
        bound = bind_prompt(
            private_root, job_id=receipt["job_id"], prompt_id="mock-observed-1"
        )
        assert bound["prompt_id"] == "mock-observed-1"
        with pytest.raises(ValueError):
            bind_prompt(private_root, job_id=receipt["job_id"], prompt_id="other")
    else:
        with pytest.raises(ValueError):
            bind_prompt(
                private_root, job_id=receipt["job_id"], prompt_id="not-submitted"
            )
    assert all(event["host"] == "local" for event in events)
    starts = [event["cell"] for event in events if event["state"] == "started"]
    assert len(starts) == len(set(starts)) == 22
    assert "ch9-ver" in starts
    assert "pending" in [event["state"] for event in events]


@pytest.mark.offline
def test_injected_copy_only(private_root):
    result = prepare_copy(NB, {"phase": "execute", "run_id": "trial"}, private_root)
    before = nbformat.read(NB, 4)
    after = nbformat.read(private_root / result["output"], 4)
    assert after.cells.pop(2).metadata.tags == ["injected-parameters"]
    assert after.cells == before.cells
    assert after.metadata == before.metadata
    with pytest.raises(ValueError):
        validate_notebook(private_root / result["output"])


@pytest.mark.offline
def test_refuse_tampered_injection(private_root, monkeypatch):
    from ideogram_manager import notebook

    real = notebook.parameterize_notebook

    def tamper(*args, **kwargs):
        copy = real(*args, **kwargs)
        copy.cells[-1].source = "print(1)"
        return copy

    monkeypatch.setattr(notebook, "parameterize_notebook", tamper)
    with pytest.raises(ValueError, match="injection"):
        prepare_copy(NB, {}, private_root)


@pytest.mark.offline
@pytest.mark.parametrize(
    ("code", "state"),
    [
        ("import time; time.sleep(10)", "timeout"),
        ("import nonexistent_ideogram_fixture_helper", "failed"),
    ],
)
def test_partial_evidence(private_root, code, state):
    source = nbformat.read(NB, 4)
    source.cells[2].source = code
    path = private_root / "fault.ipynb"
    nbformat.write(source, path)
    events = []
    with pytest.raises(RuntimeError, match=state):
        execute_local(path, {}, private_root, emit=events.append, timeout=1)
    assert events[-1]["cell"] == "ch0-1-act"
    assert events[-1]["state"] == state
    partial = nbformat.read(private_root / "fault.out.ipynb", 4)
    assert partial.cells[1].execution_count == 1
    assert partial.cells[-1].execution_count is None


@pytest.mark.offline
def test_hosted_phase_refused_locally(private_root):
    with pytest.raises(ValueError, match="phase"):
        execute_local(
            NB, {"phase": "execute"}, private_root, emit=lambda event: None, proof=True
        )


@pytest.mark.live
def test_real_local_edit(private_root):
    config = os.environ.get("IDEOGRAM_LOCAL_PROOF_CONFIG")
    if not config:
        pytest.skip("requires an explicitly configured local edit")
    from ideogram_manager.adapters.comfyui import prove

    result = prove(json.loads(Path(config).read_text()), private_root)
    assert result["state"] == "verified"
