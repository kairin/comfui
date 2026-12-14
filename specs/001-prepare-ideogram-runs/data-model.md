# Run data and state transitions

SQLite is authoritative for local decisions. The remote runner emits evidence into a private run directory. Import receipts transactionally. Store UTC event times, monotonic durations, schema version and content hashes. Keep binary files outside SQLite. Identifiers are opaque, never user-supplied paths.

| Entity and key | Fields and relationships | Invariant |
| --- | --- | --- |
| Run, run_id | profile revision, mode, destination, effective settings, notebook and graph hashes, plan digest, deadline, budget, shutdown policy, state, revision | Immutable settings per revision. One active worker lease per run |
| Device, device_id | private alias, role, observed hardware, model revisions, available memory, auth status, last check | Verify planner and encoder separately. Stale observations cannot authorize work |
| Approval, grant_id | run revision, action, plan digest, actor, policy or explicit decision, count, budget, expiry, revocation | Separate launch, preview, batch and move grants. Match exact scope before each submission |
| Session, attempt_id | run, unique CLI name, endpoint, observed accelerator, started time, deadline, last observation, release evidence | At most one unresolved paid attempt per run. Never adopt an unrelated session |
| Item, item_id | run, parent, normalized source and references, selection, edit, variant, seed, task key, state, lease, prompt ID | Unique run and task key. Parent belongs to same run. Reject cycles and duplicate variants |
| Preparation, record_id | type, dependency digest, producing device, confidence, artifact hashes, compatibility verdict | Cache unique by type and digest. Uncertain or conflicting results require review |
| Asset, asset_id | logical role, provider identity, current revision, Drive object ID, size, SHA-256, location, last verification, active readers | One published version per managed identity. Lock replacement until active readers finish |
| Run asset, run_id plus role and logical name | pinned asset revision, approved source, expected size and digest, persistence class, resolved path, disposition | Immutable expected identity survives shared replacement. A locator change alone cannot change identity |
| File, file_id | run, task or chapter, attempt, relative path, revision, size, SHA-256, VM copy, Drive ID, local recovery path, delivery status | Unique producer, path and revision per attempt. No overwrite across iterations. Record every closed file |
| Event, attempt_id plus sequence | run, chapter, cell or item, execution host, state, elapsed time, evidence reference, sanitized diagnostic | Duplicate identical events are harmless. Conflicting duplicates or gaps require reconciliation |
| Completion, receipt_id | run, attempt, item or chapter, expected file IDs, digest, verification times, delivery and release observations | A successful process exit alone never proves persistence |

## Transitions

- Run progresses from draft through validated, preparing, ready, authorized, running and reconciling to finished. Dry Run ends with rehearsal evidence only. Hold, failed, cancelled and interrupted preserve history. Resume rechecks approvals, live work and files before a new attempt. Never convert a skipped check to passed.
- Item progresses from queued to preparing, ready, submitted, running, generated and verified. Persist submission intent before dispatch. Lost acknowledgement means unknown. Reconcile with remote history or hold, never blindly retry. Commit child enqueue, parent settlement and counters together. Count queued follow-ups within approval limits. Close the batch only after all producers close and queued, leased, active and unknown counts reach zero. Report holds as incomplete.
- Session progresses from requested to identified, active, stopping and released. Unknown blocks replacement until fresh evidence resolves ownership. Keep-alive never extends authorization.
- File progresses from discovered to closed, copied and Drive verified. On verification failure use recovery pending, locally verified, upload pending and Drive verified. Failed recovery is unrecovered. Local verification permits normal release but leaves delivery pending. Store a final inventory snapshot excluding its own digest and record its hash separately. Append post-release status locally and sync it independently.
- For lookahead, reserve a slot before preparation, count preparing and ready future items together, and release on consumption, hold or cancellation. Reject limits outside 1–8. Rebuild counts from the journal on restart.

## Shared identity and selection

An Asset key identifies a logical role. A physical file can serve several keys. Protect the resolved storage location and object ID across aliases. A historical run snapshot records the expected content and must not silently adopt a replacement. Derive current readiness from the matching live snapshot and the latest successful attempt.

For every selected input, preserve the asset role, name, expected byte size and SHA-256, graph node and input field, and resolved ComfyUI filename. Keep selection pending until proof and staging agree. Session elapsed time is a reading since the original start. A retry does not reset the session deadline.

## Identity and invalidation

Hash canonical UTF-8 JSON with sorted keys, no insignificant whitespace or nonfinite numbers, and SHA-256. Bind the plan to input and reference hashes, selected items, graph, notebook, dependencies, models, effective generation settings, seed, variants, authorized follow-up rules, destination and budget. Bind original moves to exact source and verified target identities. Exclude transient paths, timestamps and grants themselves.

The visual key includes source, references, planning graph, model digest, build, template, parameters and planning seed. The encoding key includes exact caption bytes, encoder revision, tokenizer, settings and destination compatibility. Sampling-only changes refresh generation approval without invalidating either key. Caption edits invalidate encoding. A changed source or planner reruns vision and reuses encoding only if every encoding input still matches. Unreadable or partial records are misses.
