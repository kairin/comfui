import json

import pytest

from ideogram_manager.delivery import Delivery
from ideogram_manager.files import FileLedger

pytestmark = pytest.mark.offline


class MemoryDrive:
    def __init__(self):
        self.files = {}
        self.offline = False

    def inspect(self, path):
        import hashlib

        if self.offline:
            raise OSError("offline")
        if path in self.files:
            data = self.files[path]
            return {
                "id": path,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            }

    def check_space(self, size):
        pass

    def write(self, path, source, size):
        self.files[path] = source.read()

    def promote(self, temp, path, *, previous):
        assert previous is None
        self.files[path] = self.files.pop(temp)


def test_delivery_and_late_followup(private_root):
    drive = MemoryDrive()
    ledger = FileLedger(private_root, "job", "attempt")
    d = Delivery(ledger, drive)
    for i in range(4):
        path = ledger.register("sample", i) / "output.png"
        path.write_bytes(str(i).encode())
        d.closed("sample", i, path.name)
        assert len(drive.files) == i + 1
    with pytest.raises(ValueError):
        d.seal(producers_closed=False)
    receipt = d.seal(producers_closed=True)
    assert len(json.loads(drive.files[receipt["manifest"]])["files"]) == 4
    assert all(r["status"] == "drive_verified" for r in ledger.records())
    assert d.seal(producers_closed=True) == receipt


def test_failed_delivery_preserves_copy(private_root):
    drive = MemoryDrive()
    ledger = FileLedger(private_root, "job", "attempt")
    d = Delivery(ledger, drive)
    path = ledger.register("sample", 1) / "mask.png"
    path.write_bytes(b"content")
    drive.offline = True
    with pytest.raises(OSError):
        d.closed("sample", 1, path.name)
    record = ledger.records()[0]
    assert (
        record["status"] == "pending" and ledger.copy(record).read_bytes() == b"content"
    )
    drive.offline = False
    receipt = d.seal(producers_closed=True)
    drive.files[ledger.records()[0]["drive_id"]] = b"corrupt"
    with pytest.raises(ValueError):
        d.seal(producers_closed=True)
    assert ledger.records()[0]["status"] == "pending"
    assert receipt["manifest"] in drive.files
