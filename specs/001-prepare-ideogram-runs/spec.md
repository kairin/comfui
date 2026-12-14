# Feature Specification: Prepare and run Ideogram batches across home devices and Colab

**Created** 2026-12-14 · **Status** Draft  
**Input** An operator wants to review work locally, keep generation moving while the next images are prepared, and pay for hosted execution only by choice.

## Clarifications

### Session 2026-12-14

- Q: What must happen before spending money through the Colab CLI? → A: Run the implementation locally to test its behavior and use local rclone to stage and verify as much as possible in Google Drive, recording any provider files still to fetch.
- Q: How far must local verification go before paid execution? → A: Generate and verify a complete image locally whenever hardware permits. Otherwise identify every remaining GPU-dependent check and the hardware limitation.
- Q: How should rclone handle files already in Google Drive? → A: Reuse a shared verified inventory across runs and workflows, transfer only missing or changed required files and preserve unrelated files.
- Q: Which versions of models, encoders and custom nodes should Google Drive retain? → A: Replace older versions with the latest version. Keep only one current version of each managed dependency in the shared inventory.
- Q: Where should missing provider files go before paid execution? → A: Require the Hugging Face CLI locally. Download missing files directly into Google Drive, including Civitai files if API-key support is implemented.
- Q: How should an executing node obtain its files? → A: Prefer existing Google Drive files, update folder mappings to their verified locations and allow an authorized paid Colab run to download missing files into the configured destinations.
- Q: What should the manager verify around a paid Colab session? → A: Prefer verification of assets already on Google Drive, confirm photos and ComfyUI results persist there before normal shutdown, and use the Colab CLI throughout the session.
- Q: What happens if Google Drive output verification fails after generation? → A: Download the unverified outputs to the local computer, verify them and then terminate the assigned runtime.
- Q: When should a paid Colab batch terminate? → A: Automatically process the full approved task, including follow-up work, save every workflow-created file to Google Drive and terminate after verification by default. Allow an explicit interactive keep-alive within budget.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Prove readiness locally (Priority: P1)

I want to find missing files, incompatible models and ambiguous selections before paying for a Colab runtime. I want evidence that the implementation runs locally.

**Why this priority** Every execution destination depends on a trustworthy preparation result.

**Independent Test** Use a small sample job and a private test storage destination with no hosted runtime.

**Acceptance Scenarios**

1. **Given** a valid profile, **when** I validate and dry-run twice, **then** I see equivalent plans, distinct run histories and no changes to shared files or the original notebook.
2. **Given** a model with no verified source or an invalid workflow connection, **when** I prepare, **then** the failed chapter identifies the item and corrective action and launch stays disabled.
3. **Given** valid inputs, **when** I prepare, **then** I can inspect verified staged files, pending live checks and the proposed cost limits before deciding to proceed.
4. **Given** a structurally valid notebook with a failing local step, **when** I rehearse it, **then** I see the failure and paid launch is blocked.
5. **Given** verified weights and encoders but a missing workflow helper on Google Drive, **when** I prepare, **then** the manager identifies the helper and blocks paid launch until the required local helper passes verification.
6. **Given** capable local hardware, **when** I prepare the selected workflow, **then** it generates a real image that I can reopen and verify. A failed generation blocks paid launch.
7. **Given** insufficient local GPU capacity, **when** I prepare, **then** all feasible steps run and I can see which checks remain pending and why before authorizing Colab.
8. **Given** a second workflow using an existing encoder, a changed helper and a missing input, **when** I prepare it, **then** the encoder is verified in place, only the helper and input are uploaded, and unrelated Drive files remain untouched.
9. **Given** an updated encoder, **when** its replacement passes verification, **then** only the new version remains in the shared inventory. A run prepared with the old version cannot launch or resume until revalidated.
10. **Given** one missing provider file and one verified Drive copy, **when** I prepare, **then** only the missing file is fetched into Drive, both are verified and no Colab runtime starts.

