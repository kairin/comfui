import hashlib

import pytest
from pydantic import ValidationError

from ideogram_manager.profiles import Mode, RunProfile, RunSnapshot, digest, transition

pytestmark = pytest.mark.offline

BODY = {
    "profile": "colab",
    "workflow": "ideogram-person-transfer",
    "input_set": "fixture-a",
    "devices": ["colab-l4"],
    "seed": 42,
    "variants": 2,
}


def test_profile_defaults_and_immutable_devices():
    raw = {**BODY, "devices": ["colab-l4"]}
    profile = RunProfile(**raw)
    raw["devices"].append("other")
    assert profile.model_dump(mode="json") == {
        **BODY,
        "lookahead": 3,
        "keep_alive": False,
    }
    assert profile.devices == ("colab-l4",)
    with pytest.raises(ValidationError):
        profile.keep_alive = True


@pytest.mark.parametrize(
    "invalid",
    [
        {"input_set": "../foo"},
        {"workflow": "/etc/passwd"},
        {"workflow": "abc\n"},
        {"profile": "remote"},
        {"devices": []},
        {"devices": ["a", "a"]},
        {"devices": ["https://a"]},
        {"devices": "foo"},
        {"seed": True},
        {"seed": -1},
        {"variants": 0},
        {"variants": "3"},
        {"lookahead": 0},
        {"lookahead": 9},
        {"mode": "execute"},
        {"keep_alive": 1},
        {"token": "fixture"},
    ],
)
def test_reject_invalid_creation(invalid):
    with pytest.raises(ValidationError):
        RunProfile(**(BODY | invalid))


def test_digest_is_canonical_utf8_json():
    assert (
        digest({"b": "é", "a": 1})
        == hashlib.sha256('{"a":1,"b":"é"}'.encode()).hexdigest()
    )
    with pytest.raises(ValueError):
        digest({"bad": float("nan")})
    with pytest.raises(TypeError):
        digest({"nested": {1: "bad"}})


def test_run_snapshot_binds_content_and_budget():
    settings = {"models": ["pinned"], "inputs": ["sample"]}
    args = {
        "run_id": "job-1",
        "revision": 1,
        "profile_revision": 1,
        "mode": Mode.PREPARE,
        "profile": RunProfile(**BODY),
        "notebook_hash": "a" * 64,
        "graph_hash": "b" * 64,
        "budget_seconds": 120,
        "deadline": 1800000120,
        "state": "preparing",
    }
    original = RunSnapshot.capture(**args, settings=settings)
    settings["models"].append("changed")
    assert (
        original.plan_digest
        != RunSnapshot.capture(**args, settings=settings).plan_digest
    )
    settings["models"].pop()
    assert (
        original.plan_digest
        == RunSnapshot.capture(**args, settings=settings).plan_digest
    )
    assert (
        original.plan_digest
        != RunSnapshot.capture(
            **(args | {"budget_seconds": 121}), settings=settings
        ).plan_digest
    )
    assert (
        original.plan_digest
        == RunSnapshot.capture(
            **(args | {"deadline": 1800000220}), settings=settings
        ).plan_digest
    )


def test_run_transition_guards():
    assert transition("ready", "authorized") == "authorized"
    assert transition("running", "reconciling") == "reconciling"
    assert transition("interrupted", "reconciling") == "reconciling"
    for source, target in [
        ("draft", "running"),
        ("ready", "running"),
        ("cancelled", "running"),
        ("unknown", "ready"),
    ]:
        with pytest.raises(ValueError):
            transition(source, target)
