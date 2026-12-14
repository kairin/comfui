# Validation guide

## Runnable today without Colab

From the repository root use Bash, Python 3.12, uv and cached packages. The offline flag refuses missing packages. Use a private temporary directory and synthetic data only. The existing Jupyter kernel may warn about unencrypted TCP. Keep testing isolated on a trusted host.

~~~bash
set -eu
out=$(mktemp -d)
runner=(uv run --offline --no-project --with pytest --with nbformat --with nbclient --with papermill --with ipykernel python)
"${runner[@]}" -m pytest tests -q
"${runner[@]}" tools/prepare_notebook.py run notebooks/ideogram.ipynb '{"run_id":"test-001"}' "$out"
"${runner[@]}" tools/prepare_notebook.py remote notebooks/ideogram.ipynb '{"run_id":"test-001","phase":"execute"}' "$out"
for file in ideogram.out.ipynb ideogram.remote.ipynb prepare-record.json; do
  test -s "$out/$file"
done
printf 'Private artifacts in %s\n' "$out"
~~~

Expect the nine baseline tests to pass. The run command exercises fixture chapters. The remote command only prepares a copy. Neither proves real generation, Drive persistence or GPU release.

## Acceptance after implementation

These are planned test targets. They require the future manager, test fixtures and adapters. Run from the project's pinned environment.

~~~bash
python -m pytest tests/contracts tests/acceptance -m offline -q
hf --help
rclone version
colab --help
~~~

Offline tests must substitute fake storage, providers, CLI and inference workers. Fail on any external call. See the [manager requests](contracts/manager.md), [runtime evidence](contracts/runtime.md) and [state model](data-model.md).

1. Run ten local rehearsals. Inject missing dependencies, a timeout, damaged input, absent helper and invalid graph. Verify zero allocations, no shared dry-run writes and inspectable partial evidence. Test a real representative image separately on capable local hardware. On insufficient hardware show measured limits and every pending check.
2. Stage two workflows into a private test destination. Reuse one encoder, change one helper and omit one input. Expect two uploads, then zero. Test moved assets, interrupted replacement and changed revisions. Verify unrelated files survive and stale grants fail.
3. Simulate a false mount, stale consent, wrong accelerator, lost allocation response and conflicting completion receipts. Require zero unauthorized submissions. Restart after seven verified items out of twenty. Expect thirteen new submissions and untouched originals.
4. Process two initial tasks and two late follow-ups. Include intermediate files with repeated names. Verify no early shutdown. Fail Drive for two of three images, recover exactly two locally and confirm release. Restore Drive and verify upload without another allocation. Repeat with failed local recovery, budget expiry, unrelated sessions and explicit keep-alive.
5. Exercise six home items at lookahead one and three. Disconnect Spark, force memory pressure and review a held plan. Compare three matched sequential and overlapping trials. Vary sampling seed, caption, source, planner revision and encoder revision separately. Apply the [numerical acceptance rule](research.md) before enabling imported conditioning.

## Separately authorized hosted trial

Use a private Drive test root, approved model access, registered CLI session adapter, real input with consent and a bounded budget. Confirm staging through Prepare and inspect any remaining downloads. Authorize one named launch and preview through the manager. Verify the independent Drive probe and zero provider downloads for fully staged assets. Inspect the reopened preview before granting a small batch. Keep home inference services disconnected but the local manager online.

Check the complete inventory from a second Drive reader after confirmed session release. Reopen all outputs including intermediate revisions and reports. Match sizes and hashes, check remaining sessions and reconcile outstanding delivery. An independent operator must be able to explain and resolve a held job using the report. Preserve sanitized receipts for both passes and failures. A failed or unknown release remains visible until reconciled.
