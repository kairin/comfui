"""Grant checks run inside the same SQLite transaction as the submission intent."""

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from ideogram_manager.api import ORIGIN, create_app
from ideogram_manager.approvals import Approvals, GrantRequest, Readiness
from ideogram_manager.journal import Journal

pytestmark = pytest.mark.offline

CURRENT = {
    "run_id": "r1",
    "revision": 3,
    "digest": "a" * 64,
    "destination": "colab-l4",
    "budget_seconds": 120,
    "fresh": True,
}
JOB = "b" * 64
SECOND_JOB = "d" * 64
RULE = "c" * 64
MOVE = {
    "source_id": "original-1",
    "source_sha256": "e" * 64,
    "target_id": "target-1",
    "target_sha256": "e" * 64,
}


@pytest.fixture
def grants(private_root, clock):
    return Approvals(Journal(private_root / "journal.sqlite"), clock=clock)


def issue(grants, **overrides):
    request = GrantRequest(
        **(
            {
                "action": "preview",
                "revision": 3,
                "digest": CURRENT["digest"],
                "count": 1,
                "budget_seconds": 120,
                "expiry": grants.clock() + 180,
                "destination": "colab-l4",
                "task_digests": [JOB],
            }
            | overrides
        )
    )
    with grants.journal.transaction() as db:
        return grants.issue(
            db, current=Readiness(**CURRENT), actor="owner", request=request
        )


def consume(grants, key, *, snapshot=None, **overrides):
    options = {
        "action": "preview",
        "submission_id": "s1",
        "task_digest": JOB,
        "elapsed_seconds": 2,
    }
    with grants.journal.transaction() as db:
        grants.consume(
            db,
            grant_id=key,
            current=Readiness(**(CURRENT | (snapshot or {}))),
            **(options | overrides),
        )


@pytest.mark.parametrize(
    "snapshot",
    [
        {"revision": 4},
        {"digest": "d" * 64},
        {"destination": "other"},
        {"run_id": "r2"},
        {"budget_seconds": 90},
        {"fresh": False},
    ],
)
def test_stale_consent(grants, snapshot):
    key = issue(grants)
    with pytest.raises(PermissionError):
        consume(grants, key, snapshot=snapshot)


@pytest.mark.parametrize(
    "override",
    [
        {"action": "batch"},
        {"action": "launch"},
        {"action": "move"},
        {"task_digest": "d" * 64},
        {"elapsed_seconds": 120},
        {"elapsed_seconds": float("nan")},
        {"elapsed_seconds": -1},
        {"elapsed_seconds": False},
    ],
)
def test_wrong_scope_and_budget(grants, override):
    key = issue(grants)
    with pytest.raises(PermissionError):
        consume(grants, key, **override)


@pytest.mark.parametrize(
    "override",
    [
        {"count": 2},
        {"expiry": 0},
        {"revision": 4},
        {"digest": "d" * 64},
        {"budget_seconds": 121},
        {"destination": "unapproved"},
        {"decision": "policy", "action": "launch", "task_digests": []},
        {"decision": "policy", "action": "move", "task_digests": [], "move": MOVE},
    ],
)
def test_reject_invalid_grants(grants, override):
    with pytest.raises((PermissionError, ValidationError)):
        issue(grants, **override)


def test_durable_and_transactional(grants):
    key = issue(grants)
    with pytest.raises(RuntimeError), grants.journal.transaction() as db:
        grants.consume(
            db,
            grant_id=key,
            current=Readiness(**CURRENT),
            action="preview",
            submission_id="s1",
            task_digest=JOB,
            elapsed_seconds=0,
        )
        raise RuntimeError("intent failed")
    restarted = Approvals(Journal(grants.journal.path), clock=grants.clock)
    consume(restarted, key)
    for sid in ("s1", "s2"):
        with pytest.raises(PermissionError):
            consume(grants, key, submission_id=sid)


def test_policy_only_covers_approved_followups(grants):
    key = issue(
        grants, action="batch", decision="policy", count=2, followup_rules=[RULE]
    )
    consume(grants, key, action="batch")
    child = {
        "action": "batch",
        "submission_id": "s2",
        "task_digest": "d" * 64,
        "parent_submission_id": "s1",
        "followup_rule": RULE,
    }
    for change in ({"followup_rule": "e" * 64}, {"parent_submission_id": "other"}):
        with pytest.raises(PermissionError):
            consume(grants, key, **(child | change))
    consume(grants, key, **child)
    with pytest.raises(PermissionError):
        consume(
            grants, key, **(child | {"submission_id": "s3", "task_digest": "f" * 64})
        )


