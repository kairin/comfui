# Implementation Plan: Prepare and run Ideogram batches

**Git branch** 20261214-194034-colab-manager-design · **Feature** 001-prepare-ideogram-runs · **Date** 2026-12-14  
**Input** [Feature specification](spec.md)

## Summary

Prove one representative edit locally when possible. Stage the reviewed workload once, recheck Drive before spending compute, then run only authorized work. Keep every generated file recoverable and track GPU release independently of delivery. Build the same workflow for home preparation after the hosted path is recoverable.

## Technical Context

| Concern | Decision |
| --- | --- |
| Language and platform | Python 3.12 local Linux manager, compatible pinned Python environment per Colab or home host |
| Dependencies | FastAPI loopback UI, SQLite worker journal, nbformat, Papermill, nbclient, ipykernel, rclone, hf, Colab CLI and ComfyUI |
| Storage | Private local run directories outside Git, shared private Google Drive inventory, VM scratch and per-file recovery copies |
| Tests | pytest, fake command adapters, fixture kernels, isolated storage trials, separately authorized live acceptance |
| Project type | Single local web application with a worker process and portable notebook runner |
| Performance | Zero unchanged provider downloads, no early release, measure overlap and idle time in three matched trials per mode |
| Scope | One operator, one active paid session per run, one initial generation lane, bounded preparation, 6-image and 20-item acceptance batches |
| Constraints | No paid allocation in local modes. No public inference endpoints, private inputs in Git, secrets in notebooks or unreviewed archive execution. |

## Constitution Check

**Before research** The repository constitution is an unratified placeholder. No project principles can be inferred from its example text. Apply the active workspace rules, approved scope, privacy boundaries and the specification's consent, budget and persistence requirements. Design may proceed.

**After design** Pass for planning. Local validation is isolated, paid actions require a current grant, original moves have separate consent, and the contracts distinguish local recovery, Drive verification and release. No exception required. Hardware and production acceptance remain separate from design review.

## Project Structure

### Documentation (this feature)

[Research](research.md) · [Data model](data-model.md) · [Manager contract](contracts/manager.md) · [Runtime contract](contracts/runtime.md) · [Validation guide](quickstart.md)

### Source Code (repository root)

Proposed layout, retaining the existing generator, notebook, helper and offline tests.

~~~text
notebooks/ideogram.ipynb
tools/{build_ideogram,prepare_notebook}.py
ideogram_manager/
  api.py, ui/                       local review, approvals and status
  worker.py, journal.py             leases, scheduling, recovery and budget
  notebook.py, runtime_runner.py    local execution and remote chapters
  inventory.py, delivery.py         assets, verification and fallback
  adapters/                         colab, rclone, providers, ComfyUI, Spark
tests/
  test_ideogram_notebook.py
  fixtures/, contracts/, acceptance/
~~~

Keep the manager and notebook in this repository. Reuse the sibling ComfyUI project's registry, node and encoder interfaces through versioned adapters. Changes inside the sibling repository require separate implementation work. Never execute the G64 bundle or use the archive as a dependency.

## Delivery sequence and acceptance gates

| Order | Work and dependency | Exit evidence | Coverage |
| --- | --- | --- | --- |
| 1 | Establish run journal, UI status, isolated profiles and notebook hooks | Deterministic dry runs, timeout evidence and real local image or measured deferral | FR-001–004, SC-001 |
| 2 | Resolve inventory and stage files using the journal | Two-workflow reuse, verified replacement, missing provider and moved-path tests | FR-015–019, SC-001 |
| 3 | Add consent, Drive probes, CLI and remote receipts behind fake adapters | Reject stale grants, false mounts, wrong GPU, changed inputs and unowned sessions | FR-005–006, FR-013, FR-020–021, SC-002 |
| 4 | Integrate recursive scheduling, output capture, shutdown and recovery before paid trials | Interrupt after seven, verify fallback and replay, prove no premature termination | FR-007–008, FR-022–023, SC-003, SC-007 |
| 5 | Exercise one real preview and then an approved batch with no home inference calls | Independent Drive read after confirmed release and operator recovery review | SC-002, SC-006, SC-007 |
| 6 | Add private home device checks and bounded lookahead using the same journal | Six-image trace, memory fallback, matched timings and held items | FR-009–010, FR-014, SC-004, SC-006 |
| 7 | Enable dependency-specific reuse and validated conditioning transport | Five invalidation trials and numerical plus visual acceptance | FR-011–012, SC-005 |

Steps 1–4 are the offline implementation path. Use an isolated approved Drive folder for integration checks. Release paid execution only after the simulated recovery and targeting tests pass. Break this sequence into tasks in the next Spec Kit phase.

## Review corrections · 2026-12-15

The independent review of 13dc6be plus working-tree fingerprint 482aadef18c6 confirmed two defects. R1 affects shared-file replacement (FR-016, FR-024). R3 affects proof of selection (FR-003, FR-025). R2 is a budget verification question under FR-005 and FR-023. Two observations at the same elapsed time do not by themselves demonstrate overspending.

Run the three review tracks alongside the malformed recovery checks below. For R1, compare resolved physical identities before publication, guard aliases for the duration of reads and invalidate every affected snapshot. Recheck the current snapshot when serving readiness. For R3, resolve explicit selected inputs against the registered graph and verify actual bytes against the staged identities. For R2, drive the clock across the original deadline with a fake session. Require independent review of the fixes and keep hosted execution disabled. See [repair tasks](tasks.md#phase-9-incremental-integration-safeguards).

## Complexity Tracking

No constitution exceptions. Separate worker and runner processes are needed to survive browser disconnects and preserve remote evidence. SQLite is sufficient for the initial single-manager scope.

## Incremental amendment — integration safeguards

The existing inventory and run snapshot remain authoritative. The amendment
adds three checks before any reuse or resume path can advance.

1. **Alias and reader gate.** Resolve a Drive alias to its current object and
   compare the object revision, size, fingerprint, persistence class, and
   active-reader state with the immutable run asset snapshot. Reuse may proceed
   only for the same identity. Replacement waits for active readers, publishes
   the new version atomically, and invalidates dependent preparation records.
2. **Graph-source gate.** The workflow adapter records the selected source
   identity and the resolved image actually bound to the graph input. It checks
   both before planning and before generation. A mismatch becomes a held
   chapter with no verified output.
3. **Defensive resume gate.** Journal import validates every history and
   receipt row before indexing it. Missing or malformed identity fields produce
   a held reconciliation result and sanitized evidence. They never raise into
   the worker and never become dispatchable work.

Tests are written first and remain unchecked until implementation and
independent acceptance evidence exist. The three safeguards are sequenced
after the current journal and inventory foundations and before hosted or
Home Distributed acceptance. Budget, Spark provenance, uncertain delivery,
cross-device receipts, and live trials remain validation-only questions and
continue to use the existing approval, package, recovery, and hosted-trial
gates.