11. **Given** two asset names sharing identical bytes at one Drive location, **when** one run is reading either name, **then** a replacement through the other name is blocked. After release, replacement invalidates every run relying on the old content, including after restart.
12. **Given** selected source and reference photos, **when** a workflow points to another file, swaps two inputs or loads changed bytes under the same name, **then** preparation stops before generation and reports which selection needs correction.

### User Story 2 - Authorize a preview and batch on Colab (Priority: P1)

I want to preview one edit and decide whether to spend the remaining budget on variants.

**Why this priority** One verified edit proves the full path before scaling a batch.

**Independent Test** Use a prepared sample with the home devices disconnected. Rehearse refusals offline and verify the successful path separately on an authorized runtime.

**Acceptance Scenarios**

1. **Given** missing launch consent, **when** I request execution, **then** no paid session starts. **Given** an authorized session with the wrong GPU or inaccessible storage, **when** verification fails, **then** generation stays blocked and I see the session disposition.
2. **Given** an approved preview, **when** it finishes, **then** I can reopen it from persistent storage and no additional variant starts without matching batch permission.
3. **Given** a changed reference or exhausted budget, **when** the next item is due, **then** processing stops and the manager explains which approval or limit prevents continuation.
4. **Given** an approved batch, **when** it finishes, **then** the report reconciles expected and verified outputs and confirms release or flags an unresolved session.
5. **Given** a verified encoder in a different approved Drive folder, **when** the node runs, **then** it updates the recorded location and active workflow mapping without moving or downloading the file.
6. **Given** a missing model and supporting file with distinct configured destinations, **when** the node runs in an authorized session, **then** each is fetched to its assigned folder and verified before use. Repeating the node reuses both.
7. **Given** an interrupted download or an unexpected revision, **when** verification fails, **then** the node identifies the affected file, records no successful copy and blocks dependent generation.
8. **Given** a fully staged run, **when** I authorize launch, **then** the local and hosted checks identify the same Drive files and no provider download occurs.
9. **Given** a local directory named like a Drive mount, **when** the runtime cannot confirm the approved Drive destination, **then** generation stays blocked.
10. **Given** a completed batch, **when** the manager verifies the saved results and stops the assigned session, **then** I can reopen all photos and ComfyUI outputs from Drive with that session gone.
11. **Given** three generated images with only one verified on Drive, **when** Drive verification fails for the other two, **then** the manager downloads only those two, reopens and verifies them locally before stopping the session, and reports which files still need Drive delivery.
12. **Given** an approved batch where the last initial item creates two follow-up tasks, **when** the initial queue empties, **then** both follow-ups finish automatically before final verification and shutdown. Every intermediate and final file remains readable from Drive afterward.
13. **Given** an explicit interactive keep-alive, **when** the batch finishes, **then** persistence checks still run and the session stays available only until operator release or the approved limit.

### User Story 3 - Recover without repeating verified work (Priority: P1)

I want to resume an interrupted run without losing selections, duplicating outputs or paying twice for completed edits.

**Why this priority** A disconnected manager can lose sight of work that is still running.

**Independent Test** Restart the manager and worker using saved evidence for a twenty-item run.

**Acceptance Scenarios**

1. **Given** seven verified outputs and thirteen unstarted items, **when** I resume with compatible settings and valid consent, **then** only the thirteen remaining items run.
2. **Given** a missing output, conflicting completion reports or an unknown active job, **when** I resume, **then** the affected item is held until reconciled and no duplicate is submitted.
3. **Given** a timed-out chapter, **when** I inspect history, **then** partial results, the last confirmed step and a recovery action remain available after restart.

### User Story 4 - Prepare upcoming images on Spark (Priority: P2)

I want Spark to understand photographs and references while the RTX 5090 generates the current image. I want to see where each task actually ran.

**Why this priority** The existing single-image workflow provides a comparison for distributed work.

**Independent Test** Run six ordered images with a private home service, first sequentially and then with advance preparation enabled. Repeat with the service disconnected.

**Acceptance Scenarios**

