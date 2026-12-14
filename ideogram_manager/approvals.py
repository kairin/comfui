"""Durable, one-submission-at-a-time grants. The worker supplies verified evidence.

Use the journal's write transaction for both consume() and intent recording.
Never take Readiness, elapsed time, verified move receipts or computed task
and follow-up digests directly from the browser.
"""

import math
import re
import sqlite3
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .journal import Journal
from .profiles import Alias, Fingerprint
from .storage import opaque_id


class _Strict(BaseModel):
    model_config = ConfigDict(
        strict=True, frozen=True, extra="forbid", allow_inf_nan=False
    )


class Readiness(_Strict):
    run_id: Alias
    revision: int = Field(ge=1)
    digest: Fingerprint
    destination: Alias
    budget_seconds: int = Field(gt=0)
    fresh: bool


class Move(_Strict):
    source_id: Alias
    source_sha256: Fingerprint
    target_id: Alias
    target_sha256: Fingerprint


class GrantRequest(_Strict):
    action: Literal["launch", "preview", "batch", "move"]
    revision: int = Field(ge=1)
    digest: Fingerprint
    destination: Alias
    count: int = Field(gt=0)
    budget_seconds: int = Field(gt=0)
    expiry: float = Field(gt=0)
    decision: Literal["explicit", "policy"] = "explicit"
    task_digests: tuple[Fingerprint, ...] = ()
    followup_rules: tuple[Fingerprint, ...] = ()
    move: Move | None = None

    @field_validator("task_digests", "followup_rules", mode="before")
    @classmethod
    def from_list(cls, values):
        return tuple(values) if isinstance(values, list) else values

    @model_validator(mode="after")
    def check_scope(self):
        if self.action != "batch" and self.count != 1:
            raise ValueError("only batch grants allow multiple submissions")
        if self.action != "batch" and self.followup_rules:
            raise ValueError("follow-ups require batch consent")
        if self.action in ("launch", "move") and self.decision != "explicit":
            raise ValueError("launch and original moves require explicit consent")
        if (self.action == "move") != (self.move is not None):
            raise ValueError("original moves require a separate exact scope")
        if self.move and (
            self.move.source_id == self.move.target_id
            or self.move.source_sha256 != self.move.target_sha256
        ):
            raise ValueError("move target must be a distinct verified copy")
        if len(set(self.task_digests)) != len(self.task_digests) or len(
            set(self.followup_rules)
        ) != len(self.followup_rules):
            raise ValueError("duplicate grant scope")
        if self.action in ("preview", "batch"):
            if not self.task_digests or len(self.task_digests) > self.count:
                raise ValueError("invalid task count")
        elif self.task_digests:
            raise ValueError("task identities require generation consent")
        return self


class Approvals:
    def __init__(self, journal: Journal, clock=time.time):
        self.journal = journal
        self.clock = clock
        with journal.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS grants (
                grant_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, actor TEXT NOT NULL,
                scope TEXT NOT NULL, issued REAL NOT NULL, revoked REAL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS grant_uses (
                run_id TEXT NOT NULL, submission_id TEXT NOT NULL,
                grant_id TEXT NOT NULL REFERENCES grants, task_digest TEXT, used REAL NOT NULL,
                parent_submission_id TEXT, followup_rule TEXT,
                PRIMARY KEY(run_id, submission_id), UNIQUE(grant_id,task_digest))""")
            db.execute("""CREATE TABLE IF NOT EXISTS cancelled_runs (
                run_id TEXT PRIMARY KEY, cancelled REAL NOT NULL)""")

    def _check(self, db, current, request):
        now = self.clock()
        if (
            not math.isfinite(now)
            or now >= request.expiry
            or not current.fresh
            or current.revision != request.revision
            or current.digest != request.digest
            or current.destination != request.destination
            or current.budget_seconds != request.budget_seconds
            or db.execute(
                "SELECT 1 FROM cancelled_runs WHERE run_id=?", (current.run_id,)
            ).fetchone()
        ):
            raise PermissionError("stale, expired or cancelled approval")
        return now

    def issue(
        self, db, *, actor: str, current: Readiness, request: GrantRequest
    ) -> str:
        if not isinstance(actor, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,128}", actor
        ):
            raise PermissionError("authenticated actor required")
        now = self._check(db, current, request)
        key = opaque_id()
        db.execute(
            "INSERT INTO grants VALUES(?,?,?,?,?,NULL)",
            (key, current.run_id, actor, request.model_dump_json(), now),
        )
        return key

    def consume(
        self,
        db,
        *,
        grant_id: str,
        current: Readiness,
        action: str,
        submission_id: str,
        elapsed_seconds: float,
        task_digest=None,
        followup_rule=None,
        parent_submission_id=None,
        verified_move=None,
    ):
        """Reserve one intent atomically. A replay requires reconciliation."""
        entry = db.execute(
            """SELECT scope,issued FROM grants
                    WHERE grant_id=? AND run_id=? AND revoked IS NULL""",
            (grant_id, current.run_id),
        ).fetchone()
        if not entry:
            raise PermissionError("missing or revoked approval")
        grant = GrantRequest.model_validate_json(entry["scope"])
        now = self._check(db, current, grant)
        if (
            action != grant.action
            or now < entry["issued"]
            or type(elapsed_seconds) not in (int, float)
            or not math.isfinite(elapsed_seconds)
            or not 0 <= elapsed_seconds < grant.budget_seconds
            or not isinstance(submission_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", submission_id)
        ):
            raise PermissionError("action, time or budget mismatch")
        if grant.move:
            if verified_move != grant.move.model_dump():
                raise PermissionError(
                    "move requires exact verified destination evidence"
                )
        elif verified_move is not None:
            raise PermissionError("unexpected move evidence")
        if action in ("preview", "batch"):
            if not isinstance(task_digest, str) or not re.fullmatch(
                "[a-f0-9]{64}", task_digest
            ):
                raise PermissionError("invalid task identity")
            if followup_rule is not None or parent_submission_id is not None:
                if (
                    followup_rule not in grant.followup_rules
                    or not isinstance(parent_submission_id, str)
                    or not db.execute(
                        "SELECT 1 FROM grant_uses WHERE grant_id=? AND submission_id=?",
                        (grant_id, parent_submission_id),
                    ).fetchone()
                ):
                    raise PermissionError("unapproved follow-up")
            elif task_digest not in grant.task_digests:
                raise PermissionError("task outside approval scope")
        elif any(
            value is not None
            for value in (task_digest, followup_rule, parent_submission_id)
        ):
            raise PermissionError("unexpected task scope")
        count = db.execute(
            "SELECT count(*) FROM grant_uses WHERE grant_id=?", (grant_id,)
        ).fetchone()[0]
        if count >= grant.count:
            raise PermissionError("approval exhausted")
        try:
            db.execute(
                "INSERT INTO grant_uses VALUES(?,?,?,?,?,?,?)",
                (
                    current.run_id,
                    submission_id,
                    grant_id,
                    task_digest,
                    now,
                    parent_submission_id,
                    followup_rule,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise PermissionError("submission already reserved") from exc

    def revoke(self, db, grant_id):
        db.execute(
            "UPDATE grants SET revoked=? WHERE grant_id=? AND revoked IS NULL",
            (self.clock(), grant_id),
        )

    def cancel(self, db, run_id):
        now = self.clock()
        db.execute("INSERT OR IGNORE INTO cancelled_runs VALUES(?,?)", (run_id, now))
        db.execute(
            "UPDATE grants SET revoked=? WHERE run_id=? AND revoked IS NULL",
            (now, run_id),
        )
        self.journal.cancel(db, run_id)
