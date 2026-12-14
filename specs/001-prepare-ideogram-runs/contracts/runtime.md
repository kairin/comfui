# Execution and storage contract v1

## Notebook boundary

Validate the original notebook digest, unique cell IDs and exactly one parameters cell. Map manager profiles onto the existing allowlist in tools/prepare_notebook.py. Add a typed local proof selector separate from hosted phase=execute. Never weaken the existing hosted guard. Only the injected cell may differ before execution. Bind private parameters, prepared and executed copies and sanitized chapter events to the same run. Treat approved_plan_hash as a reference checked against active grants, never as authority by itself.

Execute reviewed code cells in order in one persistent namespace per attempt. Use nbclient hooks locally. On Colab upload the generated notebook and reviewed Python runner, verify both digests, and execute the runner against the active kernel. Use the kernel's cell execution facilities and check errors explicitly. Reject unsupported interactive cells in preflight. Persist partial execution after each chapter. On restart rebuild transient state and consult receipts before any side effect.

## CLI adapter

These are argument patterns for the worker, not a script to run manually. Use argv arrays with validated names. Record installed CLI version and test parsers against fixtures before enabling paid work.

| Stage | Command pattern | Required evidence |
| --- | --- | --- |
| Discover | colab sessions, colab usage | fresh ownership and budget observations. Account totals are not per-job cost |
| Allocate | colab new -s NAME --gpu L4 | example approved target only. Persist intent first, then uniquely identify endpoint and inspect actual GPU |
| Mount | colab drivemount -s NAME /content/drive | allow operator authentication. Verify known input hash and unique remote write via independent local Drive read |
| Start | colab upload -s NAME LOCAL REMOTE then colab exec -s NAME -f RUNNER.py --timeout SECONDS | reviewed runner reads the prepared notebook. Silence timeout is separate from wall-clock deadline |
| Observe or reconnect | colab status -s NAME, colab log -s NAME -o LOCAL.jsonl, colab sessions | confirm same endpoint, reconcile remote events and ComfyUI prompt history before continuing |
| Recover | colab download -s NAME REMOTE LOCAL | one file per request, private unique destination, reopen and verify digest |
| Release | colab stop -s ENDPOINT then colab sessions | match owned endpoint immediately before stop and confirm absence in a successful fresh listing |

Never target a default session or use a global stop. Unknown output, failed discovery or a lost allocation response requires reconciliation. Never allocate a second VM on timeout. Enforce an approved elapsed-time deadline independently in manager and runner. Reserve time for recovery before new submissions. Block new work on uncertain usage or loss of authorization. Attempt targeted release at the hard limit even if recovery is incomplete. Report unconfirmed release until independently observed. CLI or network loss can prevent guaranteed shutdown.

## Drive and ComfyUI

Map the configured rclone alias and mounted Drive to the same private Ideogram root. Use Inputs, References, Models, Runs/{run} and Results/{run}. Allow explicit shared aliases. Resolve files by approved role, revision, byte size and SHA-256. Check the registry before each load and update only the run copy's folder mapping. Reject ambiguous mismatches. Pin exact provider identities, fetch missing authorized assets only, and verify before exposing a loader path. Never replace assets used by an active run.

Each run manifest carries schema_version, run_id, plan_digest, attempt_id and file entries defined in [the data model](../data-model.md). Publish the manifest after verifying its entries and a separate receipt referencing its digest last. Reject mismatched or incomplete packages. Do not require live home services for Colab generation.

Route every workflow writer into a distinct task and iteration directory. Require close notifications for transient files and versioned snapshots before overwrites. Reconcile by scanning all registered output roots at each chapter barrier and after producers settle. Reject workflows with untracked writers during preparation. Preserve intermediate files, metadata, checkpoints, sanitized logs and reports. Persist each closed revision immediately to Drive and retain a readable fallback copy until independent verification. On space pressure pause producers before eviction. Do not capture credentials or system caches.

Remote event example

~~~json
{"schema_version":1,"run_id":"demo","attempt_id":"a1","sequence":8,"chapter":"outputs","item_id":"i1","state":"closed","file_id":"f1","elapsed_ms":1420,"source":"colab"}
~~~

Events signal progress only. The local worker concurrently reads durable receipts, verifies every file independently and records acknowledgements. If Drive fails, retrieve the runtime inventory and missing files through the CLI. Verify local recovery, stop the session under the selected policy, and retry pending uploads locally with bounded backoff. Never regenerate verified work. Separate generated, delivered and released counts in the report.
