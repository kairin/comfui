# Local manager contract v1

Proposed JSON interface for the loopback FastAPI application. Require authenticated local sessions, same-origin requests and CSRF protection for writes. Keep secrets in host credential stores. Accept registered identifiers only. Reject arbitrary URLs, shell strings, unknown fields, traversal and absolute paths. Serve private artifacts only to the owning operator.

| Request under /v1 | Input | Result |
| --- | --- | --- |
| POST /runs | profile, workflow, input_set, device aliases, seed, variants, lookahead, keep_alive | 201 with run_id, revision and draft state |
| POST /runs/{id}/actions | mode, expected_revision, grant_ids | 202 with operation_id, state and evidence link |
| GET /runs/{id} | none | current revision, plan digest, readiness, pending checks, planned downloads and sizes, grants, queue counts, devices, last event, usage, delivery and release |
| GET /runs/{id}/events?after=N | local sequence cursor | ordered sanitized events and next cursor |
| POST /runs/{id}/approvals | action, digest, revision, limits, expiry, exact scope | 201 with grant_id or hold reason |
| POST /runs/{id}/items/{item}/review | revision, approve, amend or cancel, optional corrected caption | revised decision and invalidated dependencies |
| POST /runs/{id}/cancel | expected_revision | revoke pending submissions, reconcile and stop owned session |
| POST /runs/{id}/release | expected_revision, attempt_id | end keep-alive and reconcile targeted release |
| GET /runs/{id}/files | optional delivery status | per-file verification, recovery and retry status |

Require an Idempotency-Key on mutations. Same key and payload return the recorded result. Changed payload or stale revision returns 409. Return 401/403 for missing identity or permission, 422 for invalid settings, 503 for unavailable services. Error bodies include code, message, affected IDs, retryability and next safe action. A queued response never implies launch or success.

Example creation body using registered fixture aliases

~~~json
{"profile":"colab","workflow":"ideogram-person-transfer","input_set":"fixture-a","devices":["colab-l4"],"seed":42,"variants":2,"lookahead":3,"keep_alive":false}
~~~

Modes are validate, dry_run, prepare, execute and resume. Keep them separate from notebook phase. Validate checks structure. Dry run uses a disposable kernel and fixture services. Prepare invokes real local checks and storage adapters without a Colab allocation. Execute and resume require current readiness and applicable grants. Preview never grants batch permission. An approved policy may cover exact follow-up rules within the recorded limits.

The UI shows local and remote evidence separately. Display elapsed time, last confirmed remote event, observed and requested device, skipped steps, remaining budget, unresolved items, Drive files and local recoveries. Never label a disconnected session released. Disable paid controls on stale evidence and explain the corrective action.