1. **Given** only text encoding is verified on Spark, **when** I select Spark for visual understanding, **then** the manager identifies the missing capability before transmitting images.
2. **Given** both capabilities and sufficient capacity, **when** image one is sampling, **then** later images can undergo visual planning with at most three future items in progress or ready by default.
3. **Given** conflicting plans or low confidence, **when** the affected image reaches review, **then** I can inspect the reason, approve a correction or cancel. It cannot enter generation while held.
4. **Given** insufficient memory for overlap, **when** both stages can run separately, **then** they run sequentially with a recorded reason. A lost device pauses dependent work without rerouting.

### User Story 5 - Reuse verified preparation for variants (Priority: P3)

I want to reuse compatible captions and encoded text across runs and carry prepared work to Colab without a live connection home.

**Why this priority** Reuse requires evidence that the destination interprets prepared text correctly.

**Independent Test** Compare a workflow using fresh preparation with one using saved preparation, varying one dependency at a time.

**Acceptance Scenarios**

1. **Given** unchanged preparation inputs, **when** only sampling steps or sampling seed change, **then** compatible plans and encoded text are reused while generation approval is rechecked.
2. **Given** a corrected caption, **when** I prepare again, **then** visual analysis remains available and text encoding repeats. A changed source repeats visual analysis.
3. **Given** an incompatible encoder or damaged transfer, **when** the destination checks the package, **then** it rejects affected work before sampling and identifies what must be rebuilt.

### Edge Cases

- If replacement fails verification, keep the previous verified copy and block preparation requiring the update. Never switch versions mid-run.

