"""One local publisher for each managed Drive root, with persistent run snapshots."""

import fcntl
import json
import os
import sqlite3
import time
from contextlib import contextmanager

from .storage import opaque_id, private_root


@contextmanager
def publisher(root):
    """Serialize local publishers across the committed pre-transfer stale marker.

    SQLite cannot keep its transaction lock after commit. The kernel releases
    this lock on process death, while the stale marker survives the crash.
    """
    path = private_root(root) / "inventory.publish.lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("Another inventory publisher is active") from exc
        yield
    finally:
        os.close(fd)


class Inventory:
    def __init__(self, root):
        self.path = private_root(root) / "inventory.sqlite3"
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS assets (
                    key TEXT PRIMARY KEY, revision TEXT, sha TEXT, location TEXT,
                    object_id TEXT, size INTEGER, verified REAL, provider TEXT
                );
                CREATE TABLE IF NOT EXISTS snapshots (
                    run TEXT PRIMARY KEY, body TEXT, ready INTEGER
                );
                CREATE TABLE IF NOT EXISTS uses (
                    run TEXT, key TEXT, PRIMARY KEY(run, key)
                );
                CREATE TABLE IF NOT EXISTS readers (token TEXT PRIMARY KEY, run TEXT);
            """)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        try:
            with db:
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def ready(self, run_id):
        with self.transaction() as db:
            return bool(
                db.execute(
                    "SELECT 1 FROM snapshots WHERE run=? AND ready=1", (run_id,)
                ).fetchone()
            )

    @contextmanager
    def reader(self, run_id):
        """Hold through resource use. A crashed reader requires reconciliation."""
        token = opaque_id()
        with self.transaction() as db:
            row = db.execute(
                "SELECT body FROM snapshots WHERE run=? AND ready=1", (run_id,)
            ).fetchone()
            if row is None:
                raise ValueError("missing or stale readiness")
            db.execute("INSERT INTO readers VALUES (?,?)", (token, run_id))
        try:
            yield json.loads(row["body"])
        finally:
            with self.transaction() as db:
                db.execute("DELETE FROM readers WHERE token=?", (token,))

    def begin(self, run_id):
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM readers WHERE run=?", (run_id,)).fetchone():
                raise ValueError("active reader")
            db.execute("UPDATE snapshots SET ready=0 WHERE run=?", (run_id,))

    @staticmethod
    def _physical_predicate(previous, paths):
        """Return SQL identifying aliases of a managed physical Drive object."""
        clauses = ["key=?"]
        values = []
        if previous is not None:
            if previous["object_id"]:
                clauses.append("object_id=?")
                values.append(previous["object_id"])
            if previous["location"]:
                clauses.append("location=?")
                values.append(previous["location"])
        paths = tuple(dict.fromkeys(paths))
        if paths:
            placeholders = ",".join("?" for _ in paths)
            clauses.append(f"location IN ({placeholders})")
            values.extend(paths)
        return " OR ".join(clauses), values

    @classmethod
    def check_update(cls, db, key, *, previous=None, paths=()):
        """Block replacement through every logical alias of an active object."""
        predicate, values = cls._physical_predicate(previous, paths)
        if db.execute(
            "SELECT 1 FROM uses JOIN readers USING(run) JOIN assets USING(key) "
            f"WHERE {predicate}",
            (key, *values),
        ).fetchone():
            raise ValueError("asset has an active reader")

    @classmethod
    def invalidate(cls, db, key, *, previous=None, paths=()):
        """Fail closed for every run using a physical object about to change."""
        predicate, values = cls._physical_predicate(previous, paths)
        db.execute(
            """UPDATE snapshots SET ready=0 WHERE run IN
            (SELECT run FROM uses JOIN assets USING(key)
             WHERE """
            + predicate
            + ")",
            (key, *values),
        )

    @classmethod
    def publish(cls, db, key, asset, info, *, previous=None, paths=()):
        """Publish the verified replacement after its dependent runs are stale."""
        if previous is not None and (previous["revision"], previous["sha"]) != (
            asset["revision"],
            asset["sha256"],
        ):
            cls.invalidate(db, key, previous=previous, paths=paths)
        db.execute(
            "INSERT OR REPLACE INTO assets VALUES (?,?,?,?,?,?,?,?)",
            (
                key,
                asset["revision"],
                asset["sha256"],
                asset["path"],
                info["id"],
                asset["size"],
                time.time(),
                asset.get("provider", {}).get("kind", "local"),
            ),
        )

    @staticmethod
    def snapshot(db, run_id, keys, report):
        db.execute(
            "INSERT OR REPLACE INTO snapshots VALUES (?,?,1)",
            (run_id, json.dumps(report)),
        )
        db.execute("DELETE FROM uses WHERE run=?", (run_id,))
        db.executemany("INSERT INTO uses VALUES (?,?)", [(run_id, key) for key in keys])
