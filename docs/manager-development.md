# Ideogram manager development

Use the repository root, Bash, Python 3.12 and uv. The [validation guide](../specs/001-prepare-ideogram-runs/quickstart.md) separates local rehearsals from authorized hardware and hosted trials. The baseline below uses synthetic inputs and a local Jupyter kernel. It requires no credentials, Drive mount, model downloads, GPU or Colab session.

## Check prerequisites

~~~bash
uv --version
python3.12 --version
uv sync --locked --offline
.venv/bin/python -c 'import fastapi, ipykernel, nbclient, nbformat, papermill, pytest, sqlite3'
~~~

The offline sync requires a populated uv cache. For an initial install with package access, use `uv sync --locked`. Resolve missing packages before testing and keep the lockfile unchanged. The local kernel needs permission to open loopback sockets on a trusted machine.

For later staging and hosted development, check the installed tools without accessing an account.

~~~bash
hf --help
rclone version
colab --help
~~~

These commands establish tool availability only. Keep provider credentials in the host credential store. Never put them in notebook parameters, generated files or diagnostic output.

## Reproduce the notebook baseline

Run this block in Bash. It creates a fresh owner-only directory outside the checkout, leaves it available for inspection and keeps temporary kernel files under it.

~~~bash
(
  set -eu
  umask 077
  out=$(mktemp -d /tmp/ideogram-baseline.XXXXXXXX)
  printf 'Private workspace: %s\n' "$out"
  export TMPDIR="$out"
  source .venv/bin/activate
  python -m pytest -q tests/test_ideogram_notebook.py
  python tools/prepare_notebook.py run notebooks/ideogram.ipynb '{"run_id":"test-001"}' "$out"
  python tools/prepare_notebook.py remote notebooks/ideogram.ipynb '{"run_id":"test-001","phase":"execute"}' "$out"
  for file in ideogram.out.ipynb ideogram.remote.ipynb prepare-record.json; do
    test -s "$out/$file"
  done
)
~~~

The original nine tests cover notebook structure, cell identifiers, clean outputs, parameter injection, chapter checks, a fixture run and rejection of invalid parameters or hosted execution on a local machine. Expect all nine to pass with no skips. The `run` command executes fixture chapters. The `remote` command prepares an unexecuted copy and records its source and profile fingerprints. Neither command establishes real model readiness, Google Drive durability or GPU release.

Keep durable run records and recovery downloads in an owner-only directory outside Git on persistent storage. The temporary directory above is only for disposable fixture evidence. For the wider offline suite use `.venv/bin/python -m pytest tests -q` with the default exclusion of live tests. Follow the validation guide for separate live authorization and acceptance.

## Run the local workbench

Run these commands in two terminals from the checkout after the locked sync. The first starts the loopback UI. The second services queued work independently of the browser.

~~~bash
.venv/bin/python -m ideogram_manager serve
~~~

~~~bash
.venv/bin/python -m ideogram_manager worker
~~~

Open http://127.0.0.1:8765/ on this machine. Read the login token from the private manager.token file at the location printed by the server. Enter it only in the local workbench. Restarting the server rotates it. Each command accepts the same optional `--root` pointing to a private owner-only directory outside Git. The default is `~/.local/share/ideogram-manager`. Use `once` in place of `worker` to process a single pending operation.

Create a fixture-a run. Validate checks the source notebook and inputs. Dry run executes the fixture in a private kernel and should finish as rehearsed. Inspect recent events and pending hardware checks. The worker stores the prepared copy, executed copy and receipt in the run's private attempt directory. A rehearsal cannot enable paid launch.

## Register a local proof

Prepare requires an operator-reviewed ComfyUI API graph, a reachable loopback ComfyUI server, the hf and rclone executables and a configured private Drive alias. It submits a real local prompt when capacity permits and can write to Drive. Never register unreviewed workflows. Confirm all model loader names, input photos, permissions, node implementations, dependencies and revisions before registering. Store no provider credentials inside the graph or input registry.

In the private root create inputs.json with one key per input-set alias. Restart both processes after a change. Each alias maps to these fields.

| Field | Required value |
| --- | --- |
| proof.graph | The actual ComfyUI API-format graph object, keyed by node ID. Use preloaded local input names corresponding to the selected photos. |
| proof.required_vram_bytes | Positive measured or reviewed hardware requirement for this workflow |
| proof.port and proof.timeout | Optional local port and timeout in seconds, default 8188 and 300 |
| proof.seed_node | String node ID when several nodes have literal seed or noise_seed inputs. The selected field receives the run seed. |
| proof.input_bindings | One entry per LoadImage image field, covering every selected source and reference. See below. |
| manifest.drive_root | Registered rclone root such as ideogram:Ideogram |
| manifest.assets | Complete list of reviewed assets, including at least model and input roles, plus all references, encoders, dependencies and helpers needed by the graph |

Each asset needs role, name, revision, size in bytes, sha256 and a relative destination path. Use source for a relative file under the private root, or provider for an approved download. For an existing Drive-only file omit both. Alternate Drive paths go in alternates. A Hugging Face provider needs kind hf, repo, file, access and license booleans set true and a pinned commit in the asset revision. A Civitai provider needs kind civitai, approved access and license, an exact numeric version and the worker's protected Civitai credential. See tests/contracts/test_inventory.py for synthetic examples.

For each `proof.input_bindings` entry, set `node_id` to the graph node ID string, `input_name` to `image`, `role` to `input` or `reference`, and `asset_name` to the matching manifest name. Use the exact ComfyUI input basename for `filename` and copy the reviewed asset's integer `size` and lowercase hexadecimal `sha256`. This version supports LoadImage nodes with plain filenames. It holds missing bindings and mismatches for correction. The adapter checks the actual input bytes through ComfyUI before submitting a prompt or recording a memory deferral. Drive relocation is permitted when role, name, size and digest still match.

The manager stages the configured notebook and graph automatically. Local generation and the staged graph share the same selected seed. The registry is trusted configuration. Review custom node dependencies and the intended photo mapping before registration. Keep the input folder unchanged during execution. The preflight cannot lock an external ComfyUI folder during sampling. Shared Drive replacement uses one publisher per private manager workspace. Retry a busy publisher after the active transfer finishes. Re-prepare stale runs before use. A measured memory deferral remains visible in the readiness result. Hosted execution stays disabled.

The separate character-batch workflow requires VM-only model acquisition under its R13 rules. The generic Ideogram manager rejects this workflow. Do not register it as an ordinary Drive-backed graph. The home-device capability and conditioning package checks are standalone offline components until their scheduling and runtime integration tasks are complete.
