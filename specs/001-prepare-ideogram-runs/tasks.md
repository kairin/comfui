# Tasks: Prepare and run Ideogram batches

**Input** [Specification](spec.md), [plan](plan.md), [research](research.md), [data model](data-model.md), [manager contract](contracts/manager.md), [runtime contract](contracts/runtime.md) and [validation guide](quickstart.md).

## Format and path conventions

Paths start at the repository root. Field citations use the exact labels in the linked entity table. A parallel marker applies only within the execution groups below. All acceptance tests use synthetic inputs and blocked external calls unless explicitly designated as separately authorized integration trials. No task grants permission to allocate a GPU.

## Phase 1: Setup

**Goal** Establish a reproducible local environment without changing the notebook baseline.

- [X] T001 Create pyproject.toml and uv.lock for Python 3.12, FastAPI, SQLite access, nbformat, Papermill, nbclient, ipykernel and pytest with offline and live test markers.
- [X] T002 [P] Initialize ideogram_manager/__init__.py and ideogram_manager/adapters/__init__.py with import-safe boundaries and no service startup.
- [X] T003 [P] Create tests/conftest.py with isolated private directories, synthetic credentials, deterministic clocks and default denial of live subprocess adapters and outbound network calls while permitting local kernel tests.
- [X] T004 [P] Document prerequisite checks, private workspace setup and the existing nine-test notebook baseline in docs/manager-development.md using quickstart.md.

**Checkpoint** Run the existing notebook suite in the pinned environment without Drive or Colab access.

## Phase 2: Foundational prerequisites

**Goal** Establish durable identity, safe operations and observable work before implementing any story.

- [X] T005 [P] Specify request validation, origin and CSRF checks, replay semantics and redacted error bodies in tests/contracts/test_manager_core.py against contracts/manager.md.
- [X] T006 [P] Specify lease contention, restart, repeated events, sequence gaps and conflicting receipts in tests/contracts/test_journal.py.
- [X] T007 [P] Implement typed profiles, immutable snapshots, canonical plan hashing and validated transitions in ideogram_manager/profiles.py. See [data-model.md](data-model.md) for `Run.run_id`, `Run.profile revision`, `Run.mode`, `Run.destination`, `Run.effective settings`, `Run.notebook and graph hashes`, `Run.plan digest`, `Run.deadline`, `Run.budget`, `Run.shutdown policy`, `Run.state`, `Run.revision`.
- [X] T008 [P] Implement private artifact roots, opaque identifiers, path containment, atomic writes and diagnostic redaction in ideogram_manager/storage.py.
- [X] T009 Create transactional SQLite schema initialization, run leases, ordered event import and receipt reconciliation in ideogram_manager/journal.py. See [data-model.md](data-model.md) for `Event.attempt_id plus sequence`, `Event.run`, `Event.chapter`, `Event.cell or item`, `Event.execution host`, `Event.state`, `Event.elapsed time`, `Event.evidence reference`, `Event.sanitized diagnostic`. See [data-model.md](data-model.md) for `Completion.receipt_id`, `Completion.run`, `Completion.attempt`, `Completion.item or chapter`, `Completion.expected file IDs`, `Completion.digest`, `Completion.verification times`, `Completion.delivery and release observations`.
- [X] T010 Implement a separate restartable worker with durable operation claims, deadlines, heartbeat, cancellation and interrupted-work reconciliation in ideogram_manager/worker.py.
- [X] T011 Implement authenticated loopback FastAPI lifecycle, request idempotency, revision conflicts and safe error responses in ideogram_manager/api.py, keeping external adapters disabled by default.

**Checkpoint** T005–T006 pass with two competing workers and a restart. No command can allocate a session yet.

## Phase 3: User Story 1 - Prove readiness locally (P1, MVP)

**Goal** Prove as much of a real edit as local hardware permits and stage only what is missing. Covers FR-001–004 and FR-015–019.

### Tests for User Story 1

