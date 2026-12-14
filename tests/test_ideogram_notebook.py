"""Offline checks for notebooks/ideogram.ipynb.

Run: python -m pytest tests -q   (needs nbformat, nbclient, papermill, ipykernel, pytest)
No network, no GPU, no Drive. The run executes in a temporary directory.
"""

import re
import tempfile
from pathlib import Path

import nbformat
import pytest
from papermill.exceptions import PapermillExecutionError

ROOT = Path(__file__).resolve().parent.parent
NB = ROOT / "notebooks" / "ideogram.ipynb"
pytestmark = pytest.mark.skipif(
    not NB.exists(), reason="notebooks/ideogram.ipynb does not exist yet"
)


@pytest.fixture(scope="module")
def nb():
    return nbformat.read(NB, as_version=4)


def code(nb):
    return [c for c in nb.cells if c.cell_type == "code"]


def test_valid_and_unique_ids(nb):
    nbformat.validate(nb)
    ids = [c.id for c in nb.cells]
    assert len(ids) == len(set(ids))


def test_single_parameters_cell_first_code(nb):
    tagged = [c for c in code(nb) if "parameters" in c.metadata.get("tags", [])]
    assert len(tagged) == 1
    assert code(nb)[0] is tagged[0]


def test_no_outputs_and_no_secrets_or_host_paths(nb):
    for c in code(nb):
        assert not c.outputs and c.execution_count is None
        src = c.source
        assert "/home/" not in src and not re.search(r"(?<![\w.])/tmp/", src)
        assert not re.search(
            r"\b(hf_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,})", src
        )


def test_colab_import_is_guarded(nb):
    for c in code(nb):
        for line in c.source.splitlines():
            if re.match(r"\s*(from|import)\s+google\.colab", line):
                pytest.fail("unguarded google.colab import: " + line)


def test_chapters_have_action_and_verify_pairs(nb):
    ids = [c.id for c in nb.cells]
    for n in range(1, 9):
        assert f"ch{n}-act" in ids and f"ch{n}-ver" in ids
        assert ids.index(f"ch{n}-ver") == ids.index(f"ch{n}-act") + 1
    assert ids.index("ch9-ver") == ids.index("ch9-act") + 1
    assert ids.index("ch0-1-ver") == ids.index("ch0-1-act") + 1


def test_prepare_run_passes_offline():
    import papermill as pm

    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "out.ipynb"
        pm.execute_notebook(
            str(NB),
            str(out),
            cwd=d,
            engine_name="nbclient",
            progress_bar=False,
            parameters={"run_id": "test-001"},
        )
        res = nbformat.read(out, as_version=4)
        assert not any(
            o.get("output_type") == "error" for c in code(res) for o in c.outputs
        )


def test_execute_phase_refused_off_colab():
    import papermill as pm

    with tempfile.TemporaryDirectory() as d, pytest.raises(PapermillExecutionError):
        pm.execute_notebook(
            str(NB),
            str(Path(d) / "o.ipynb"),
            cwd=d,
            engine_name="nbclient",
            progress_bar=False,
            parameters={"phase": "execute"},
        )


def test_bad_parameters_rejected():
    import papermill as pm

    for bad in ({"run_id": "../x"}, {"seed": -1}, {"generate": True}):
        with tempfile.TemporaryDirectory() as d, pytest.raises(PapermillExecutionError):
            pm.execute_notebook(
                str(NB),
                str(Path(d) / "o.ipynb"),
                cwd=d,
                engine_name="nbclient",
                progress_bar=False,
                parameters=bad,
            )


def test_prepare_only_changes_only_injected_cell():
    from papermill.iorw import load_notebook_node
    from papermill.parameterize import parameterize_notebook

    src = load_notebook_node(str(NB))
    before = [(c.id, c.source) for c in src.cells]
    new = parameterize_notebook(load_notebook_node(str(NB)), {"run_id": "x-1"})
    injected = [
        c for c in new.cells if "injected-parameters" in c.metadata.get("tags", [])
    ]
    assert len(injected) == 1
    rest = [(c.id, c.source) for c in new.cells if c is not injected[0]]
    assert rest == before
