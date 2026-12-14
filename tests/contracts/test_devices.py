"""Exercise the Spark consumer with synthetic observations only."""

import pytest

from ideogram_manager.adapters.spark import DeviceHold, submit_vision, verify_devices

pytestmark = pytest.mark.offline


@pytest.fixture
def routes():
    return {
        role: {
            "device_id": "spark1",
            "alias": f"home-{role}",
            "address": "127.0.0.1",
            "revision": f"{role}-v1",
            "required_bytes": 500,
        }
        for role in ("vision", "encoder")
    }


def observation(role, route):
    return {
        "device_id": route["device_id"],
        "alias": route["alias"],
        "role": role,
        "hardware": "Spark",
        "revision": route["revision"],
        "available_bytes": 1000,
        "authenticated": True,
        "last_check": 100,
    }


def test_both_checks_precede_transmission(routes):
    calls = []

    def probe(role, route):
        calls.append(role)
        return observation(role, route)

    def send(route, image):
        assert calls == ["vision", "encoder"]
        assert route == routes["vision"]
        assert image == b"fixture"
        return "ok"

    assert submit_vision(routes, probe, send, b"fixture", clock=lambda: 110) == "ok"
    status = verify_devices(routes, probe, clock=lambda: 100)
    assert status["encoder"]["available_bytes"] == 1000


@pytest.mark.parametrize("role", ["vision", "encoder"])
@pytest.mark.parametrize(
    "patch",
    [
        {"role": "other"},
        {"revision": "unapproved"},
        {"device_id": "wrong"},
        {"last_check": 0},
        {"last_check": 101},
        {"last_check": float("nan")},
        {"authenticated": False},
        {"authenticated": "yes"},
        {"available_bytes": 499},
        {"hardware": ""},
        {"alias": "other"},
    ],
)
def test_no_image_on_invalid_capability(routes, role, patch):
    def probe(requested, route):
        return observation(requested, route) | (patch if role == requested else {})

    with pytest.raises(DeviceHold, match=role):
        submit_vision(
            routes,
            probe,
            lambda *_: pytest.fail("image transmitted"),
            b"fixture",
            clock=lambda: 100,
        )


@pytest.mark.parametrize(
    "address", ["203.0.113.1", "8.8.8.8", "example.com", "0.0.0.0", "::", "fe80::1"]
)
def test_forbid_unregistered_or_public_addresses(routes, address):
    routes["encoder"]["address"] = address
    with pytest.raises(DeviceHold):
        verify_devices(routes, lambda *_: pytest.fail("sent probe"), clock=lambda: 100)


def test_encoder_does_not_prove_vision(routes):
    del routes["vision"]
    with pytest.raises(DeviceHold, match="vision"):
        verify_devices(routes, observation, clock=lambda: 100)


def test_disconnect_pauses_instead_of_resubmitting(routes):
    attempts = []

    def disconnected(route, image):
        attempts.append(route["alias"])
        raise ConnectionError("private diagnostic")

    with pytest.raises(DeviceHold, match="disconnected"):
        submit_vision(routes, observation, disconnected, b"fixture", clock=lambda: 100)
    assert attempts == ["home-vision"]


def test_expired_while_other_role_was_checked(routes):
    times = iter([100, 135])
    with pytest.raises(DeviceHold, match="vision"):
        verify_devices(routes, observation, clock=lambda: next(times))
