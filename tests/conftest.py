"""Offline test defaults. Live tests must be selected explicitly with -m live."""

import inspect
import os

import pytest


class ManualClock:
    def __init__(self):
        self.now = 1_800_000_000.0

    def __call__(self):
        return self.now

    def advance(self, seconds):
        if seconds < 0:
            raise ValueError("clock cannot go backwards")
        self.now += seconds


@pytest.fixture
def clock():
    """Inject into workers so timeout tests never need to sleep."""
    return ManualClock()


@pytest.fixture
def private_root(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    return root


@pytest.fixture
def synthetic_credentials():
    return {"HF_TOKEN": "fixture-hf-only", "CIVITAI_API_KEY": "fixture-civitai-only"}


def _install_guards(patch=setattr):
    """Also loaded by sitecustomize in each local Python kernel."""
    import ipaddress
    import os
    import socket
    import subprocess

    def check_address(address):
        if not isinstance(address, tuple):
            return  # Unix socket
        host = address[0]
        if host == "localhost":
            return
        try:
            if ipaddress.ip_address(host).is_loopback:
                return
        except ValueError:
            pass
        raise AssertionError("external network is disabled in offline tests")

    def guarded_connect(original):
        def connect(sock, address):
            check_address(address)
            return original(sock, address)

        return connect

    original_lookup = socket.getaddrinfo

    def lookup(host, *args, **kwargs):
        if host is not None:
            check_address((host,))
        return original_lookup(host, *args, **kwargs)

    original_start = subprocess.Popen.__init__

    def start(process, args, *pos, **kwargs):
        if isinstance(args, (tuple, list)) and args and not kwargs.get("shell"):
            program = os.path.basename(os.fsdecode(kwargs.get("executable") or args[0]))
            if program.startswith("python") or (
                program == "uname" and list(args[1:]) == ["-p"]
            ):
                return original_start(process, args, *pos, **kwargs)
        raise AssertionError("use a fake subprocess adapter in offline tests")

    patch(socket, "getaddrinfo", lookup)
    for method in ("connect", "connect_ex"):
        patch(socket.socket, method, guarded_connect(getattr(socket.socket, method)))
    patch(subprocess.Popen, "__init__", start)


@pytest.fixture(autouse=True)
def offline_environment(request, tmp_path, monkeypatch):
    if request.node.get_closest_marker("live"):
        return
    home = request.getfixturevalue("private_root")
    for key in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HF_HOME", "TMPDIR"):
        monkeypatch.setenv(key, str(home))
    for key in (
        "HF_TOKEN",
        "CIVITAI_API_KEY",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "RCLONE_CONFIG",
        "JUPYTER_CONFIG_DIR",
        "JUPYTER_RUNTIME_DIR",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    guard_dir = tmp_path / "offline"
    guard_dir.mkdir(mode=0o700)
    (guard_dir / "sitecustomize.py").write_text(
        inspect.getsource(_install_guards) + "\n_install_guards()\n"
    )
    monkeypatch.setenv("PYTHONPATH", str(guard_dir), prepend=os.pathsep)
    _install_guards(monkeypatch.setattr)
