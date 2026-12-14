"""Validate private Spark service observations before releasing an image to a transport."""

import math
import re
import time
from ipaddress import ip_address, ip_network

_ROLES = ("vision", "encoder")
_PRIVATE = tuple(
    map(
        ip_network,
        (
            "127.0.0.0/8",
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "::1/128",
            "fc00::/7",
        ),
    )
)


class DeviceHold(ValueError):
    """Pause dependent work until the approved device can be revalidated."""


def _route(role, route):
    if not isinstance(route, dict):
        raise DeviceHold(f"{role} route missing")
    try:
        address = ip_address(route.get("address"))
    except ValueError:
        raise DeviceHold(f"{role} requires a registered private address") from None
    if not any(address in subnet for subnet in _PRIVATE):
        raise DeviceHold(f"{role} requires a private address")
    if any(
        not isinstance(route.get(field), str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", route[field])
        for field in ("alias", "device_id")
    ):
        raise DeviceHold(f"{role} identity unavailable")
    if not isinstance(route.get("revision"), str) or not route["revision"].strip():
        raise DeviceHold(f"{role} requires a pinned revision")
    if type(route.get("required_bytes")) is not int or route["required_bytes"] <= 0:
        raise DeviceHold(f"{role} required capacity unknown")
    return dict(route)


def verify_devices(routes, probe, *, clock=time.time, max_age=30):
    """Probe both roles without payloads. Routes come from the private local registry."""
    locations = {role: _route(role, routes.get(role)) for role in _ROLES}
    if not math.isfinite(max_age) or max_age <= 0:
        raise DeviceHold("invalid observation lifetime")
    status = {}
    for role, route in locations.items():
        try:
            info = probe(role, dict(route))
        except OSError:
            raise DeviceHold(f"{role} disconnected") from None
        if not isinstance(info, dict) or info.get("authenticated") is not True:
            raise DeviceHold(f"{role} unavailable or unauthenticated")
        if info.get("role") != role or any(
            info.get(field) != route[field]
            for field in ("alias", "device_id", "revision")
        ):
            raise DeviceHold(f"{role} device or model mismatch")
        if not isinstance(info.get("hardware"), str) or not info["hardware"].strip():
            raise DeviceHold(f"{role} hardware unknown")
        if (
            type(info.get("available_bytes")) is not int
            or info["available_bytes"] < route["required_bytes"]
        ):
            raise DeviceHold(f"{role} capacity insufficient")
        status[role] = {
            name: info.get(name)
            for name in (
                "device_id",
                "alias",
                "role",
                "hardware",
                "revision",
                "available_bytes",
                "authenticated",
                "last_check",
            )
        }
        now = clock()
        for checked, evidence in status.items():
            stamp = evidence["last_check"]
            if type(stamp) not in (int, float) or not 0 <= now - stamp <= max_age:
                raise DeviceHold(f"{checked} observation stale")
    return status


def submit_vision(routes, probe, send, image, **checks):
    """Use the same validated route even if the registry changes during discovery."""
    selected = {role: _route(role, routes.get(role)) for role in _ROLES}
    verify_devices(selected, probe, **checks)
    try:
        return send(selected["vision"], image)
    except OSError:
        raise DeviceHold(
            "vision disconnected, reconcile submission before retry"
        ) from None
