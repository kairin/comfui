"""The local control plane must reject invalid requests before queueing work."""

import pytest
from fastapi.testclient import TestClient

from ideogram_manager.api import create_app

ORIGIN = "http://127.0.0.1:8765"
AUTH = {"Authorization": "Bearer " + "a" * 48}
PROFILE = {
    "profile": "local",
    "workflow": "ideogram-person-transfer",
    "input_set": "fixture-a",
    "devices": ["local"],
    "seed": 42,
    "variants": 2,
}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "manager", "a" * 48), base_url=ORIGIN) as app:
        yield app


def headers(client, key="one"):
    csrf = client.get("/v1/session", headers=AUTH).json()["csrf"]
    return {**AUTH, "Origin": ORIGIN, "X-CSRF-Token": csrf, "Idempotency-Key": key}


def test_identity_and_origin(client):
    assert client.get("/v1/session").status_code == 401
    h = headers(client)
    for extra in (
        {"Origin": "https://untrusted.invalid"},
        {"X-CSRF-Token": "bad"},
        {"Host": "external.invalid"},
    ):
        assert (
            client.post("/v1/runs", json=PROFILE, headers=h | extra).status_code == 403
        )
    assert client.post("/v1/runs", json=PROFILE, headers=AUTH).status_code == 403


def test_safe_errors(client):
    h = headers(client)
    for data in (
        {"input_set": "../private"},
        {"devices": ["https://external.invalid"]},
        {"lookahead": 9},
        {"secret": "synthetic-private-value"},
        {"seed": True},
    ):
        r = client.post("/v1/runs", json=PROFILE | data, headers=h)
        assert r.status_code == 422
        assert "synthetic-private-value" not in r.text
        assert {
            "code",
            "message",
            "retryable",
            "next_action",
            "affected_ids",
        } <= r.json().keys()


def test_durable_replay_and_conflict(client):
    h = headers(client)
    first = client.post("/v1/runs", json=PROFILE, headers=h)
    assert first.status_code == 201
    assert client.post("/v1/runs", json=PROFILE, headers=h).json() == first.json()
    assert (
        client.post("/v1/runs", json=PROFILE | {"seed": 8}, headers=h).status_code
        == 409
    )
    assert (
        client.post(
            "/v1/runs", json=PROFILE, headers=h | {"Idempotency-Key": ""}
        ).status_code
        == 422
    )
