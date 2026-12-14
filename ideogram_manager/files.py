"""Private closed-file snapshots for registered workflow writers."""

import hashlib
import os
import re
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .storage import opaque_id, private_root, safe_child


def _label(value):
    if not isinstance(value, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,128}", value):
        raise ValueError("Invalid output identity")
    return value


def fingerprint(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


class FileLedger:
    """Writers must call closed before replacing any file and rescan at barriers."""

    def __init__(
        self, root: Path, run_id: str, attempt_id: str, *, reserve_bytes=64 * 1024**2
    ):
        self.run = _label(run_id)
        self.attempt = _label(attempt_id)
        self.root = private_root(
            private_root(root) / "outputs" / self.run / self.attempt
        )
        self.copies = private_root(self.root / "versions")
        self.reserve = reserve_bytes
        with self.transaction() as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS writers(task TEXT, iteration INTEGER, PRIMARY KEY(task,iteration))"
            )
            db.execute("""CREATE TABLE IF NOT EXISTS files(
            file_id TEXT PRIMARY KEY, run_id TEXT, attempt_id TEXT, task TEXT,
            iteration INTEGER, relative_path TEXT, revision INTEGER, size INTEGER,
            sha256 TEXT, status TEXT DEFAULT 'pending', drive_id TEXT, local_copy TEXT,
            UNIQUE(task, iteration, relative_path, revision))""")

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.root / "ledger.sqlite", timeout=30)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def _folder(self, task, iteration):
        if type(iteration) is not int or iteration < 0:
            raise ValueError("Invalid iteration")
        return safe_child(self.root, f"writers/{_label(task)}/{iteration}")

    def register(self, task, iteration):
        path = private_root(self._folder(task, iteration))
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO writers VALUES(?,?)", (task, iteration))
        return path

    def records(self):
        with self.transaction() as db:
            return [dict(r) for r in db.execute("SELECT * FROM files ORDER BY rowid")]

    def copy(self, record):
        return safe_child(self.copies, _label(record["file_id"]))

    def closed(self, task, iteration, name):
        source = safe_child(self._folder(task, iteration), name)
        with self.transaction() as db:
            if not db.execute(
                "SELECT 1 FROM writers WHERE task=? AND iteration=?", (task, iteration)
            ).fetchone():
                raise ValueError("Unregistered writer")
            if not source.is_file():
                raise ValueError("Expected a regular file")
            previous = db.execute(
                """SELECT * FROM files WHERE task=? AND iteration=?
                AND relative_path=? ORDER BY revision DESC LIMIT 1""",
                (task, iteration, name),
            ).fetchone()
            before = source.stat()
            sha = fingerprint(source)
            if previous and previous["sha256"] == sha:
                existing = dict(previous)
                if fingerprint(self.copy(existing)) != sha:
                    raise OSError("Damaged recovery copy")
                return existing
            if shutil.disk_usage(self.copies).free < before.st_size + self.reserve:
                raise OSError("Pause writers until recovery storage is available")
            file_id = opaque_id()
            target = self.copies / file_id
            with source.open("rb") as src, target.open("xb") as dst:
                shutil.copyfileobj(src, dst, 1024**2)
                dst.flush()
                os.fsync(dst.fileno())
            after = source.stat()
            if (before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_ino,
                after.st_size,
                after.st_mtime_ns,
            ) or fingerprint(target) != sha:
                raise OSError("Output changed during capture")
            revision = previous["revision"] + 1 if previous else 1
            db.execute(
                """INSERT INTO files(file_id,run_id,attempt_id,task,iteration,
                relative_path,revision,size,sha256) VALUES(?,?,?,?,?,?,?,?,?)""",
                (
                    file_id,
                    self.run,
                    self.attempt,
                    task,
                    iteration,
                    name,
                    revision,
                    before.st_size,
                    sha,
                ),
            )
            return dict(
                db.execute("SELECT * FROM files WHERE file_id=?", (file_id,)).fetchone()
            )

    def rescan(self):
        with self.transaction() as db:
            writers = db.execute("SELECT * FROM writers").fetchall()
        for task, iteration in writers:
            folder = self._folder(task, iteration)
            if not folder.is_dir():
                raise ValueError("Writer directory missing")
            for entry in sorted(folder.rglob("*")):
                if entry.is_symlink():
                    raise ValueError("Unregistered output link")
                if not entry.is_dir():
                    self.closed(task, iteration, entry.relative_to(folder).as_posix())
        return self.records()