- Reject empty selections, duplicate item identities and invalid lookahead limits before scheduling.
- If storage fills during transfer, keep originals intact and mark the incomplete copy unusable.
- If cancellation races with a late result, preserve the result for reconciliation without restarting the run.
- If local progress stops arriving, display the last confirmed remote event and mark current status unknown.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** The operator MUST be able to select Validate, Dry Run, Prepare, Execute or Resume independently of destination. Validate checks structure and settings. Dry Run exercises local chapters with fixtures and no shared writes. Prepare runs the applicable implementation locally, checks results against expected outcomes and stages the required files. Only authorized Execute or Resume may allocate paid resources.
- **FR-002** Each run MUST use a private copy of one maintained notebook, record effective settings before deriving dependent choices and preserve the original. Each chapter MUST identify its environment, action, verification result and any skipped checks.
- **FR-003** Preparation MUST verify dependency versions, required model identities and access, workflow connections, available space, source and reference integrity, selection and staged copies. Unknown dependencies and missing files needed for local tests MUST block readiness. A known provider file missing only from the destination may be listed for retrieval under FR-018. Prepare MUST run the complete selected workflow through generation and output verification for at least one representative image whenever local hardware permits. Only a demonstrated hardware limitation may defer GPU-dependent steps. Record the limitation and each deferred check as pending. A software error, unknown failure or simulated result MUST NOT qualify as a hardware exemption. Colab-specific checks remain pending until verified there.
- **FR-004** The local view MUST show queued and active jobs, assigned and observed devices, chapter, item, elapsed time, last confirmed event, errors, partial evidence and recovery action. Unexpected errors and timeouts MUST stop dependent steps. Remote progress MUST come from remote evidence.
- **FR-005** Before the Colab CLI can start or resume paid work, the manager MUST verify passing results for every locally feasible step, a visible account of any hardware deferrals and a current staging report distinguishing verified files from planned downloads under FR-018. Show outstanding downloads and expected sizes before authorization. Failed local checks, stale reports and unresolved files without a verified source MUST block launch. Paid launch MUST also require explicit permission for the named destination and session budget. Generation permission MUST cover inputs, references, selections, workflow, model revisions, settings, seed and output count. Preview and batch permissions MUST be distinct. A recorded policy may approve only work within its exact scope.
- **FR-006** Before sampling, the destination MUST verify actual accelerator computation, free space, persistent storage, loaded models, workflow compatibility and required prepared files. A failed check MUST prevent submission.
- **FR-007** For Colab, every workflow-created file MUST be saved to Google Drive as it becomes available, including intermediate images, masks, previews, edited photos, final ComfyUI outputs, metadata, checkpoints, sanitized logs, reports and recovery records. Track files across all workflow output folders and prevent later iterations from overwriting earlier results. Independently reopen every file on Drive and verify its run, item and variant where applicable, size and content fingerprint before counting Drive delivery complete. Confirm the run report and recovery records are readable on Drive before normal shutdown. A runtime-only copy or pending upload cannot establish completion. Reports MUST record failures, usage, outstanding work and release status. Enforce configured shutdown on completion, cancellation, failure or budget stop and surface unconfirmed release.
- **FR-008** Resume MUST reconcile active work, approvals, chapter evidence and persistent outputs, rebuild temporary state and retry only confirmed outstanding work. Cancellation MUST revoke pending submissions. Moving originals MUST require separate permission for exact files and verified destinations.
- **FR-009** Home Distributed MUST verify the selected private devices, available capacity and loaded models separately for visual planning and text encoding. Keep segmentation, reference processing, sampling, decoding and compositing on the generation device initially. Never silently substitute another device or expose a public service.
- **FR-010** Count all future items being prepared or ready against a configurable limit from one to a published maximum, default three. Release a slot on consumption, hold or cancellation. Held items MUST remain visible and require resolution before sampling. Record actual timing and reasons for serial execution.
- **FR-011** Visual plans and encoded text MUST have independent reuse decisions. Match every relevant source, reference, model revision, preparation software version, template, setting, planning seed and workflow dependency for plans. Match exact caption, encoder revision, settings and destination compatibility for encoded text. Missing or corrupt evidence MUST prevent reuse.
- **FR-012** Initially encode within the generation workflow. Enable advance encoding or imported encoded text only after comparison with fresh encoding passes a documented numerical tolerance and an end-to-end edit review for that workflow. A failed comparison MUST disable that optimization and remain visible.
- **FR-013** Colab MUST consume a complete package without contacting home services. Verify the inventory, sizes, content fingerprints and completion record before use. Exclude credentials, private images and access links from shared diagnostics and published materials.
- **FR-014** Operators MUST be able to compare sequential and overlapping runs on named devices using identical inputs, recording first-use and repeat timings, memory use, transfer time, idle time, failures and output review results.
- **FR-015** Colab preparation MUST use a shared verified inventory across runs and workflows in the approved private Google Drive destination. Local rclone MUST transfer only missing or changed local files and verify every staged file at the destination by size and content fingerprint, including reused files. Cover the configured notebook, workflows, model weights, encoders, supporting models, custom nodes, scripts, dependency files, configurations, inputs, references and any other required run artifacts. Exclude credentials. Staging MUST leave unrelated files untouched, including files absent from the local collection. Report incomplete transfers by file and allow retry without resending verified files.
- **FR-016** When staging an updated model, encoder or custom node, replace the older managed copy with the latest verified version from the configured source. Do not archive superseded copies in the shared inventory. Preserve historical run records and output files. Mark affected preparation evidence stale and require fresh local checks, staging verification and matching approval before launch or resume. Never silently substitute a new version for one recorded in a run.
- **FR-017** Local preparation MUST check that the Hugging Face CLI is installed and report a missing installation before paid launch. Check the shared inventory before downloading. For missing Hugging Face files, and Civitai files if API-key access is implemented, prefer the approved Google Drive location directly before paid execution. Verify the expected revision, size and content fingerprint before marking files ready. If required access or provider support is unavailable, identify the blocked file and stop preparation without exposing credentials. A paid session MUST NOT be started solely to download files. Local tests may read staged files as needed.
- **FR-018** Before each dependent load, the ComfyUI node MUST check the inventory and approved search folders for the exact required file, including files moved since preparation. Verify identity by revision, size and fingerprint, never by filename alone. Reuse a matching copy in place and refresh the inventory and active run’s folder mappings without editing the original workflow. If no match exists, an already authorized Colab session MAY fetch the exact file from its approved source within the session budget. This includes planned downloads and files lost after staging. Verify and record the result before use. Block dependent work on unavailable access, insufficient space, budget exhaustion or failed verification.
- **FR-019** Allow different approved destinations per file or resource type, including shared Drive folders and temporary runtime folders. Default to persistent Drive storage. Record the actual location and persistence of each file. Never report temporary files as available on Drive. Recheck them after runtime replacement. Temporary locations for downloaded resources or working copies do not exempt workflow-created files from FR-007.
- **FR-020** Immediately before paid allocation, recheck the approved Drive inventory against the run, including source and reference photos. Report verified, missing and mismatched files. Default to verification only when fully staged. Preserve the download exceptions in FR-018. Before generation, confirm the runtime sees the same Drive destination, can read the expected inputs and can write to the results folder. Verify a unique test write independently from outside the runtime. A matching path alone is insufficient.
- **FR-021** Use the Colab CLI as the primary control for session discovery, authorized allocation, Drive mounting, execution, progress and usage checks, reconnection and targeted shutdown. Associate each run with its session identity. Confirm release from fresh session information. A disconnected client or an unavailable status check MUST NOT count as release. Never stop unrelated sessions.
- **FR-022** If Drive verification fails after generation, use the Colab CLI to download each unverified workflow file from the assigned session to a private local run folder. Reopen each local file and verify its identity, size and content fingerprint against the run inventory. Save the report and recovery records locally. Once all files are verified on Drive or locally, apply the shutdown policy in FR-023. Mark local recoveries as “Recovered locally — Drive delivery pending” and automatically retry Drive delivery from the local computer when access returns. Retain verified local copies until remote verification succeeds. Never regenerate recovered work merely to retry delivery. If local verification also fails, flag the affected files as unrecovered and enforce the approved budget limit.
- **FR-023** Automatically process approved items and their follow-up tasks until the task is complete. Stay within approved scope, output count and budget. Hold out-of-scope work for review. A temporarily empty queue while work can still produce follow-ups MUST NOT trigger shutdown. After all approved work settles, reconcile the full file inventory and apply FR-007 and FR-022. By default stop only the assigned runtime via the Colab CLI and confirm release. An explicit interactive keep-alive may defer normal shutdown until manual release or the approved limit. It never overrides cancellation or budget limits. Report incomplete work separately from release status.

