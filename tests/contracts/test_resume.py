"""Replay trusted adapter observations without a live session or generation."""

from copy import deepcopy

import pytest

from ideogram_manager.resume import reconcile


@pytest.fixture
def evidence():
    identity = {
        "run_id": "run",
        "attempt_id": "a",
        "revision": 2,
        "plan_digest": "a" * 64,
    }
    snapshot = {
        **identity,
        "inspection_id": "fresh",
        "endpoint": "vm1",
        "kernel_id": "k1",
        "deadline": 200,
        "items": [
            {
                "item_id": "done",
                "state": "submitted",
                "job_id": "j1",
                "prompt_id": "p1",
                "expected_file_ids": ["file"],
            },
            {"item_id": "busy", "state": "running", "job_id": "j2", "prompt_id": "p2"},
            {"item_id": "next", "state": "queued"},
        ],
    }
    completed = {
        "item_id": "done",
        "job_id": "j1",
        "prompt_id": "p1",
        "state": "completed",
    }
    observed = {
        **identity,
        "inspection_id": "fresh",
        "endpoint": "vm1",
        "kernel_id": "k1",
        "session_state": "active",
        "readiness": "verified",
        "grants": [
            {
                **identity,
                "action": action,
                "expires_at": 150,
                "revoked": False,
                "item_ids": ["next"],
            }
            for action in ("launch", "batch")
        ],
        "history": [
            completed,
            {"item_id": "busy", "job_id": "j2", "prompt_id": "p2", "state": "running"},
        ],
        "receipts": [
            {**identity, **completed, "receipt_id": "r", "files": {"file": "f" * 64}}
        ],
        "verified_files": {"file": "f" * 64},
    }
    return snapshot, observed


def test_resume_identical_callbacks_are_harmless(evidence):
    snapshot, observed = evidence
    observed["history"] *= 2
    observed["receipts"] *= 2
    result = reconcile(snapshot, observed, now=120)
    assert result["verified"] == ["done"]
    assert result["active"] == ["busy"]
    assert result["ready"] == ["next"]
    assert not result["held"]


@pytest.mark.parametrize(
    "field",
    [
        "revision",
        "run_id",
        "attempt_id",
        "plan_digest",
        "inspection_id",
        "endpoint",
        "readiness",
        "session_state",
    ],
)
def test_reject_stale_evidence(evidence, field):
    snapshot, observed = evidence
    observed[field] = "unconfirmed"
    result = reconcile(snapshot, observed, now=120)
    assert result["held"] and not result["ready"]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("revoked", True),
        ("expires_at", 120),
        ("plan_digest", "b" * 64),
        ("revision", 1),
        ("item_ids", ["different"]),
        ("action", "preview"),
    ],
)
def test_grant_refresh(evidence, field, value):
    snapshot, observed = evidence
    observed["grants"][1][field] = value
    result = reconcile(snapshot, observed, now=120)
    assert result["verified"] == ["done"]
    assert "next" in result["held"] and not result["ready"]


@pytest.mark.parametrize(
    ("collection", "field", "value", "remove", "reason"),
    [
        ("history", "item_id", None, True, "malformed_history"),
        ("history", "job_id", None, True, "malformed_history"),
        ("history", "prompt_id", None, True, "malformed_history"),
        ("history", "state", None, True, "malformed_history"),
        ("history", "state", [], False, "malformed_history"),
        ("history", "run_id", None, False, "malformed_history"),
        ("history", "item_id", [], False, "malformed_history"),
        ("receipts", "item_id", None, True, "malformed_receipt"),
        ("receipts", "job_id", None, True, "malformed_receipt"),
        ("receipts", "prompt_id", None, True, "malformed_receipt"),
        ("receipts", "receipt_id", None, True, "malformed_receipt"),
        ("receipts", "attempt_id", None, True, "malformed_receipt"),
        ("receipts", "files", None, True, "malformed_receipt"),
        ("receipts", "receipt_id", [], False, "malformed_receipt"),
        ("receipts", "files", {"file": "not-a-digest"}, False, "malformed_receipt"),
    ],
)
def test_malformed_history_or_receipt_is_held_without_dispatch(
    evidence, collection, field, value, remove, reason
):
    snapshot, observed = evidence
    row = observed[collection][0]
    if remove:
        del row[field]
    else:
        row[field] = value

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": reason}
    assert not result["ready"] + result["active"] + result["verified"]


