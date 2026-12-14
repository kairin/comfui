"""Transactional task identity and producer barrier. This module cannot submit prompts."""

import json
import math
import sqlite3
import time
from collections import Counter
from unicodedata import normalize

from .profiles import digest
from .storage import opaque_id

_STEPS = {
    "preparing": "ready",
    "ready": "submitted",
    "submitted": "running",
    "running": "generated",
}


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("invalid task field")
    return normalize("NFC", value.strip())


def _normalize(task):
    fields = {"source", "references", "selection", "edit", "variant", "seed"}
    if set(task) != fields or not isinstance(task["references"], list):
        raise ValueError("incomplete or unexpected task fields")
    for key in ("variant", "seed"):
        if type(task[key]) is not int or task[key] < 0:
            raise ValueError("invalid variant or seed")
    item = {key: _text(task[key]) for key in ("source", "selection", "edit")}
    item["references"] = [_text(ref) for ref in task["references"]]
    item.update(variant=task["variant"], seed=task["seed"])
    return item


class BatchQueue:
    """One external producer per run. Each unfinished item is also a potential producer.

    Only trusted, approved initial work may enter start/enqueue. A follow-up
    requires a local policy decision and its own remaining output slot.
    Dispatchers must check live grants and deadlines again before submission.
    """

    def __init__(self, journal, *, clock=time.time):
        self.journal = journal
        self.clock = clock
        with journal.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS batches (
                run_id TEXT PRIMARY KEY, output_limit INTEGER NOT NULL, producer_open INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS batch_items (
                item_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES batches(run_id),
                parent TEXT REFERENCES batch_items(item_id), payload TEXT NOT NULL,
                task_key TEXT NOT NULL, variant_key TEXT NOT NULL, state TEXT NOT NULL,
                lease TEXT, lease_until REAL, prompt_id TEXT, reason TEXT,
                UNIQUE(run_id,task_key), UNIQUE(run_id,variant_key), UNIQUE(run_id,prompt_id))""")

    @staticmethod
    def _batch(db, run):
        row = db.execute("SELECT * FROM batches WHERE run_id=?", (run,)).fetchone()
        if row is None:
            raise ValueError("unknown batch")
        return row

    def _append(self, db, run, tasks, *, parent=None, authorize=None):
        batch = self._batch(db, run)
        if parent is None and not batch["producer_open"]:
            raise ValueError("producer is closed")
        remaining = (
            batch["output_limit"]
            - db.execute(
                "SELECT count(*) FROM batch_items WHERE run_id=? AND state!='held'",
                (run,),
            ).fetchone()[0]
        )
        for task in tasks:
            item = _normalize(task)
            reason = None
            if parent and (
                authorize is None or authorize(json.loads(json.dumps(item))) is not True
            ):
                reason = "outside_scope"
            elif remaining <= 0:
                reason = "output_limit"
            else:
                remaining -= 1
            variant = digest({k: v for k, v in item.items() if k != "seed"})
            try:
                db.execute(
                    """INSERT INTO batch_items
                    (item_id,run_id,parent,payload,task_key,variant_key,state,reason)
                    VALUES (?,?,?,?,?,?,?,?)""",
                    (
                        opaque_id(),
                        run,
                        parent,
                        json.dumps(item),
                        digest(item),
                        variant,
                        "held" if reason else "queued",
                        reason,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("duplicate task or variant") from exc

    def start(self, run_id, items, *, limit):
        if (
            not isinstance(items, (list, tuple))
            or not items
            or type(limit) is not int
            or limit <= 0
        ):
            raise ValueError("a nonempty batch and positive limit are required")
        with self.journal.transaction() as db:
            if not db.execute(
                "INSERT OR IGNORE INTO batches VALUES (?,?,1)", (run_id, limit)
            ).rowcount:
                raise ValueError("batch already exists")
            self._append(db, run_id, items)

    def enqueue(self, run_id, items):
        with self.journal.transaction() as db:
            self._append(db, run_id, items)

    def close_producer(self, run_id):
        with self.journal.transaction() as db:
            self._batch(db, run_id)
            db.execute("UPDATE batches SET producer_open=0 WHERE run_id=?", (run_id,))

    @staticmethod
    def _item(row):
        record = dict(row)
        record.update(json.loads(record.pop("payload")))
        return record

    def items(self, run_id):
        with self.journal.transaction(write=False) as db:
            return [
                self._item(row)
                for row in db.execute(
                    "SELECT * FROM batch_items WHERE run_id=? ORDER BY rowid", (run_id,)
                )
            ]

    @staticmethod
    def _expire(db, run, now):
        db.execute(
            """UPDATE batch_items SET state='unknown',lease=NULL,lease_until=NULL,
                    reason='lease_expired' WHERE run_id=? AND lease_until<=?""",
            (run, now),
        )

    def claim(self, run_id, *, ttl=300):
        if not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("invalid lease")
        with self.journal.transaction() as db:
            now = self.clock()
            self._expire(db, run_id, now)
            row = db.execute(
                """UPDATE batch_items SET state='preparing', lease=?, lease_until=?
                WHERE item_id=(SELECT item_id FROM batch_items WHERE run_id=? AND state='queued'
                    ORDER BY rowid LIMIT 1) RETURNING *""",
                (opaque_id(), now + ttl, run_id),
            ).fetchone()
            return self._item(row) if row else None

    def heartbeat(self, run_id, item_id, lease, *, ttl=300):
        if not math.isfinite(ttl) or ttl <= 0:
            raise ValueError("invalid lease")
        with self.journal.transaction() as db:
            now = self.clock()
            return bool(
                db.execute(
                    """UPDATE batch_items SET lease_until=? WHERE run_id=? AND item_id=?
                   AND lease=? AND lease_until>?""",
                    (now + ttl, run_id, item_id, lease, now),
                ).rowcount
            )

    def advance(self, run_id, item_id, lease, state, *, prompt_id=None):
        """Commit submitted intent before dispatch. Bind the prompt only on acknowledgement."""
        if (
            state == "running"
            and (not isinstance(prompt_id, str) or not prompt_id.strip())
        ) or (state != "running" and prompt_id is not None):
            raise ValueError("invalid prompt acknowledgement")
        with self.journal.transaction() as db:
            now = self.clock()
            row = db.execute(
                """SELECT state FROM batch_items
                WHERE run_id=? AND item_id=? AND lease=? AND lease_until>?""",
                (run_id, item_id, lease, now),
            ).fetchone()
            if not row or not (state == "unknown" or _STEPS.get(row["state"]) == state):
                raise ValueError("invalid transition or lease")
            db.execute(
                """UPDATE batch_items SET state=?,prompt_id=coalesce(?,prompt_id),
                lease=CASE WHEN ?='unknown' THEN NULL ELSE lease END,
                lease_until=CASE WHEN ?='unknown' THEN NULL ELSE lease_until END
                WHERE item_id=?""",
                (state, prompt_id, state, state, item_id),
            )

    def settle(self, run_id, item_id, lease, children=(), *, authorize=None):
        """Call after independent verification. A child can only reference this existing parent."""
        with self.journal.transaction() as db:
            if not db.execute(
                """UPDATE batch_items SET state='verified',lease=NULL,lease_until=NULL
                WHERE run_id=? AND item_id=? AND lease=? AND lease_until>? AND state='generated'""",
                (run_id, item_id, lease, self.clock()),
            ).rowcount:
                raise ValueError("unverified parent or stale lease")
            self._append(db, run_id, children, parent=item_id, authorize=authorize)

    def status(self, run_id):
        """Derive counters in one snapshot to prevent drift after rollback or restart."""
        with self.journal.transaction() as db:
            batch = self._batch(db, run_id)
            self._expire(db, run_id, self.clock())
            counts = Counter(
                dict(
                    db.execute(
                        "SELECT state,count(*) FROM batch_items WHERE run_id=? GROUP BY state",
                        (run_id,),
                    )
                )
            )
            active = sum(counts[s] for s in (*_STEPS, "generated"))
            settled = not (
                batch["producer_open"]
                or counts["queued"]
                or counts["unknown"]
                or active
            )
            return {
                "producer_open": bool(batch["producer_open"]),
                "active": active,
                "settled": settled,
                "complete": settled and not counts["held"],
                **{s: counts[s] for s in ("queued", "held", "unknown", "verified")},
            }