- [X] T012 [P] [US1] Add profile, run creation, action, status and event cursor contract cases to tests/contracts/test_local_runs.py including invalid input and stale revisions.
- [X] T013 [P] [US1] Add ten offline rehearsals, timeout evidence, injected-cell integrity, missing helper, simulated capability limits and a separately marked real local edit to tests/acceptance/test_local_proof.py.
- [X] T014 [P] [US1] Cover two-workflow incremental transfer, alternate locations, corrupt files, interrupted update, unsupported provider and concurrent active readers in tests/contracts/test_inventory.py.

### Implementation for User Story 1

- [X] T015 [P] [US1] Implement shared asset publication, run snapshots, reader locks, verified latest-version replacement and stale readiness invalidation in ideogram_manager/inventory.py. See [data-model.md](data-model.md) for `Asset.asset_id`, `Asset.logical role`, `Asset.provider identity`, `Asset.current revision`, `Asset.Drive object ID`, `Asset.size`, `Asset.SHA-256`, `Asset.location`, `Asset.last verification`, `Asset.active readers`. See [data-model.md](data-model.md) for `Run asset.run_id`, `Run asset.role`, `Run asset.logical name`, `Run asset.pinned asset revision`, `Run asset.approved source`, `Run asset.expected size and digest`, `Run asset.persistence class`, `Run asset.resolved path`, `Run asset.disposition`.
- [X] T016 [P] [US1] Extend tools/build_ideogram.py and regenerate notebooks/ideogram.ipynb with chapter environments, stable IDs, post-injection derivation, explicit pending checks and a local proof selector preserving hosted execution guards.
- [X] T017 [P] [US1] Implement exact-revision acquisition, local hf availability, access and license checks, protected optional Civitai support and bounded staging in ideogram_manager/adapters/providers.py.
- [X] T018 [P] [US1] Implement approved root discovery, capacity checks, unique upload staging, digest readback and non-destructive incremental transfers in ideogram_manager/adapters/rclone.py.
- [X] T019 [US1] Integrate the inventory and adapters in ideogram_manager/staging.py to verify every required notebook, dependency, model, node, workflow, input and reference, record planned downloads and publish the verified manifest last.
- [X] T020 [US1] Extend tools/prepare_notebook.py and ideogram_manager/notebook.py to validate the injected copy, execute once via nbclient, persist private partial notebooks and report chapter progress, failures and timeouts.
- [X] T021 [US1] Implement local ComfyUI graph, dependency, device and loader checks plus representative generation and independent image reopening in ideogram_manager/adapters/comfyui.py. Record measured hardware limitations separately from software failures.
- [X] T022 [US1] Implement Validate, Dry Run and Prepare orchestration in ideogram_manager/local.py, register actions in ideogram_manager/worker.py and expose creation, status and event routes in ideogram_manager/api.py.
- [X] T023 [US1] Build the readiness view in ideogram_manager/ui/readiness.html with run history, settings, active chapter, elapsed time, pending downloads, deferred checks and corrective actions.

**Independent test · SC-001** Run T012–T014. Require zero paid calls, unchanged originals, exactly two transfers in the changed-file trial and none on repetition. Use the local hardware trial to verify one reopened image or document the exact hardware deferrals. Fixtures alone cannot certify hardware.

## Phase 4: User Story 2 - Authorize a preview and batch on Colab (P1)

**Goal** Authorize, execute and release a bounded recursive batch with independently verified files. Covers FR-005–007, FR-013 and FR-018–023.

### Tests for User Story 2

- [ ] T024 [P] [US2] Add approval, review, cancellation, release and file-list contract cases in tests/contracts/test_controls.py including wrong scope, policy expiry and stale consent.
- [ ] T025 [P] [US2] Exercise CLI parsing, false mounts, wrong accelerators, ambiguous allocation, lost connection, silence timeout, budget limits and targeted release in tests/contracts/test_runtime.py using redacted fixtures.
- [ ] T026 [P] [US2] Simulate late follow-ups, out-of-scope children, duplicate paths, missing provider files, keep-alive and independent Drive readback in tests/acceptance/test_batch.py.

