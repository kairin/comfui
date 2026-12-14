# Colab Manager design and implementation plan

**Status — proposed.** The goal is to prepare a job without spending GPU time, watch it from a local browser, and run the same reviewed notebook on a named Colab GPU. A successful local run proves staging and configuration only. See [previous experiments](ideogram-colab-progress.md) for the CPU, T4 and L4 results. A complete Ideogram edit on Colab remains unverified.

## What to port

The [archived 30-cell workbench](../archive/local-2026-12-14/ideogram-colab-277a4a18.ipynb) gives the chapter sequence. It imports helpers such as `runlog`. Its runtime paths, browser controls and tunnel defaults need review before unattended use. The [original setup](../notebooks/comfyui_colab.ipynb) is historical.

The later G64 candidate `Ideogram-Colab.ipynb` has SHA-256 `0704f17256fc15d142babae22cb95c00fbc7195ebce0c1a44281d38f3ea1338e`. Its 35-file embedded ZIP contains the [ten weight records](ideogram-models.json) reproduced here. The candidate is outside Git pending review of secret-scan findings in embedded files. Do not execute or republish that bundle as a shortcut. Recover the reviewed helper sources, inspect them individually, pin their revisions and checksums, and rebuild a reproducible bundle. Reject unexpected entries, absolute paths, traversal, symlinks and oversized extraction. Verify the unpacked file list before importing anything.

Build one maintained notebook at `notebooks/ideogram.ipynb`. Preserve the action and verification pairs below. Keep archives immutable as execution inputs. Each run gets a separate generated copy.

| Chapters | Local responsibility | Remote responsibility |
|---|---|---|
| 0–1 | Validate parameters, start redacted log, resolve rclone root and test a private scratch object | Verify actual GPU, CUDA calculation, Drive mount and the same scratch object. Flush pre-mount log |
| 2–3 | Pin ComfyUI, extensions, dependency locks and weight inventory. Stage and verify files | Build the environment on VM disk. Check Python, torch and CUDA compatibility. Resolve model search paths and load each required model |
| 4 | Validate graph references and required node names against a pinned fixture | Start loopback ComfyUI. Check live node schemas, input and output directories and actual loader choices |
| 5 | Hash source and reference files. Reuse only compatible reviewed selections | Scan, rank, persist previews and hold ambiguous choices for review |
| 6–7 | Verify the approved plan and expected artifact list | Submit authorized variants. Reopen and verify each persisted image and report. Leave originals untouched by default |
| 8–9 | Reconcile remote receipts with local history | Repeat CUDA check, flush final metrics and record session release |

## Execution and visibility

```mermaid
flowchart TD
  UI[Local browser] <-->|HTTP controls and WebSocket events| API[FastAPI]
  Team[MCP Mailbox] -->|Task ID and status| API
  API <-->|Events and leases| DB[(Local SQLite)]
  API --> Worker[Run worker]
  Worker --> Validate[nbformat validation]
  Validate --> Local[Papermill with nbclient]
  Local --> Copy[rclone copy and verification]
  Copy --> Drive[(Google Drive)]
  Copy --> Prepare[Papermill prepare only]
  Prepare --> CLI[Colab CLI]
  CLI --> GPU[Named GPU session]
  GPU <--> Drive
  Worker -->|Sanitized events| DB
  GPU -->|Progress and result receipts| Drive
```

FastAPI owns the control API. A separate worker process claims jobs through SQLite and survives browser disconnects. Run the service on loopback with authenticated requests, origin checks and per-run access control. Restrict notebook choices to reviewed revisions and parameters to a typed allowlist. Never accept shell fragments, arbitrary Python, arbitrary file paths or caller-selected server URLs.

