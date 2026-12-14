"""Publish closed revisions through the manager's independent Drive reader."""

from .files import fingerprint
from .staging import _document, _matches, _put


class Delivery:
    def __init__(self, ledger, drive):
        self.ledger = ledger
        self.drive = drive
        self.prefix = f"Results/{ledger.run}/{ledger.attempt}"

    def closed(self, task, iteration, name):
        record = self.ledger.closed(task, iteration, name)
        return self.publish(record)

    def publish(self, record):
        file_id = record["file_id"]
        path = f"{self.prefix}/{file_id}/{record['relative_path']}"
        with self.ledger.transaction() as db:
            db.execute(
                "UPDATE files SET status='pending',drive_id=NULL WHERE file_id=?",
                (file_id,),
            )
        info = self.drive.inspect(path)
        if info is None:
            source = self.ledger.copy(record)
            if fingerprint(source) != record["sha256"]:
                raise ValueError("Invalid recovery source")
            with source.open("rb") as stream:
                info = _put(self.drive, path, stream, record)
        if not _matches(info, record):
            raise ValueError("Conflicting output on Drive")
        with self.ledger.transaction() as db:
            db.execute(
                "UPDATE files SET status='drive_verified',drive_id=? WHERE file_id=?",
                (info["id"], file_id),
            )
        return {
            k: v
            for k, v in record.items()
            if k not in {"local_copy", "status", "drive_id"}
        } | {"path": path, "drive_id": info["id"]}

    def seal(self, *, producers_closed):
        if producers_closed is not True:
            raise ValueError("Wait for all output producers")
        records = self.ledger.rescan()
        if not records:
            raise ValueError("No output evidence")
        verified = [self.publish(r) for r in records]
        if [r["file_id"] for r in self.ledger.records()] != [
            r["file_id"] for r in records
        ]:
            raise ValueError("Inventory changed during verification")
        identity = {
            "schema_version": 1,
            "run_id": self.ledger.run,
            "attempt_id": self.ledger.attempt,
        }
        manifest = f"{self.prefix}/manifest.json"
        digest = _document(self.drive, manifest, identity | {"files": verified})
        receipt = identity | {"manifest": manifest, "sha256": digest}
        _document(self.drive, f"{self.prefix}/receipt.json", receipt)
        return receipt
