# Phase 0 decisions

These are design decisions and acceptance thresholds. No paid session, home inference service or external storage was exercised.

## One notebook with two execution boundaries

**Decision** Keep tools/build_ideogram.py and its generated notebooks/ideogram.ipynb synchronized. Extend tools/prepare_notebook.py. Validate one parameters cell, inject once with Papermill, derive dependent settings afterward and execute a private copy with one nbclient kernel. Persist cell IDs, chapter, timestamps, sanitized output and partial notebook even on timeout.

**Rationale** The current run helper uses a temporary working directory and the Papermill nbclient engine. The current prepare guard rejects generation. Treat this as Dry Run. Add a distinct local proof path with a dedicated local device adapter and no paid credentials. Skipped heavyweight checks cannot pass readiness. Preserve the off-Colab refusal for hosted execution.

**Alternatives** Two maintained notebooks drift. Running an already executed copy again duplicates side effects. See [parameter injection](https://papermill.readthedocs.io/en/latest/usage-parameterize.html) and [nbclient execution](https://nbclient.readthedocs.io/en/latest/client.html).

## Shared storage and providers

**Decision** Inspect the configured Drive root via rclone. Resolve managed aliases and revisions before transfer. Prefer an existing exact match. Use hf download with a pinned revision into a verified filesystem mount or stream authenticated provider bytes to a unique rclone rcat staging object. Use a private bounded local cache when local tests require a file. Require hf locally. Enable Civitai only through a configured provider with protected credentials, exact version and trusted digest. Check license, access and available space first.

**Rationale** Installed hf help accepts filesystem destinations. A remote alias is not a filesystem path. Installed rclone help exposes listing hashes but a comparable SHA-256 may be absent. Read bytes back via rclone hashsum sha256 --download when needed. Record verification time and object identity. Use one publisher per managed asset, verify before replacing, and recheck at launch. See [rclone verification](https://rclone.org/commands/rclone_check/).

**Alternatives** A mirror can delete unrelated files. Blind overwrite loses the previous valid copy on transfer failure. Filename and size alone miss changed content. No automatic repository-wide downloads.

## Hosted control and durability

**Decision** Use the installed Colab CLI with explicit session names and endpoint checks, a reviewed Python notebook runner and independent local rclone verification. See [runtime contract](contracts/runtime.md). For every closed workflow file keep a runtime recovery copy until independent acknowledgement. Use a private local SQLite journal and a separate worker with a durable deadline.

**Rationale** Installed help exposes script execution and individual downloads. The execution silence timeout cannot enforce a paid session deadline. The CLI does not promise machine-readable session listings in the installed help. Pin tested CLI behavior with redacted fixtures and refuse ambiguous targets. A manager crash requires reconciliation before any replay.

**Alternatives** A one-shot script that auto-releases its VM can remove the fallback source too early. Mounted paths alone cannot establish persistence. Local kernel callbacks cannot prove remote completion. A provider outage or involuntary VM loss before any durable copy may still lose data. Surface this as unrecovered.

## Home preparation and numerical acceptance

**Decision** Use the existing private Spark encoder and ComfyUI registry integration points. Verify vision model identity independently. Limit future jobs to 1–8, default 3, with a lower dynamic capacity when memory is scarce. Serialize on pressure. Start with encoding in the sampling graph.

**Rationale** Eight is a proposed queue ceiling for bounded testing, not a memory guarantee. For imported conditioning compare fresh and transported tensors on the same pinned workflow and inputs. Require matching shapes, dtype, masks and metadata, finite values and elementwise absolute error at most 0.001 + 0.001 × absolute reference after conversion to float32. Also require a reviewed fixed-seed edit. Record worst error per tensor. Treat this conservative threshold as an initial acceptance policy, never a measured result. Failure disables reuse for that combination.

**Alternatives** A single cache key would invalidate visual plans on sampling-only changes. Live calls home from Colab would make the package dependent on home availability. Automatic placement and offloading segmentation are deferred.