1. **Validate.** Read with nbformat, validate schema, cell IDs and a single tagged `parameters` cell before dependent code. Recreate the tag during migration because archived metadata was stripped. Reject hidden execution on import and unguarded Colab imports. Compute derived paths after Papermill injection. Record source hash, lock hash, graph hash, profile and input hashes.
2. **Prepare locally.** Run Papermill with its nbclient engine in an isolated working directory. Capture cell start, stream, completion and failure through engine hooks. Stop on errors. Test the model plan with small fixtures before transferring real weights. A dry run makes no Drive changes and allocates no VM.
3. **Stage.** Resolve each exact revision, gate and license before download. Copy verified assets through rclone to a run-specific staging prefix. Confirm bytes and SHA-256 by reading back when the backend lacks a comparable checksum. Publish a manifest last. Readers require a matching completion receipt. Never mirror deletions. Reuse matching objects and quarantine mismatches.
4. **Launch.** Generate a fresh remote copy from the same source using Papermill prepare-only mode. Verify that the only intended change is parameter injection. Check CLI capabilities and authorization, create or reconnect to the recorded session, mount Drive with the CLI and verify the mount in the kernel. Skip browser-only mount code when already mounted. Run the prepared file via `colab exec -s NAME -f FILE.ipynb`. Capture the returned output notebook privately. A GPU request is a preference until the runtime probe passes.
5. **Observe.** Show phase, current cell, elapsed time, transfer bytes, hardware, last heartbeat, sanitized log, review thumbnails and expected versus verified outputs. Local callbacks do not observe a remote kernel. Have remote cells emit structured events and write numbered receipts to Drive. Relay available CLI output and poll receipts when output is buffered. Mark gaps or stale activity explicitly. Show indeterminate progress when totals are unknown.
6. **Finish.** Reconcile every expected output and reopen it through a second read. Write a final report with cold, warm and resumed transfer timings. Release only the session owned by the job, including on cancellation or failure. If release cannot be confirmed, display the session as still potentially billable.

### Profile contract

Example local and remote inputs for the same run. Values are illustrative. Resolve the root alias separately in each environment.

```yaml
run_id: example-001
phase: prepare
workflow: ideogram-person-transfer
drive_root: ideogram
input_set: reviewed-fixture-01
variation_mode: comparison
seed: 42
generate: false
move_originals: false
```

For remote execution change phase to `execute` and set `generate` only when the approval record matches the current plan hash. Bind the approval to source, references, selection, graph, model revisions, seed, output count and session budget. Support automatic progression under a preapproved policy. Hold when consent, gated access or review is required. A separate explicit move approval must cover the exact originals and verified destinations. Cancellation never implies approval.

Map `ideogram` to the configured rclone remote under `Ideogram/` and to `/content/drive/MyDrive/Ideogram` on Colab. Use `Inputs/`, `References/`, `Models/`, `Results/<run>/` and `Runs/<run>/`. Resolve existing shared ComfyUI model folders through explicit aliases. Build the virtual environment, GPU libraries and scratch workspace on each host. Check free space on the local disk, Drive and VM independently.

Keep credentials, cookies, signed URLs and private images out of Git, profiles, mailbox messages and telemetry. Papermill persists injected values. Resolve gated access in the process that needs it using an authorized credential helper or supported secret store. Prefer local staging when hosted secret access is unavailable. Never forward a local token through notebook source. Filter output before persistence, restrict raw execution artifacts to private storage, and test redaction with synthetic canaries including split stream messages. Disable public tunnels by default.

## Home Distributed Spark vision planning (plan only)

**Status — plan only.** This section describes a later stage. No Spark code, service or model is built or run in the current scope. Nothing here is verified.

Vision planning picks the edit jobs and their inputs before the GPU needs them. It runs through llama.cpp on the Spark host. It is a separate path from `SparkTextEncode`. The text encoder stays in the sampling graph. The planner never writes into it, never shares its process and never changes its cache keys.

1. **Bounded lookahead.** The planner may prepare at most N jobs ahead of the job that is sampling. The initial N is 3. The operator can change it per run. Reject values below 1 or above a documented ceiling. Count a job as prepared only after its plan record and its artifacts pass verification.
2. **Dependency-keyed cache.** Key each plan record by a hash of every input that can change it: source and reference hashes, planner model file hash, llama.cpp build, prompt template, parameters, seed and graph hash. Any change gives a new key. Never reuse a record on a partial match. Treat a missing or unreadable key as a miss.
3. **Overlap.** While the RTX 5090 samples job K, the planner prepares job K+1 up to the lookahead bound. Preparation must not take GPU memory that sampling needs. If the two cannot share the host safely, run them in sequence and record the reason.
4. **Verified offline Colab artifacts.** Planner output that goes to Colab is written as files with a manifest, byte sizes and SHA-256 values. A reader on Colab needs the completion receipt. The Colab side runs offline against these files and makes no call back to the Spark host.
5. **Hold uncertain jobs.** Hold a job for review when the planner reports low confidence, when verification fails, when two plans disagree or when a dependency is unknown. A hold never starts sampling and never counts against the lookahead bound as prepared. Cancellation does not release a hold.
6. **Benchmark before claims.** Make no speed, quality or cost claim until a benchmark on named hardware shows it. Record cold, warm and overlapped timings with the same inputs. Compare against the sequential baseline. Report failures with the same detail as passes.

Open questions for review: the lookahead ceiling, the exact record schema, and how the Spark host and the RTX 5090 host share a job queue.
