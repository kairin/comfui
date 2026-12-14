"""One SQLite journal per local manager. No network services are started here."""

import json
import math
import re
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from .storage import redact


class ReconciliationRequired(Exception):
    """Evidence is missing or ambiguous. Do not re-submit automatically."""


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sanitize(value):
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {
            key: _sanitize(item)
            for key, item in value.items()
            if not re.search(
                r"password|secret|api[_-]?key|authorization|cookie|token$",
                key,
                re.IGNORECASE,
            )
        }
    if isinstance(value, list):
        return [_sanitize(item) for item in value]
    return value


@dataclass(frozen=True)
class Claim:
    operation_id: str
    run_id: str
    mode: str
    payload: dict
    token: str
    deadline: float | None


class Journal:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS operations (
                operation_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, mode TEXT NOT NULL,
                payload TEXT NOT NULL, deadline REAL, state TEXT NOT NULL DEFAULT 'queued',
                token TEXT, lease_until REAL, cancelled INTEGER DEFAULT 0, result TEXT
            )""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_active_worker
                          ON operations(run_id) WHERE state='running'""")
            db.execute("""CREATE TABLE IF NOT EXISTS events (
                cursor INTEGER PRIMARY KEY, run_id TEXT NOT NULL, attempt_id TEXT NOT NULL,
                sequence INTEGER NOT NULL, body TEXT NOT NULL, UNIQUE(attempt_id, sequence)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS receipts (
                receipt_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, body TEXT NOT NULL
            )""")

    @contextmanager
    def transaction(self, *, write=True):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    def enqueue(self, db, run_id, mode, payload, *, deadline=None):
        if deadline is not None and not math.isfinite(deadline):
            raise ValueError("Invalid deadline")
        operation_id = uuid4().hex
        db.execute(
            """INSERT INTO operations(operation_id,run_id,mode,payload,deadline)
                      VALUES(?,?,?,?,?)""",
            (operation_id, run_id, mode, _json(payload), deadline),
        )
        return operation_id

    def cancel(self, db, run_id):
        db.execute(
            """UPDATE operations SET cancelled=1,
                      state=CASE WHEN state='queued' THEN 'cancelled' ELSE state END
                      WHERE run_id=? AND state IN ('queued','running')""",
            (run_id,),
        )

    def operations(self, run_id):
        with self.transaction(write=False) as db:
            return [
                dict(row, result=json.loads(row["result"]) if row["result"] else None)
                for row in db.execute(
                    """SELECT operation_id,mode,state,result FROM operations
                                           WHERE run_id=? ORDER BY rowid""",
                    (run_id,),
                )
            ]

    def claim(self, *, ttl=30, now=None):
        """Fence stale holders and leave uncertain runs for explicit reconciliation."""
        with self.transaction() as db:
            now = time.time() if now is None else now
            db.execute(
                """UPDATE operations SET state='interrupted',token=NULL
                          WHERE state='running' AND lease_until<=?""",
                (now,),
            )
            db.execute(
                """UPDATE operations SET state='expired'
                          WHERE state='queued' AND deadline<=?""",
                (now,),
            )
            row = db.execute("""SELECT * FROM operations AS o WHERE state='queued'
                        AND NOT EXISTS (SELECT 1 FROM operations AS a WHERE a.run_id=o.run_id
                                        AND a.state IN ('running','interrupted'))
                        ORDER BY rowid LIMIT 1""").fetchone()
            if not row:
                return None
            token = uuid4().hex
            db.execute(
                """UPDATE operations SET state='running',token=?,lease_until=?
                          WHERE operation_id=?""",
                (token, now + ttl, row["operation_id"]),
            )
            return Claim(
                row["operation_id"],
                row["run_id"],
                row["mode"],
                json.loads(row["payload"]),
                token,
                row["deadline"],
            )

    def heartbeat(self, claim, *, ttl=30, now=None):
        with self.transaction() as db:
            now = time.time() if now is None else now
            return bool(
                db.execute(
                    """UPDATE operations SET lease_until=?
                WHERE operation_id=? AND token=? AND state='running' AND lease_until>?
                AND cancelled=0 AND (deadline IS NULL OR deadline>?)""",
                    (now + ttl, claim.operation_id, claim.token, now, now),
                ).rowcount
            )

    def finish(self, claim, state, result, *, now=None):
        if state not in {"succeeded", "failed", "interrupted"}:
            raise ValueError("Invalid settlement")
        with self.transaction() as db:
            now = time.time() if now is None else now
            return bool(
                db.execute(
                    """UPDATE operations SET state=CASE
                   WHEN cancelled THEN 'cancelled' WHEN deadline<=? THEN 'expired' ELSE ? END,
                   token=NULL, result=? WHERE operation_id=? AND token=?
                   AND state='running' AND lease_until>?""",
                    (
                        now,
                        state,
                        _json(_sanitize(result)),
                        claim.operation_id,
                        claim.token,
                        now,
                    ),
                ).rowcount
            )

    def import_event(self, event):
        if not isinstance(event, dict):
            raise ValueError("Invalid event")  # noqa: TRY004
        run, attempt, seq = (
            event.get("run_id"),
            event.get("attempt_id"),
            event.get("sequence"),
        )
        if (
            event.get("schema_version") != 1
            or type(seq) is not int
            or seq < 1
            or not isinstance(run, str)
            or not run
            or not isinstance(attempt, str)
            or not attempt
            or not isinstance(event.get("state"), str)
            or not event["state"]
        ):
            raise ValueError("Invalid event")
        body = _json(_sanitize(event))
        with self.transaction() as db:
            last = db.execute(
                """SELECT run_id,sequence FROM events WHERE attempt_id=?
                               ORDER BY sequence DESC LIMIT 1""",
                (attempt,),
            ).fetchone()
            if last and last["run_id"] != run:
                raise ReconciliationRequired("Attempt belongs to another run")
            expected = last["sequence"] + 1 if last else 1
            if seq < expected:
                old = db.execute(
                    "SELECT body FROM events WHERE attempt_id=? AND sequence=?",
                    (attempt, seq),
                ).fetchone()
                if old and old["body"] == body:
                    return False
                raise ReconciliationRequired("Event conflicts with stored evidence")
            if seq != expected:
                raise ReconciliationRequired("Event sequence gap")
            db.execute(
                "INSERT INTO events(run_id,attempt_id,sequence,body) VALUES(?,?,?,?)",
                (run, attempt, seq, body),
            )
            return True

    def events(self, run_id, after=0):
        with self.transaction(write=False) as db:
            return [
                dict(json.loads(row["body"]), cursor=row["cursor"])
                for row in db.execute(
                    """SELECT cursor,body FROM events
                    WHERE run_id=? AND cursor>? ORDER BY cursor""",
                    (run_id, after),
                )
            ]

    def import_receipt(self, receipt):
        """Record claims as evidence only. Verification of the actual files is separate."""
        if not isinstance(receipt, dict):
            raise ValueError("Invalid receipt")  # noqa: TRY004
        key, run = receipt.get("receipt_id"), receipt.get("run_id")
        ids = receipt.get("expected_file_ids")
        digest = receipt.get("digest")
        if (
            receipt.get("schema_version") != 1
            or not isinstance(key, str)
            or not key
            or not isinstance(run, str)
            or not run
            or not isinstance(receipt.get("attempt_id"), str)
            or not receipt.get("attempt_id")
            or not all(
                isinstance(value, str) and value
                for value in (receipt.get("item_id") or receipt.get("chapter"),)
            )
            or not isinstance(digest, str)
            or not re.fullmatch("[0-9a-f]{64}", digest)
            or not isinstance(ids, list)
            or not all(isinstance(file_id, str) and file_id for file_id in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("Invalid receipt")
        body = _json(_sanitize(receipt))
        with self.transaction() as db:
            old = db.execute(
                "SELECT body FROM receipts WHERE receipt_id=?", (key,)
            ).fetchone()
            if old:
                if old["body"] != body:
                    raise ReconciliationRequired(
                        "Receipt conflicts with stored evidence"
                    )
                return False
            db.execute("INSERT INTO receipts VALUES(?,?,?)", (key, run, body))
            return True

    def receipts(self, run_id):
        with self.transaction(write=False) as db:
            return [
                json.loads(row["body"])
                for row in db.execute(
                    "SELECT body FROM receipts WHERE run_id=? ORDER BY rowid", (run_id,)
                )
            ]

    def reconcile(self, operation_id, *, outcome, evidence_ref):
        """Settle a fenced operation only after an independent reconciliation.

        The caller checks remote evidence. Never create a new submission here.
        """
        if outcome not in {"succeeded", "failed", "cancelled"} or not evidence_ref:
            raise ReconciliationRequired("Unconfirmed operation outcome")
        with self.transaction() as db:
            changed = db.execute(
                """UPDATE operations SET state=?, result=?
                   WHERE operation_id=? AND state='interrupted'""",
                (outcome, _json({"evidence_ref": redact(evidence_ref)}), operation_id),
            )
            if not changed.rowcount:
                raise ReconciliationRequired("Expected an interrupted operation")
