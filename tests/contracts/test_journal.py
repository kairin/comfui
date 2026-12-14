"""Offline journal invariants across competing connections and worker restarts."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from ideogram_manager.journal import Journal, ReconciliationRequired
from ideogram_manager.worker import Worker


@pytest.fixture
def journal(tmp_path):
    return Journal(tmp_path / "journal.sqlite")


def queue(journal, run="run", **options):
    with journal.transaction() as db:
        return journal.enqueue(db, run, "validate", {"sample": 2}, **options)


def test_enqueue_shares_api_transaction(journal):
    with pytest.raises(RuntimeError), journal.transaction() as db:
        journal.enqueue(db, "run", "validate", {})
        raise RuntimeError("API failed")
    assert journal.operations("run") == []


def test_two_claims_restart_and_late_completion(journal):
    first = queue(journal)
    queue(journal)
    start = Barrier(2)

    def compete(_):
        start.wait(timeout=5)
        return journal.claim(now=10, ttl=5)

    with ThreadPoolExecutor(2) as pool:
        leases = [lease for lease in pool.map(compete, range(2)) if lease]
    assert len(leases) == 1
    lease = leases[0]
    assert lease.operation_id == first
    restarted = Journal(journal.path)
    assert journal.heartbeat(lease, now=14, ttl=5)
    assert restarted.claim(now=16) is None
    assert restarted.claim(now=19) is None
    assert not journal.finish(lease, "succeeded", {}, now=20)
    assert [op["state"] for op in restarted.operations("run")] == [
        "interrupted",
        "queued",
    ]
    assert not restarted.heartbeat(lease, now=21, ttl=5)
    queue(journal, "other")
    assert restarted.claim(now=21).run_id == "other"


def test_event_sequences_and_cursor_survive_restart(journal):
    event = {
        "schema_version": 1,
        "attempt_id": "a",
        "run_id": "run",
        "chapter": "check",
        "sequence": 1,
        "source": "colab",
        "state": "running",
        "elapsed_ms": 0,
    }
    assert journal.import_event(event)
    restarted = Journal(journal.path)
    assert not restarted.import_event(event)
    with pytest.raises(ReconciliationRequired):
        journal.import_event(dict(event, sequence=3))
    with pytest.raises(ReconciliationRequired):
        journal.import_event(dict(event, state="complete"))
    with pytest.raises(ReconciliationRequired):
        journal.import_event(dict(event, run_id="other", sequence=2))
    cursor = restarted.events("run")[0]["cursor"]
    assert restarted.import_event(dict(event, sequence=2, state="complete"))
    assert [e["sequence"] for e in journal.events("run", after=cursor)] == [2]
    assert journal.events("other") == []


def test_completion_replay_and_conflicting_receipts(journal):
    receipt = {
        "schema_version": 1,
        "receipt_id": "r",
        "run_id": "run",
        "attempt_id": "a",
        "item_id": "item",
        "expected_file_ids": ["f"],
        "digest": "a" * 64,
        "verified_at": "2026-12-15T00:00:00Z",
        "delivery": "pending",
        "release": "unknown",
    }
    assert journal.import_receipt(receipt)
    assert not Journal(journal.path).import_receipt(receipt)
    with pytest.raises(ReconciliationRequired):
        journal.import_receipt(dict(receipt, digest="b" * 64))
    assert journal.receipts("run") == [receipt]


@pytest.mark.parametrize(
    "event",
    [
        {},
        [],
        {"schema_version": 1, "run_id": "run", "attempt_id": "a", "sequence": 1},
        {
            "schema_version": 1,
            "run_id": "run",
            "attempt_id": [],
            "sequence": 1,
            "state": "running",
        },
    ],
)
def test_event_schema_rejects_malformed_records_without_raw_errors(journal, event):
    with pytest.raises(ValueError, match="Invalid event"):
        journal.import_event(event)


@pytest.mark.parametrize(
    "receipt",
    [
        {},
        [],
        {
            "schema_version": 1,
            "receipt_id": [],
            "run_id": "run",
            "attempt_id": "a",
            "item_id": "item",
            "expected_file_ids": ["f"],
            "digest": "a" * 64,
        },
        {
            "schema_version": 1,
            "receipt_id": "r",
            "run_id": "run",
            "attempt_id": "a",
            "item_id": "item",
            "expected_file_ids": ["f"],
            "digest": [],
        },
    ],
)
def test_receipt_schema_rejects_malformed_records_without_raw_errors(journal, receipt):
    with pytest.raises(ValueError, match="Invalid receipt"):
        journal.import_receipt(receipt)


def test_worker_cancellation_and_deadline(journal):
    queue(journal, deadline=1)
    queue(journal, "stop")
    queue(journal, "stop")

    def cancel(payload, context):
        with journal.transaction() as db:
            journal.cancel(db, context.run_id)
        context.check_cancelled()
        pytest.fail("ran past cancellation")

    worker = Worker(journal, {"validate": cancel})
    assert worker.run_once()
    assert not worker.run_once()
    assert journal.operations("run")[0]["state"] == "expired"
    assert [op["state"] for op in journal.operations("stop")] == ["cancelled"] * 2


def test_worker_reopens_completed_operation_without_repeating(journal):
    queue(journal)

    def handle(payload, context):
        context.emit({"chapter": "validation", "state": "passed"})
        return {"count": payload["sample"]}

    assert Worker(journal, {"validate": handle}).run_once()
    restarted = Journal(journal.path)
    assert not Worker(restarted, {"validate": handle}).run_once()
    assert restarted.operations("run")[0]["result"] == {"count": 2}
    assert restarted.events("run")[0]["chapter"] == "validation"


def test_failed_operation_does_not_expose_exception(journal):
    queue(journal)

    def fail(*_):
        raise RuntimeError("synthetic-private-value")

    assert Worker(journal, {"validate": fail}).run_once()
    entry = journal.operations("run")[0]
    assert entry["state"] == "failed"
    assert "synthetic-private-value" not in str(entry)


def test_reconciliation_requires_known_outcome_and_evidence(journal):
    first = queue(journal)
    second = queue(journal)
    journal.claim(now=1, ttl=1)
    assert journal.claim(now=3) is None
    with pytest.raises(ReconciliationRequired):
        journal.reconcile(first, outcome="unknown", evidence_ref="report")
    assert journal.claim(now=4) is None
    journal.reconcile(first, outcome="succeeded", evidence_ref="report")
    assert journal.claim(now=5).operation_id == second
    with pytest.raises(ReconciliationRequired):
        journal.reconcile(first, outcome="failed", evidence_ref="conflicting")


def test_expired_deadline_prevents_success(journal):
    queue(journal, deadline=10)
    claim = journal.claim(now=1)
    assert not journal.heartbeat(claim, now=10)
    assert journal.finish(claim, "succeeded", {}, now=11)
    assert journal.operations("run")[0]["state"] == "expired"
