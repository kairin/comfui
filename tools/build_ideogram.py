"""Generate notebooks/ideogram.ipynb. Offline only; writes one file given as argv[1]."""
import sys

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

cells = []
_n = [0]


def add(cell, cid):
    cell["id"] = cid
    cells.append(cell)


def md(cid, text):
    add(new_markdown_cell(text), cid)


def code(cid, src, tags=None):
    c = new_code_cell(src.strip("\n"))
    if tags:
        c["metadata"]["tags"] = tags
    c["metadata"]["environment"] = ["local", "colab"]
    add(c, cid)


md("title", """# Ideogram on Colab: maintained notebook

One notebook for local preparation and remote execution. A local run (`phase = "prepare"`) checks parameters, logs and stages receipts in a scratch folder. It does no network call, no Drive write and no GPU work. Selecting `local_proof` requests a separate manager-run hardware trial. The notebook never marks that trial as passed. Remote execution (`phase = "execute"`) needs a Colab runtime and an approval that matches the plan hash. Steps that are not yet implemented hold the run; they never pass silently.

Each chapter has an action cell and a verification cell. See `docs/colab-manager.md`.""")

code("parameters", '''
# Injected by Papermill. Values here are defaults for a local, no-cost run.
run_id = "local-001"
phase = "prepare"
workflow = "ideogram-person-transfer"
drive_root = "ideogram"
input_set = "reviewed-fixture-01"
variation_mode = "comparison"
seed = 42
local_proof = False
generate = False
move_originals = False
approved_plan_hash = ""
''', tags=["parameters"])

code("ch0-1-act", '''
# 0.1 Action: validate parameters, detect the environment, start a redacted log.
import hashlib, importlib.util, json, os, re, tempfile, time
from pathlib import Path

_ALLOWED_PHASE = {"prepare", "execute"}
_ALLOWED_MODE = {"comparison"}
_ALLOWED_WORKFLOW = {"ideogram-person-transfer"}
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def _check_params():
    problems = []
    for name, value in (("run_id", run_id), ("drive_root", drive_root), ("input_set", input_set)):
        if not isinstance(value, str) or not _ID.fullmatch(value):
            problems.append(f"{name} must match {_ID.pattern}")
    if phase not in _ALLOWED_PHASE:
        problems.append("phase must be prepare or execute")
    if workflow not in _ALLOWED_WORKFLOW:
        problems.append("workflow is not on the allowlist")
    if variation_mode not in _ALLOWED_MODE:
        problems.append("variation_mode is not on the allowlist")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        problems.append("seed must be a non-negative integer")
    for name, value in (("local_proof", local_proof), ("generate", generate), ("move_originals", move_originals)):
        if not isinstance(value, bool):
            problems.append(f"{name} must be a boolean")
    if phase == "execute" and local_proof:
        problems.append("local proof requires prepare phase")
    if phase == "prepare" and (generate is True or move_originals is True):
        problems.append("prepare phase cannot generate or move originals")
    return problems


PARAM_PROBLEMS = _check_params()
if PARAM_PROBLEMS:
    raise SystemExit("Parameter check failed: " + "; ".join(PARAM_PROBLEMS))

try:
    ON_COLAB = importlib.util.find_spec("google.colab") is not None
except ModuleNotFoundError:
    ON_COLAB = False
STAGE_OK = {}
_SECRET = re.compile(r"(hf_[A-Za-z0-9]{8,}|ghp_[A-Za-z0-9]{8,}|sk-[A-Za-z0-9]{8,}|[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+\\.[A-Za-z0-9.-]+|Bearer\\s+\\S+|[?&](?:token|key|sig|signature)=[^&\\s]+)")


def redact(text):
    return _SECRET.sub("[REDACTED]", str(text))


WORK = Path(os.environ["IDEOGRAM_SCRATCH"]) if "IDEOGRAM_SCRATCH" in os.environ else Path(tempfile.mkdtemp(prefix=f"ideogram-{run_id}-"))
PENDING = {"1": "drive", "2": "inventory", "3": "model_loading", "4": "workflow",
           "5": "selection", "6": "generation", "7": "outputs"} if phase == "prepare" else {}
PENDING_CHECKS = list(PENDING.values()) + (["hosted_runtime"] if phase == "prepare" else [])
LOG = WORK / "events.jsonl"


def event(stage, status, **fields):
    rec = {"t": round(time.time(), 3), "stage": stage, "status": status}
    rec.update({k: redact(v) for k, v in fields.items()})
    with LOG.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\\n")
    return rec


def require(stage):
    if not STAGE_OK.get(stage):
        raise RuntimeError(f"Stage {stage} has not passed verification; rerun its cells in order")


PLAN_HASH = hashlib.sha256(json.dumps(
    {"run_id": run_id, "workflow": workflow, "input_set": input_set,
     "variation_mode": variation_mode, "seed": seed}, sort_keys=True).encode()).hexdigest()
STAGE_OK["0"] = False
event("0", "started", on_colab=ON_COLAB, phase=phase, plan_hash=PLAN_HASH)
print("run", run_id, "phase", phase, "colab", ON_COLAB)
''')

