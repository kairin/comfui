"""Offline checks of the private manager filesystem boundary."""

import os
import stat

import pytest

from ideogram_manager.storage import atomic_write, opaque_id, redact, safe_child
from ideogram_manager.storage import private_root as make_root

pytestmark = pytest.mark.offline


def test_private_tree_and_unique_identifiers(tmp_path):
    root = make_root(tmp_path / "my runs" / "state")
    assert make_root(root) == root
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert stat.S_IMODE(root.parent.stat().st_mode) == 0o700
    ids = {opaque_id() for _ in range(20)}
    assert len(ids) == 20
    assert all(name.isalnum() and len(name) >= 32 for name in ids)


def test_shared_directory_is_rejected_without_changing_permissions(tmp_path):
    tmp_path.chmod(0o755)
    with pytest.raises(PermissionError):
        make_root(tmp_path)
    assert stat.S_IMODE(tmp_path.stat().st_mode) == 0o755


@pytest.mark.parametrize(
    "relative",
    [
        "",
        ".",
        "..",
        "a/../b",
        "/etc",
        "x//y",
        "C:/x",
        r"..\out",
        "x\x00y",
        "line\nbreak",
    ],
)
def test_bad_relative_paths(private_root, relative):
    with pytest.raises(ValueError):
        safe_child(private_root, relative)


def test_symlinks_cannot_redirect_storage(private_root, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir(mode=0o700)
    (private_root / "escape").symlink_to(outside)
    for relative in ("escape", "escape/file"):
        with pytest.raises(ValueError):
            safe_child(private_root, relative)
        with pytest.raises(ValueError):
            atomic_write(private_root / relative, b"test")
    with pytest.raises(ValueError):
        make_root(private_root / "escape")
    assert not list(outside.iterdir())


def test_replace_fails_without_partial_files(private_root, monkeypatch):
    path = safe_child(private_root, "results/photo 1.png")
    atomic_write(path, b"first")
    atomic_write(path, b"verified")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600

    def fail(*args, **kwargs):
        raise OSError("failed rename")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(OSError):
        atomic_write(path, b"partial")
    assert path.read_bytes() == b"verified"
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize(
    "diagnostic",
    [
        "HF_TOKEN=fixture-marker",
        'CIVITAI_API_KEY="fixture-marker"',
        '{"access_token": "fixture-marker"}',
        "Authorization: Bearer fixture-marker",
        "Cookie: sid=test; id=fixture-marker",
        "https://example.invalid/?sig=fixture-marker",
        "hf_fixture-marker",
        "--token fixture-marker",
        "/home/user/fixture-marker.png",
        "data:image/png;base64,fixture-marker",
        "password='fixture-marker is private'",
    ],
)
def test_redact_diagnostics(diagnostic):
    output = redact("error " + diagnostic)
    assert "fixture-marker" not in output
    assert "error" in output
    assert redact(output) == output


def test_ordinary_diagnostic_unchanged():
    assert redact("chapter 7 timed out") == "chapter 7 timed out"