- **FR-024** Shared Drive aliases MUST resolve through the active-reader and
  invalidation rules before a moved asset is reused. A matching alias or path
  alone MUST NOT bypass reader locks, stale preparation invalidation, or the
  run's pinned asset identity. A replacement MUST wait for active readers and
  MUST leave the affected run unable to resume until it is revalidated. Display stale status without rewriting historical evidence.
- **FR-025** A selected source and the image actually supplied to a workflow
  MUST be the same verified item. Apply this check independently to every source and reference. Before planning, masking, encoding, or
  generation, record and compare the source item identity, content fingerprint,
  resolved path, and graph input binding. A graph that selects a different
  photo MUST be held with a corrective reason and MUST NOT produce a verified
  result.
- **FR-026** Resume reconciliation MUST classify malformed history and receipt
  records as held evidence. Missing item, job, prompt, receipt, identity, or
  file fields MUST return a non-dispatchable hold with a reason. Reconciliation
  MUST never raise a raw key or type error and MUST never mark such work
  verified.

### Key Entities *(include if feature involves data)*

- **Shared verified inventory** — reusable files in the approved Drive destination, their current versions, locations, sizes, content fingerprints and last verification results.
- **Run inventory** — a snapshot of the versions required for this run, including approved sources, intended and resolved locations, persistence and pending downloads, with each file’s role, expected size and fingerprint, destination, verification result and whether it was reused or transferred.
- **Run and profile** — one execution history with effective settings, destination, assigned capabilities, limits and approvals.
- **Work item** — a source, references, selected edit and requested variants with independent progress.
- **Preparation record** — a reviewable visual plan or encoded caption with dependencies, verification and reuse decision.
- **Approval** — permission for a specific launch, preview, batch or original-file move with explicit limits.
- **Generated file** — run, producing task, relative path, revision, size, fingerprint, verified Drive location or local recovery location and delivery status.
- **Completion record** — evidence connecting a chapter or output to the run, item, device, times and verified persistent files. For Colab include session identity, verified Drive or local locations, verification times and separate output and release statuses.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** Across ten local rehearsals, zero paid sessions start and every deliberately missing dependency is identified before launch. Inject a local execution error, a missing helper and a corrupted staged input in separate trials. All three MUST prevent paid startup. After repair, every required local file must match the inventory before launch becomes available. Include one capable host trial with a verified image and one capacity-limited trial with every deferred check identified and zero deferred checks marked passed. Restaging an unchanged package transfers zero files. Across two workflows sharing files, one changed and one missing required file result in exactly two file uploads and zero unrelated modifications or deletions. After a successful upgrade, exactly one version remains available for that dependency and zero affected runs can restart on stale evidence. Repeating preparation against a fully verified inventory triggers zero provider downloads.
- **SC-002** One real hosted edit and an approved multi-item batch produce all expected readable outputs with home devices offline. No unapproved variants run in any refusal scenario. With one relocated file and two missing files assigned to different folders, exactly two downloads occur on first use and zero on repeat in the same session. No failed transfer reaches generation. In a fully staged trial, zero provider files are downloaded. In the normal delivery trial after confirmed release, an independent reader can reopen 100% of expected photos and outputs from Drive. A false mount or temporary-only result yields zero successful completions. No unrelated session is stopped. In the three-image fallback trial, exactly two local downloads verify before release and both remain readable after release. Neither is reported as delivered to Drive.
- **SC-003** An interrupted twenty-item batch finishes with twenty distinct verified results, exactly thirteen new submissions after seven verified completions and zero changes to originals.
- **SC-004** In a six-image trial with adequate capacity, preparation of image two starts before generation of image one ends. Future work never exceeds the selected limit in trials at one and three.
- **SC-005** All five changes tested independently (sampling seed, caption, source, planner revision and encoder revision) trigger only the required preparation work. Zero damaged or incompatible records are accepted.
- **SC-006** An independent operator can identify a held item, explain its cause and resume or cancel without developer help. A reviewer can compare total elapsed time and generation idle time across three matched trials per mode before accepting a performance claim.
- **SC-007** In a trial with two initial tasks and two approved follow-ups, all four finish without manual intervention. No early termination occurs. The default run releases its session automatically and every inventoried file remains readable on Drive. In a second trial with Drive interrupted, all locally recovered files reach Drive after access returns without another GPU allocation.