@pytest.mark.parametrize(
    ("collection", "value", "reason"),
    [
        ("history", ["not-a-record"], "malformed_history"),
        ("receipts", ["not-a-record"], "malformed_receipt"),
    ],
)
def test_non_mapping_history_or_receipt_is_held_without_raw_type_errors(
    evidence, collection, value, reason
):
    snapshot, observed = evidence
    observed[collection] = value

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": reason}
    assert not result["ready"] + result["active"] + result["verified"]


@pytest.mark.parametrize(
    ("grant", "reason"),
    [
        ({}, "malformed_grant"),
        ({"action": "batch"}, "malformed_grant"),
        ({"action": []}, "malformed_grant"),
        ([], "malformed_grant"),
    ],
)
def test_malformed_grant_row_blocks_the_entire_replayed_inspection(
    evidence, grant, reason
):
    snapshot, observed = evidence
    observed["grants"].append(grant)

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": reason}
    assert not result["ready"] + result["active"] + result["verified"]


def test_non_list_grant_collection_blocks_the_entire_replayed_inspection(evidence):
    snapshot, observed = evidence
    observed["grants"] = None

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": "malformed_grant"}
    assert not result["ready"] + result["active"] + result["verified"]


@pytest.mark.parametrize("item_id", [None, [], ""])
def test_malformed_item_identity_blocks_the_entire_replayed_inspection(
    evidence, item_id
):
    snapshot, observed = evidence
    snapshot["items"][2]["item_id"] = item_id

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": "invalid_items"}
    assert not result["ready"] + result["active"] + result["verified"]


@pytest.mark.parametrize(
    ("field", "value", "remove"),
    [("state", [], False), ("state", None, True), ("expected_file_ids", [[]], False)],
)
def test_malformed_nested_item_fields_block_the_entire_replayed_inspection(
    evidence, field, value, remove
):
    snapshot, observed = evidence
    if remove:
        del snapshot["items"][0][field]
    else:
        snapshot["items"][0][field] = value

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": "invalid_items"}
    assert not result["ready"] + result["active"] + result["verified"]


@pytest.mark.parametrize("deadline", [None, float("nan"), float("inf")])
def test_invalid_deadline_blocks_replay_without_raw_type_errors(evidence, deadline):
    snapshot, observed = evidence
    snapshot["deadline"] = deadline

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": "invalid_deadline"}
    assert not result["ready"] + result["active"] + result["verified"]


def test_mixed_valid_and_malformed_history_clears_all_dispatch(evidence):
    snapshot, observed = evidence
    observed["history"].append({"item_id": []})

    result = reconcile(snapshot, observed, now=120)
    assert result["held"] == {"run": "malformed_history"}
    assert not result["ready"] + result["active"] + result["verified"]


@pytest.mark.parametrize(
    ("now", "admitted"),
    [(199, True), (200, False), (201, False)],
)
def test_resume_replays_saved_original_deadline_as_an_admission_boundary(
    evidence, now, admitted
):
    """A resume must not extend the persisted deadline when it is replayed."""
    snapshot, observed = evidence
    for grant in observed["grants"]:
        grant["expires_at"] = 300
    result = reconcile(snapshot, observed, now=now)
    assert (result["ready"] == ["next"]) is admitted
    assert ("next" in result["held"]) is not admitted


@pytest.mark.parametrize(
    "issue",
    ["missing", "conflict", "file", "prompt", "job", "receipt", "empty", "extra"],
)
def test_hold_ambiguous_completion(evidence, issue):
    snapshot, observed = evidence
    if issue == "missing":
        observed["receipts"].clear()
    elif issue == "conflict":
        duplicate = deepcopy(observed["receipts"][0])
        duplicate["files"]["file"] = "e" * 64
        observed["receipts"].append(duplicate)
    elif issue == "file":
        observed["verified_files"]["file"] = "e" * 64
    elif issue == "prompt":
        observed["history"][0]["prompt_id"] = "other"
    elif issue == "job":
        observed["history"][0]["job_id"] = "other"
    elif issue == "receipt":
        observed["receipts"][0]["attempt_id"] = "old"
    elif issue == "empty":
        observed["receipts"][0]["files"].clear()
    elif issue == "extra":
        observed["receipts"][0]["files"]["unexpected"] = "a" * 64
    result = reconcile(snapshot, observed, now=120)
    assert "done" in result["held"]
    assert "done" not in result["ready"] + result["verified"]