### Implementation for User Story 2

- [ ] T027 [P] [US2] Implement grant creation, scope checks before submission, policy evaluation, cancellation and original-move safeguards in ideogram_manager/approvals.py. See [data-model.md](data-model.md) for `Approval.grant_id`, `Approval.run revision`, `Approval.action`, `Approval.plan digest`, `Approval.actor`, `Approval.policy or explicit decision`, `Approval.count`, `Approval.budget`, `Approval.expiry`, `Approval.revocation`.
- [ ] T028 [P] [US2] Implement session intent, endpoint ownership, allocation, mount, upload, exec, status, usage, logs, download and confirmed targeted stop in ideogram_manager/adapters/colab.py per contracts/runtime.md. See [data-model.md](data-model.md) for `Session.attempt_id`, `Session.run`, `Session.unique CLI name`, `Session.endpoint`, `Session.observed accelerator`, `Session.started time`, `Session.deadline`, `Session.last observation`, `Session.release evidence`.
- [ ] T029 [P] [US2] Implement task identity, recursive child creation, transactional parent settlement, counters and producer closure in ideogram_manager/queue.py. See [data-model.md](data-model.md) for `Item.item_id`, `Item.run`, `Item.parent`, `Item.normalized source and references`, `Item.selection`, `Item.edit`, `Item.variant`, `Item.seed`, `Item.task key`, `Item.state`, `Item.lease`, `Item.prompt ID`.
- [ ] T030 [P] [US2] Implement a closed-file ledger, unique iteration paths, writer registration, version snapshots, root rescans and space-pressure pauses in ideogram_manager/files.py. See [data-model.md](data-model.md) for `File.file_id`, `File.run`, `File.task or chapter`, `File.attempt`, `File.relative path`, `File.revision`, `File.size`, `File.SHA-256`, `File.VM copy`, `File.Drive ID`, `File.local recovery path`, `File.delivery status`.
- [ ] T031 [US2] Implement immediate pre-allocation inventory refresh, runtime GPU computation, model and schema checks and an independent Drive write probe in ideogram_manager/preflight.py.
- [ ] T032 [US2] Implement the ComfyUI resource node adapter in ideogram_manager/adapters/resources.py to resolve moved assets, refresh the run copy’s aliases and verify approved missing downloads before loading.
- [ ] T033 [US2] Implement the reviewed single-namespace runner in ideogram_manager/runtime_runner.py, replacing the hosted hold via tools/build_ideogram.py and notebooks/ideogram.ipynb. Verify runner and package digests, execute chapters, emit remote events and preserve partial evidence without home inference calls.
- [ ] T034 [US2] Implement prompt submission, preview review, approved variant dispatch and follow-up processing in ideogram_manager/batch.py with durable submission intent, budget checks and a final producer barrier.
- [ ] T035 [US2] Implement continuous Drive persistence, independent verification of every closed revision, manifest sealing, recovery-copy retention and pending-delivery status in ideogram_manager/delivery.py.
- [ ] T036 [US2] Enforce separate worker and runner deadlines, recovery reserve, release after reconciliation, keep-alive override and unknown-release alerts in ideogram_manager/lifecycle.py and ideogram_manager/runtime_runner.py.
- [ ] T037 [US2] Wire Execute and batch controls in ideogram_manager/worker.py and ideogram_manager/api.py. Display grant scope, remote evidence, file delivery and release separately in ideogram_manager/ui/batch.html. Keep paid execution disabled until recovery acceptance.

**Independent test · SC-002 and SC-007** Run T024–T026 against simulated sessions. Prove separate preview and batch approval, two initial and two late tasks, zero downloads for fully staged assets, all revisions readable after release and no unrelated stop. Live proof follows US3.