- **SC-008** Replacing either alias during an active read causes zero writes. After release and replacement, zero stale runs display ready. A mismatched input produces zero prompt submissions. A correctly bound input retains matching proof and staging evidence.
- **SC-009** At the approved session deadline or later, reject new generation work. Restart and resume cannot extend that deadline. Multiple observations of elapsed session time do not accumulate as separate charges.

## Assumptions

- P1 establishes local preparation, controlled hosted execution and recovery. P2 adds home overlap. P3 adds verified reuse across destinations. Each can be demonstrated separately using saved examples.
- The initial destinations are local preparation, Home Distributed with DGX Spark and RTX 5090, and Colab with precomputed inputs. Automatic placement, other cloud providers, live Colab calls home and moving segmentation or depth work are deferred.
- The operator supplies approved private connections, storage, model access and budget. Hardware availability, numerical equivalence and speed gains remain unproven until measured. Planning must define the supported lookahead ceiling and comparison tolerance before trials.
- Archived notebooks and the unreviewed G64 bundle are excluded as execution sources. Offline tests cannot establish live hardware acceptance.

## Incremental amendment — integration findings

FR-024 through FR-026 extend the existing feature without changing its destination, approval or offline-first scope.

### Amendment scenarios

1. A shared alias changes while a run has an active reader. The alias remains
   locked, the replacement is deferred, and the run is marked stale until a new
   verification succeeds.
2. A workflow graph resolves a different photo than the selected source. The
   chapter stops before planning or generation and identifies both identities.
3. A restart imports a history or receipt row with a missing identity field.
   The item is held for review, no new submission is ready, and the report
   names the malformed record.

Budget limits, Spark provenance binding, uncertain delivery, cross-device
receipts, and live trials remain validation questions covered by the existing
approval, recovery, Home Distributed, package, and hosted-acceptance tasks.