code("ch0-1-ver", '''
# 0.2 Verify: log is readable and redaction works.
STAGE_OK["0"] = False
assert LOG.exists() and LOG.read_text().strip(), "log not written"
assert "hf_ABCDEFGH12345" not in redact("x hf_ABCDEFGH12345 y")
STAGE_OK["0"] = True
event("0", "verified")
print("chapter 0 ok")
''')


def chapter(n, title, action_body, verify_body, remote_note):
    md(f"ch{n}-md", f"## Chapter {n}. {title}\n\n{remote_note}")
    code(f"ch{n}-act", f"""
# {n}.1 Action
require("{n - 1}")
STAGE_OK["{n}"] = False
event("{n}", "started")
{action_body.strip()}
""")
    code(f"ch{n}-ver", f"""
# {n}.2 Verify
STAGE_OK["{n}"] = False
{verify_body.strip()}
STAGE_OK["{n}"] = True
event("{n}", "pending" if "{n}" in PENDING else "verified")
print("chapter {n}", "pending" if "{n}" in PENDING else "ok")
""")


HOLD = '''
if phase == "execute":
    event("{n}", "held", reason="remote step not implemented in this revision")
    raise SystemExit("HELD: chapter {n} remote step is not implemented; no GPU work was started")
'''

chapter(1, "Drive root and scratch folders",
        '''
DRIVE_ALIAS = {"ideogram": ("/content/drive/MyDrive/Ideogram" if phase == "execute" else str(WORK / "drive-stand-in"))}
ROOT = Path(DRIVE_ALIAS[drive_root]) if drive_root in DRIVE_ALIAS else None
if ROOT is None:
    raise SystemExit("drive_root alias is not configured")
if phase == "execute" and not ON_COLAB:
    raise SystemExit("execute phase needs a Colab runtime")
if phase == "execute" and not os.path.ismount("/content/drive"):
    raise SystemExit("Drive is not mounted; mount it in the browser first")
if phase == "prepare":
    for sub in ("Inputs", "References", "Models", "Results", "Runs"):
        (ROOT / sub).mkdir(parents=True, exist_ok=True)
''',
        '''
if phase == "prepare":
    assert all((ROOT / s).is_dir() for s in ("Inputs", "References", "Models", "Results", "Runs"))
    assert not any(p.is_symlink() for p in ROOT.rglob("*"))
    assert str(ROOT).startswith(str(WORK)), "prepare must stay in scratch"
''',
        "Local: create a scratch stand-in tree. Remote: require a mounted Drive. A prepare run never touches Drive.")