## Phase 5: User Story 3 - Recover without repeating verified work (P1)

**Goal** Recover from lost acknowledgements, failed Drive writes and worker or runtime restarts. Covers FR-004, FR-007–008 and FR-021–023.

### Tests for User Story 3

- [X] T038 [P] [US3] Specify Resume rejection and reconciliation for stale evidence, ambiguous prompts, restarted kernels and duplicate callbacks in tests/contracts/test_resume.py.
- [ ] T039 [P] [US3] Simulate seven completed items out of twenty, two failed Drive writes out of three, local failure, budget expiry and delayed re-upload in tests/acceptance/test_recovery.py.

### Implementation for User Story 3

- [ ] T040 [P] [US3] Implement session rediscovery, prompt-history comparison, approval refresh, receipt reconciliation and transient state reconstruction in ideogram_manager/resume.py. Hold unknown jobs before resubmission.
- [ ] T041 [P] [US3] Implement CLI recovery of the inventory and only unverified files, independent local verification, durable retries and unrecovered-file alerts in ideogram_manager/recovery.py.
- [ ] T042 [US3] Integrate fallback before release in ideogram_manager/lifecycle.py and resume the local delivery queue after restart in ideogram_manager/worker.py without GPU allocation.
- [ ] T043 [US3] Expose Resume and reconciliation results in ideogram_manager/api.py and ideogram_manager/ui/recovery.html including exact pending destinations, verified counts and safe review actions.
- [ ] T044 [US3] Add the opt-in isolated Drive and hosted acceptance harness in tests/acceptance/test_hosted.py. Gate real execution on passing offline targeting and recovery checks plus explicit per-run grants. Follow specs/001-prepare-ideogram-runs/quickstart.md for the authorized preview, batch and post-release readback.

**Independent test · SC-003 and SC-007** Replay T038–T039 from saved evidence. Require thirteen new submissions, exactly two local recoveries and no paid retry. Record hosted acceptance separately as pending until explicitly authorized.

## Phase 6: User Story 4 - Prepare upcoming images on Spark (P2)

**Goal** Overlap verified Spark vision work with RTX 5090 generation. Covers FR-009–010 and FR-014.

### Tests for User Story 4

- [X] T045 [P] [US4] Specify independent vision and encoder discovery, stale observations, private routing and disconnect behavior in tests/contracts/test_devices.py.
- [ ] T046 [P] [US4] Cover six images, limits one and three, invalid bounds, held jobs, memory fallback and restart accounting in tests/acceptance/test_overlap.py.

### Implementation for User Story 4