def test_policy_expiry(grants, clock):
    key = issue(grants, action="batch", decision="policy")
    clock.advance(180)
    with pytest.raises(PermissionError):
        consume(grants, key, action="batch")


def test_admission_uses_the_original_expiry_before_at_and_after_restart(grants, clock):
    """Expiry is an absolute admission deadline, including after process restart."""
    expiry = clock() + 10
    before = issue(grants, expiry=expiry)
    at = issue(grants, expiry=expiry)
    after = issue(grants, expiry=expiry)

    clock.advance(9)
    consume(grants, before)

    restarted = Approvals(Journal(grants.journal.path), clock=clock)
    clock.advance(1)
    with pytest.raises(PermissionError):
        consume(restarted, at)

    clock.advance(1)
    with pytest.raises(PermissionError):
        consume(restarted, after)


def test_elapsed_seconds_is_per_session_elapsed_not_summed_observations(grants):
    """Two admissions at the same session elapsed time do not consume twice the budget."""
    key = issue(
        grants,
        action="batch",
        count=2,
        task_digests=[JOB, SECOND_JOB],
    )
    consume(grants, key, action="batch", elapsed_seconds=119)
    consume(
        grants,
        key,
        action="batch",
        submission_id="s2",
        task_digest=SECOND_JOB,
        elapsed_seconds=119,
    )
    with pytest.raises(PermissionError):
        consume(
            grants,
            key,
            action="batch",
            submission_id="s3",
            task_digest=SECOND_JOB,
            elapsed_seconds=119,
        )


def test_revoke_and_cancel_pending_operations(grants):
    first = issue(grants)
    second = issue(grants, action="launch", task_digests=[])
    with grants.journal.transaction() as db:
        grants.revoke(db, first)
        grants.journal.enqueue(db, "r1", "execute", {})
    with pytest.raises(PermissionError):
        consume(grants, first)
    with grants.journal.transaction() as db:
        grants.cancel(db, "r1")
    assert grants.journal.operations("r1")[0]["state"] == "cancelled"
    with pytest.raises(PermissionError):
        consume(grants, second, action="launch", task_digest=None)
    with pytest.raises(PermissionError):
        issue(grants)


def test_separate_original_move(grants):
    key = issue(grants, action="move", move=MOVE, task_digests=[])
    for proof in (
        None,
        MOVE | {"target_id": "another"},
        MOVE | {"source_sha256": "a" * 64},
    ):
        with pytest.raises(PermissionError):
            consume(grants, key, action="move", task_digest=None, verified_move=proof)
    consume(grants, key, action="move", task_digest=None, verified_move=MOVE)


@pytest.mark.parametrize(
    "path", ["approvals", "items/i1/review", "cancel", "release", "files"]
)
def test_control_endpoints_require_authentication(private_root, path):
    with TestClient(create_app(private_root, "a" * 48), base_url=ORIGIN) as client:
        url = f"/v1/runs/r1/{path}"
        if path == "files":
            assert client.get(url).status_code == 401
        else:
            assert client.post(url, json={}).status_code == 401
            assert (
                client.post(
                    url, json={}, headers={"Authorization": "Bearer " + "a" * 48}
                ).status_code
                == 403
            )


def test_launch_is_explicit_single_use_and_separate_from_generation(grants):
    key = issue(grants, action="launch", task_digests=[])
    with pytest.raises(PermissionError):
        consume(grants, key)
    consume(grants, key, action="launch", task_digest=None)
    with pytest.raises(PermissionError):
        consume(grants, key, action="launch", task_digest=None, submission_id="retry")


def test_competing_workers_cannot_overspend(grants):
    from concurrent.futures import ThreadPoolExecutor

    key = issue(grants)

    def attempt(sid):
        try:
            consume(grants, key, submission_id=sid)
        except PermissionError:
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, ["s1", "s2"])) == [False, True]


def test_cancel_is_run_scoped_and_idempotent(grants):
    key = issue(grants)
    with grants.journal.transaction() as db:
        grants.cancel(db, "another")
        grants.cancel(db, "another")
    consume(grants, key)