chapter(2, "Pinned sources and weight inventory",
        '''
INVENTORY = None
for cand in (Path("docs/ideogram-models.json"),):
    if cand.is_file():
        INVENTORY = json.loads(cand.read_text())
        break
''' + HOLD.format(n=2),
        '''
if INVENTORY is not None:
    rows = INVENTORY if isinstance(INVENTORY, list) else INVENTORY.get("models", INVENTORY)
    event("2", "inventory", rows=len(rows))
else:
    event("2", "inventory", rows="not found; fixture not available in this working directory")
''',
        "Reads the reviewed weight inventory when present. Downloads and installs are held until pins and checksums are reviewed.")

chapter(3, "Environment and model loading",
        HOLD.format(n=3) + '''
event("3", "skipped", reason="prepare phase builds no environment")
''',
        '''
assert phase == "prepare" or STAGE_OK.get("2")
''',
        "Remote only: Python, torch and CUDA compatibility, model search paths. Held in this revision.")

chapter(4, "ComfyUI graph and node checks",
        HOLD.format(n=4) + '''
event("4", "skipped", reason="prepare phase starts no server")
''',
        '''
assert phase == "prepare" or STAGE_OK.get("3")
''',
        "Local: validate graph references against a pinned fixture. Remote: loopback server and live node schemas. Held in this revision.")

chapter(5, "Source and reference selection",
        HOLD.format(n=5) + '''
HELD_JOBS = []
event("5", "skipped", reason="no inputs scanned in prepare phase")
''',
        '''
assert isinstance(HELD_JOBS, list)
''',
        "Hash inputs, rank candidates, hold ambiguous choices for review. Held in this revision.")

chapter(6, "Approved variant generation",
        '''
if generate:
    if approved_plan_hash != PLAN_HASH:
        event("6", "held", reason="approval does not match plan hash")
        raise SystemExit("HELD: approval does not match the current plan hash")
''' + HOLD.format(n=6) + '''
event("6", "skipped", reason="generate is false")
''',
        '''
assert generate is False or approved_plan_hash == PLAN_HASH
''',
        "Needs generate=true and an approval bound to the plan hash. Cancellation never implies approval.")

chapter(7, "Output verification and originals",
        '''
if move_originals:
    event("7", "held", reason="move needs separate explicit approval")
    raise SystemExit("HELD: moving originals needs a separate approval")
event("7", "skipped", reason="no outputs in prepare phase")
''',
        '''
assert move_originals is False
''',
        "Reopen each persisted output through a second read. Originals stay untouched by default.")

chapter(8, "Reconcile receipts and release",
        '''
RECEIPT = {"run_id": run_id, "plan_hash": PLAN_HASH, "phase": phase,
           "stages": sorted(k for k, v in STAGE_OK.items() if v and k not in PENDING)}
(WORK / "receipt.json").write_text(json.dumps(RECEIPT, sort_keys=True))
''',
        '''
back = json.loads((WORK / "receipt.json").read_text())
assert back["plan_hash"] == PLAN_HASH
''',
        "Reconcile remote receipts with local history. Release only the session this job owns.")

md("ch9-md", "## Chapter 9. Final report\n\nWrites a sanitized summary. Raw execution artifacts stay in private storage.")
code("ch9-act", '''
# 9.1 Action
require("8")
STAGE_OK["9"] = False
SUMMARY = {"run_id": run_id, "phase": phase, "plan_hash": PLAN_HASH,
           "on_colab": ON_COLAB, "verified_stages": sorted(k for k, v in STAGE_OK.items() if v and k not in PENDING),
           "pending_checks": PENDING_CHECKS, "local_proof": local_proof,
           "note": "Local hardware results require separate evidence from the manager."}
(WORK / "report.json").write_text(redact(json.dumps(SUMMARY, sort_keys=True)))
''')
code("ch9-ver", '''
# 9.2 Verify
STAGE_OK["9"] = False
assert json.loads((WORK / "report.json").read_text())["plan_hash"] == PLAN_HASH
STAGE_OK["9"] = True
event("9", "verified")
print("report ok; notebook finished")
''')

nb = new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
nb.metadata["language_info"] = {"name": "python"}
nbformat.validate(nb)
nbformat.write(nb, sys.argv[1])
print("wrote", sys.argv[1], len(cells), "cells")