- [X] T047 [P] [US4] Implement private service capability checks, observed model validation and capacity reporting in ideogram_manager/adapters/spark.py. See [data-model.md](data-model.md) for `Device.device_id`, `Device.private alias`, `Device.role`, `Device.observed hardware`, `Device.model revisions`, `Device.available memory`, `Device.auth status`, `Device.last check`.
- [ ] T048 [P] [US4] Implement versioned visual-plan and encoding records, confidence and disagreement holds and operator corrections in ideogram_manager/preparation.py. See [data-model.md](data-model.md) for `Preparation.record_id`, `Preparation.type`, `Preparation.dependency digest`, `Preparation.producing device`, `Preparation.confidence`, `Preparation.artifact hashes`, `Preparation.compatibility verdict`.
- [ ] T049 [US4] Implement bounded reservations, default three, restart reconciliation, serial fallback and sampling-graph encoding in ideogram_manager/lookahead.py following [data-model.md](data-model.md#transitions) lookahead transitions. Keep segmentation and decoding on the generation host.
- [ ] T050 [US4] Integrate Home Distributed in ideogram_manager/worker.py and ideogram_manager/ui/devices.html with review decisions, observed placement, resource use and pause reasons.
- [ ] T051 [US4] Add matched sequential and overlapping trial reports in tools/benchmark_home.py with per-stage timing, idle time, transfer, peak memory, cold and warm results, failures and output review.

**Independent test · SC-004 and SC-006** Run T045–T046 with fake clocks. On available hardware record three matched trials per mode and confirm image two starts preparation before image one finishes. Require an independent operator to resolve a hold without developer help.

## Phase 7: User Story 5 - Reuse verified preparation for variants (P3)

**Goal** Reuse compatible work across runs and disconnected destinations. Covers FR-011–013.

### Tests for User Story 5

- [X] T052 [P] [US5] Specify manifest, receipt and artifact compatibility failures in tests/contracts/test_precomputed.py including incomplete packages, corrupted bytes and wrong encoder revisions.
- [ ] T053 [P] [US5] Exercise independent seed, caption, source, planner and encoder changes plus damaged records and numerical rejection in tests/acceptance/test_reuse.py.

### Implementation for User Story 5

- [ ] T054 [P] [US5] Implement separate dependency keys and verified cache lookup in ideogram_manager/cache.py using [data-model.md](data-model.md#identity-and-invalidation) for Preparation.dependency digest and Preparation.artifact hashes.
- [X] T055 [P] [US5] Implement tensor metadata, finite-value and elementwise comparisons plus fixed-seed review evidence in ideogram_manager/compatibility.py following research.md and [data-model.md](data-model.md) for Preparation.compatibility verdict.
- [X] T056 [US5] Export and validate sealed precomputed packages in ideogram_manager/packages.py, rejecting missing receipts and incompatible destination capabilities before sampling.
- [ ] T057 [US5] Wire approved reuse into ideogram_manager/lookahead.py and ideogram_manager/runtime_runner.py with fresh in-graph encoding when advance reuse is disabled. Display reasons in ideogram_manager/ui/devices.html.

**Independent test · SC-005** Run T052–T053 with stored tensors and home services disconnected. Verify all five invalidation outcomes and zero acceptance of corrupted artifacts. Require numerical and visual proof on the target workflow before enabling advance encoding.

## Phase 8: Polish and cross-cutting concerns

- [ ] T058 [P] Add cross-story privacy and redaction checks for profiles, notebooks, logs, reports and provider failures in tests/contracts/test_privacy.py using synthetic canaries.
- [ ] T059 [P] Document operator setup, anticipated charges, recovery, troubleshooting and independent release confirmation in README.md and docs/manager-operations.md.
- [ ] T060 Run the shared baseline and full offline matrix from specs/001-prepare-ideogram-runs/quickstart.md. Record sanitized results, skipped hardware checks and separate live evidence status in specs/001-prepare-ideogram-runs/acceptance.md.

**Checkpoint** Every claim has evidence for its environment. No private run artifacts enter Git.

## Dependencies and execution order

~~~text
Setup → Foundations → US1 → US2 → US3 → controlled hosted acceptance
                         ↘ US4 → US5 (also requires US2 runner)
US3 + US5 → final cross-story checks
~~~

Prioritize P1 through recovery. US4 can use the local adapter independently after US1 if integration edits are serialized. US5 needs US4 records and the US2 runner. T044 creates the harness and documents authorization status. A pending live trial does not prevent offline development. Never infer production acceptance from fixtures.

## Parallel examples

Each row lists independent writes within a phase. Start each group only after its prior groups finish. Execute unlisted tasks in ID order as integration barriers. Write the tests first, confirm they detect missing behavior, then rerun after integration.

| Phase | Parallel test or setup group | Parallel implementation group |
| --- | --- | --- |
| Setup | T002–T004 after T001 | — |
| Foundations | T005–T006 | T007–T008 |
| US1 | T012–T014 | T015–T018 |
| US2 | T024–T026 | T027–T030 |
| US3 | T038–T039 | T040–T041 |
| US4 | T045–T046 | T047–T048 |
| US5 | T052–T053 | T054–T055 |
| Polish | T058–T059 | — |

## Implementation strategy

Deliver T001–T023 first as the local MVP. Demonstrate a private prepared notebook, honest hardware deferrals and verified incremental staging without allocating Colab. Add US2 and US3 behind the paid execution gate, then demonstrate hosted acceptance under a specific grant. Introduce Spark overlap before cache reuse. Assign independent file groups separately and use one integration owner for shared worker, API and notebook edits.

## Phase 9: Incremental integration safeguards

**Goal** Close three confirmed findings and verify deadline behavior separately. Write failing tests first. The inventory, workflow and recovery tracks can collect evidence independently. Integrate in dependency order and record independent acceptance before closing the amendment.

- [X] T061 [US1] [Owner: inventory] Add regression cases for shared Drive aliases, active readers, replacement waits, stale run assets, and invalidation in `tests/contracts/test_inventory.py` with restart and reverse-order cases. The cases must prove that an alias cannot bypass `Asset.active readers` or `Run asset.pinned asset revision` in `data-model.md`.
- [X] T062 [US1] [Owner: workflow] Add regression cases for selected-source versus graph-bound-photo identity, changed fingerprints, moved paths, and pre-generation holds in `tests/acceptance/test_comfyui.py` and `tests/acceptance/test_manager_flow.py`. Cite the `Run asset` and `File` identities in `data-model.md`.
- [X] T063 [US3] [Owner: recovery] Add malformed history and receipt cases with missing item, job, prompt, receipt, identity, and file fields in `tests/contracts/test_resume.py`. Each case must require a held, non-dispatchable result and no raw exception.
- [X] T064 [US1] [Owner: inventory] Implement alias resolution through active-reader locks, immutable run-asset identity, atomic replacement, and dependent preparation invalidation in `ideogram_manager/inventory.py`, `ideogram_manager/adapters/rclone.py`, and `ideogram_manager/staging.py`. Cite `Asset.active readers`, `Asset.current revision`, `Run asset.pinned asset revision`, and `Run asset.disposition` in `data-model.md`. Depends on T061.
- [X] T065 [US1] [Owner: workflow] Implement selected-source and graph-input binding checks before planning and generation in `ideogram_manager/adapters/comfyui.py`, `ideogram_manager/local.py`, and the notebook proof receipt. Hold mismatches with sanitized corrective evidence and never mark the output verified. Cite `Run asset.resolved path`, `Run asset.expected size and digest`, `File.relative path`, and `File.SHA-256` in `data-model.md`. Depends on T062 and T064.
- [X] T066 [US3] [Owner: recovery] Validate history and receipt schemas before indexing in `ideogram_manager/resume.py` and `ideogram_manager/journal.py`. Convert malformed rows to held reconciliation evidence with a stable reason, keep dispatch lists empty, and preserve the existing identity and digest checks. Cite `Event.attempt_id plus sequence`, `Completion.receipt_id`, `Completion.expected file IDs`, and `Completion.digest` in `data-model.md`. Depends on T063.
- [X] T067 [US1] [Owner: independent reviewer] Run the amendment acceptance matrix from synthetic offline evidence. Prove alias-lock preservation, source/graph mismatch blocking, malformed-resume holds, unchanged originals, and no paid or live calls. Record unresolved budget, Spark provenance, uncertain delivery, cross-device receipt, and live-trial questions as validation-only in `specs/001-prepare-ideogram-runs/acceptance.md`. Depends on T064–T066 and the offline baseline from T060. Full hosted acceptance remains separate.

- [X] T068 [US1] Surface stale readiness without changing historical results in ideogram_manager/api.py and ideogram_manager/ui/readiness.html. Verify invalidated and missing evidence in tests/contracts/test_local_runs.py (R1).

- [X] T069 [P] [US2] Check session expiration boundaries, repeated elapsed observations and restart with fake clocks in tests/contracts/test_controls.py, tests/contracts/test_runtime.py and tests/contracts/test_resume.py (R2).
