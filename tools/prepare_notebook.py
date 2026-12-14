"""Local Papermill/nbclient preparation for a reviewed notebook.

Usage (offline; needs papermill, nbclient, nbformat):
    python tools/prepare_notebook.py run   notebooks/ideogram.ipynb '{"run_id": "r-1"}' OUT_DIR
    python tools/prepare_notebook.py remote notebooks/ideogram.ipynb '{"run_id": "r-1", "phase": "execute"}' OUT_DIR

`run` executes in a private working directory and writes the output notebook to OUT_DIR.
`remote` only injects parameters, checks that the sole change is the injected cell,
and writes the copy. Neither command uses the network, Drive or secrets.
"""

import json
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ideogram_manager.notebook import execute_local, prepare_copy, validate_profile

__all__ = ["prepare_remote", "run_local", "validate_profile"]


def prepare_remote(notebook, profile, out_dir):
    return prepare_copy(Path(notebook), profile, Path(out_dir))


def run_local(notebook, profile, out_dir):
    return execute_local(
        Path(notebook),
        profile,
        Path(out_dir),
        emit=lambda event: None,
        proof=profile.get("local_proof", False),
    )


if __name__ == "__main__":
    mode, nb, prof, out = sys.argv[1:5]
    fn = {"run": run_local, "remote": prepare_remote}[mode]
    print(json.dumps(fn(nb, json.loads(prof), out), sort_keys=True))
