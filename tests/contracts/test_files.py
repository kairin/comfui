"""Outputs remain recoverable after subsequent overwrites and manager restarts."""

import pytest

from ideogram_manager.files import FileLedger

pytestmark = pytest.mark.offline


def test_snapshot_and_reopen(private_root):
    ledger = FileLedger(private_root, "job", "attempt")
    folder = ledger.register("sample", 1)
    source = folder / "mask.png"
    source.write_bytes(b"first")
    first = ledger.closed("sample", 1, "mask.png")
    assert ledger.closed("sample", 1, "mask.png") == first
    source.write_bytes(b"second")
    second = ledger.closed("sample", 1, "mask.png")
    assert second["revision"] == 2
    assert ledger.copy(first).read_bytes() == b"first"
    other = ledger.register("sample", 2)
    (other / "mask.png").write_bytes(b"second")
    (other / "metadata.json").write_text("{}")
    reopened = FileLedger(private_root, "job", "attempt")
    records = reopened.rescan()
    assert len({r["file_id"] for r in records}) == 4
    assert len(reopened.rescan()) == 4
    assert all(r["status"] == "pending" for r in records)


def test_missing_unsafe_or_full(private_root, monkeypatch):
    ledger = FileLedger(private_root, "job", "attempt")
    with pytest.raises(ValueError):
        ledger.closed("missing", 1, "sample")
    folder = ledger.register("sample", 1)
    with pytest.raises(ValueError):
        ledger.closed("sample", 1, "../outside")
    (folder / "unsafe").symlink_to(private_root)
    with pytest.raises(ValueError):
        ledger.rescan()
    (folder / "sample").write_bytes(b"x")
    from types import SimpleNamespace

    monkeypatch.setattr(
        "ideogram_manager.files.shutil.disk_usage", lambda _: SimpleNamespace(free=0)
    )
    with pytest.raises(OSError):
        ledger.closed("sample", 1, "sample")
    assert not ledger.records()