def test_missing_prompt_never_replayed(evidence):
    snapshot, observed = evidence
    snapshot["items"][2]["state"] = "submitted"
    result = reconcile(snapshot, observed, now=120)
    assert "next" in result["held"] and not result["ready"]


def test_kernel_restart_needs_live_rebuild(evidence):
    snapshot, observed = evidence
    observed["kernel_id"] = "k2"
    result = reconcile(snapshot, observed, now=120)
    assert result["rebuild"] and not result["ready"]
    assert result["verified"] == ["done"]


def test_twenty_items_only_thirteen_new_submissions(evidence):
    snapshot, observed = evidence
    snapshot["items"] = []
    observed["history"] = []
    observed["receipts"] = []
    observed["verified_files"] = {}
    for i in range(20):
        item = {"item_id": f"item{i}", "state": "queued"}
        if i < 7:
            ids = {"item_id": item["item_id"], "job_id": f"j{i}", "prompt_id": f"p{i}"}
            item.update(ids, state="submitted", expected_file_ids=[f"f{i}"])
            observed["history"].append({**ids, "state": "completed"})
            files = {f"f{i}": "f" * 64}
            observed["receipts"].append(
                {
                    **{
                        k: snapshot[k]
                        for k in ("run_id", "attempt_id", "revision", "plan_digest")
                    },
                    **ids,
                    "receipt_id": f"r{i}",
                    "files": files,
                }
            )
            observed["verified_files"].update(files)
        else:
            for grant in observed["grants"]:
                grant["item_ids"].append(item["item_id"])
        snapshot["items"].append(item)
    result = reconcile(snapshot, observed, now=120)
    assert len(result["verified"]) == 7
    assert result["ready"] == [f"item{i}" for i in range(7, 20)]


@pytest.mark.parametrize("source", ["history", "receipts", "verified_files"])
def test_incomplete_inspection_blocks_dispatch(evidence, source):
    snapshot, observed = evidence
    del observed[source]
    result = reconcile(snapshot, observed, now=120)
    assert result["held"] and not result["ready"]


@pytest.mark.parametrize("column", ["attempt_id", "run_id", "revision", "plan_digest"])
def test_history_from_another_plan_never_confirms_success(evidence, column):
    snapshot, observed = evidence
    observed["history"][0][column] = "other"
    result = reconcile(snapshot, observed, now=120)
    assert result["held"] and not result["verified"]


def test_cancelled_run_never_resubmits_queued_work(evidence):
    snapshot, observed = evidence
    snapshot["state"] = "cancelled"
    result = reconcile(snapshot, observed, now=120)
    assert result["held"] and not result["ready"]


def test_misassigned_prompt_prevents_replay(evidence):
    snapshot, observed = evidence
    observed["history"][0]["prompt_id"] = "p2"
    result = reconcile(snapshot, observed, now=120)
    assert result["held"] and not result["ready"]


@pytest.mark.parametrize(
    "case",
    [
        "run_state",
        "item_action",
        "empty_job",
        "grant_expiry",
        "clock",
        "missing_snapshot",
        "missing_report",
    ],
)
def test_invalid_dispatch_fields_are_held(evidence, case):
    snapshot, observed = evidence
    now = 120
    if case == "run_state":
        snapshot["state"] = []
    elif case == "item_action":
        snapshot["items"][-1]["action"] = []
    elif case == "empty_job":
        snapshot["items"][-1]["job_id"] = []
    elif case == "grant_expiry":
        observed["grants"][0]["expires_at"] = float("inf")
    elif case == "clock":
        now = float("nan")
    elif case == "missing_snapshot":
        snapshot = None
    else:
        observed = None
    result = reconcile(snapshot, observed, now=now)
    assert result["state"] == "hold" and result["held"] and result["ready"] == []
