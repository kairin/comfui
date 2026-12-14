import pytest
from fastapi.testclient import TestClient

from ideogram_manager.api import create_app
from ideogram_manager.worker import Worker

pytestmark = pytest.mark.offline
origin = "http://127.0.0.1:8765"
profile = {
    "profile": "local",
    "workflow": "ideogram-person-transfer",
    "input_set": "fixture-a",
    "devices": ["local"],
    "seed": 42,
    "variants": 1,
}


@pytest.fixture
def client(tmp_path):
    token = "a" * 48
    app = create_app(tmp_path / "private", token)
    with TestClient(
        app, base_url=origin, headers={"Authorization": "Bearer " + token}
    ) as c:
        c.headers.update(
            {"Origin": origin, "X-CSRF-Token": c.get("/v1/session").json()["csrf"]}
        )
        yield c


def post(c, url, data, key):
    return c.post(url, json=data, headers={"Idempotency-Key": key})


def test_local_actions(client):
    path = "/v1/runs/" + post(client, "/v1/runs", profile, "new").json()["run_id"]
    body = {"expected_revision": 1, "mode": "validate"}
    result = post(client, path + "/actions", body, "check")
    assert result.status_code == 202
    assert post(client, path + "/actions", body, "check").json() == result.json()
    assert post(client, path + "/actions", body, "stale").status_code == 409
    assert client.get(path).json()["revision"] == 2

    def validate(payload, ctx):
        ctx.emit({"state": "passed", "chapter": "structure"})
        return {"state": "validated"}

    worker = Worker(client.app.state.journal, {"validate": validate})
    assert worker.run_once() and not worker.run_once()
    assert client.get(path).json()["state"] == "validated"
    events = client.get(path + "/events").json()
    assert events["events"][0]["chapter"] == "structure"
    assert (
        client.get(path + "/events", params={"after": events["next_cursor"]}).json()[
            "events"
        ]
        == []
    )
    assert client.get("/v1/runs").json()["runs"][0]["run_id"] == path.split("/")[-1]


def test_no_live_or_unregistered_requests(client):
    for bad in (
        {"workflow": "arbitrary"},
        {"input_set": "unknown"},
        {"devices": ["untrusted"]},
    ):
        assert post(client, "/v1/runs", profile | bad, "bad").status_code == 422
    path = "/v1/runs/" + post(client, "/v1/runs", profile, "new").json()["run_id"]
    for mode in ("execute", "resume", "prepare"):
        assert (
            post(
                client, path + "/actions", {"expected_revision": 1, "mode": mode}, mode
            ).status_code
            == 403
        )
    assert client.get(path).json()["operations"] == []


def test_display_requires_current_matching_snapshot(client):
    import json

    from ideogram_manager.inventory import Inventory

    journal = client.app.state.journal
    run = post(client, "/v1/runs", profile, "new").json()["run_id"]
    path = "/v1/runs/" + run
    plan = "a" * 64
    with journal.transaction() as db:
        attempt = journal.enqueue(db, run, "prepare", {})
    assert Worker(
        journal, {"prepare": lambda *_: {"state": "ready", "plan_digest": plan}}
    ).run_once()
    assert client.get(path).json()["state"] == "stale"
    inventory = Inventory(journal.path.parent)
    evidence = {"attempt_id": attempt, "plan_digest": plan, "run_id": run}
    for change in (
        {"attempt_id": "old"},
        {"plan_digest": "b" * 64},
        {"run_id": "unrelated"},
        {},
    ):
        with inventory.transaction() as db:
            db.execute(
                "INSERT OR REPLACE INTO snapshots(run,body,ready) VALUES(?,?,1)",
                (run, json.dumps(evidence | change)),
            )
        assert client.get(path).json()["state"] == ("stale" if change else "ready")
    inventory.begin(run)
    body = client.get(path).json()
    assert body["state"] == "stale"
    assert body["operations"][-1]["result"]["state"] == "ready"
    assert not body["paid_launch_enabled"]
