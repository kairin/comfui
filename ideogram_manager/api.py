"""Single-operator, loopback-only manager. No external clients at import time."""

import json
import re
import secrets
import sqlite3
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException

from .inventory import Inventory
from .journal import Journal
from .profiles import RunProfile, digest
from .storage import private_root

ORIGIN = "http://127.0.0.1:8765"


def problem(status, code, action="Check the request and current run state."):
    return JSONResponse(
        {
            "code": code,
            "message": code.replace("_", " "),
            "affected_ids": [],
            "retryable": status == 503,
            "next_action": action,
        },
        status_code=status,
    )


def mutate(request, body, callback):
    """Commit replay evidence, revision and queued work in one transaction."""
    key = request.headers.get("idempotency-key", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", key):
        return problem(422, "invalid_idempotency_key")
    fingerprint = digest({"path": request.url.path, "body": body})
    with request.app.state.journal.transaction() as db:
        prior = db.execute("SELECT * FROM replays WHERE key=?", (key,)).fetchone()
        if prior:
            if prior["fingerprint"] != fingerprint:
                return problem(409, "idempotency_conflict")
            return JSONResponse(
                json.loads(prior["response"]), status_code=prior["status"]
            )
        status, result = callback(db)
        if status >= 400:
            return problem(status, result)
        db.execute(
            "INSERT INTO replays VALUES(?,?,?,?)",
            (key, fingerprint, status, json.dumps(result)),
        )
    return JSONResponse(result, status_code=status)


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expected_revision: int = Field(ge=1)
    mode: Literal["validate", "dry_run", "prepare", "execute", "resume"]
    grant_ids: list[str] = Field(default_factory=list)


def _display_state(inventory, run_id, operation):
    """A historical success is not authority for the current inventory."""
    result = operation.get("result") or {}
    state = operation.get("state", "draft")
    if state != "succeeded":
        return state
    if result.get("state") != "ready":
        return result.get("state", state)
    if operation["mode"] != "prepare" or not result.get("plan_digest"):
        return "stale"
    with inventory.transaction() as db:
        row = db.execute(
            "SELECT body FROM snapshots WHERE run=? AND ready=1", (run_id,)
        ).fetchone()
    if row is None:
        return "stale"
    try:
        evidence = json.loads(row["body"])
    except (ValueError, TypeError):
        return "stale"
    expected = {
        "run_id": run_id,
        "plan_digest": result["plan_digest"],
        "attempt_id": operation["operation_id"],
    }
    return (
        "ready"
        if isinstance(evidence, dict)
        and all(evidence.get(k) == v for k, v in expected.items())
        else "stale"
    )


def create_app(
    root: Path,
    token: str,
    *,
    input_sets=("fixture-a",),
    registrations=None,
    devices=("local", "colab-l4", "spark", "rtx5090"),
):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", token):
        raise ValueError(
            "Use a random URL-safe manager token of at least 32 characters"
        )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    journal = Journal(private_root(root) / "manager.sqlite")
    app.state.journal = journal
    inventory = Inventory(root)
    registrations = registrations or {}
    csrf = secrets.token_urlsafe(32)
    with journal.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, profile TEXT NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS replays (
            key TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, status INTEGER NOT NULL,
            response TEXT NOT NULL)""")

    @app.middleware("http")
    async def protect(request: Request, call_next):
        h = request.headers
        if h.get("host") != ORIGIN.split("//")[1] or h.get("origin", ORIGIN) != ORIGIN:
            return problem(403, "invalid_origin")
        if request.method == "GET" and request.url.path == "/":
            return FileResponse(
                Path(__file__).parent / "ui" / "readiness.html",
                headers={
                    "Cache-Control": "no-store",
                    "X-Frame-Options": "DENY",
                    "Referrer-Policy": "no-referrer",
                },
            )
        if not secrets.compare_digest(
            h.get("authorization", "").encode(), ("Bearer " + token).encode()
        ):
            return problem(401, "authentication_required")
        if request.method != "GET" and (
            h.get("origin") != ORIGIN
            or not secrets.compare_digest(
                h.get("x-csrf-token", "").encode(), csrf.encode()
            )
        ):
            return problem(403, "invalid_csrf")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return problem(422, "invalid_request")

    @app.exception_handler(HTTPException)
    async def missing(request, exc):
        return problem(exc.status_code, "request_rejected")

    @app.exception_handler(sqlite3.Error)
    async def unavailable(request, exc):
        return problem(503, "journal_unavailable", "Check workspace storage and retry.")

    @app.get("/v1/session")
    def session():
        return {
            "csrf": csrf,
            "inputs": list(input_sets),
            "prepared_inputs": list(registrations),
        }

    @app.post("/v1/runs")
    def create(request: Request, profile: RunProfile):
        data = profile.model_dump(mode="json")
        if (
            data["workflow"] != "ideogram-person-transfer"
            or data["input_set"] not in input_sets
            or not set(data["devices"]).issubset(devices)
        ):
            return problem(422, "unknown_alias")

        def insert(db):
            run_id = uuid4().hex
            db.execute("INSERT INTO runs VALUES(?,1,?)", (run_id, json.dumps(data)))
            return 201, {"run_id": run_id, "revision": 1, "state": "draft"}

        return mutate(request, data, insert)

    def lookup(run_id):
        with journal.transaction(write=False) as db:
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        return row

    @app.get("/v1/runs")
    def history():
        with journal.transaction(write=False) as db:
            return {
                "runs": [
                    dict(row)
                    for row in db.execute(
                        "SELECT run_id,revision FROM runs ORDER BY rowid DESC"
                    )
                ]
            }

    @app.get("/v1/runs/{run_id}")
    def status(run_id: str):
        row = lookup(run_id)
        operations = journal.operations(run_id)
        latest = operations[-1] if operations else {}
        return {
            "run_id": run_id,
            "revision": row["revision"],
            "profile": json.loads(row["profile"]),
            "state": _display_state(inventory, run_id, latest),
            "operations": operations,
            "paid_launch_enabled": False,
        }

    @app.get("/v1/runs/{run_id}/events")
    def events(run_id: str, after: int = 0):
        lookup(run_id)
        if after < 0:
            return problem(422, "invalid_cursor")
        items = journal.events(run_id, after)
        return {"events": items, "next_cursor": items[-1]["cursor"] if items else after}

    @app.post("/v1/runs/{run_id}/actions")
    def action(run_id: str, request: Request, body: Action):
        def submit(db):
            row = db.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if not row:
                return 404, "unknown_run"
            if row["revision"] != body.expected_revision:
                return 409, "stale_revision"
            profile = json.loads(row["profile"])
            if body.mode in ("execute", "resume") or body.grant_ids:
                return 403, "hosted_execution_disabled"
            config = registrations.get(profile["input_set"])
            if body.mode == "prepare" and not config:
                return 403, "local_configuration_required"
            if db.execute(
                "SELECT 1 FROM operations WHERE run_id=? AND state IN ('queued','running','interrupted')",
                (run_id,),
            ).fetchone():
                return 409, "reconcile_active_operation"
            payload = {
                "profile": profile,
                "mode": body.mode,
                "config_digest": digest(config)
                if config and body.mode == "prepare"
                else None,
            }
            operation = journal.enqueue(db, run_id, body.mode, payload)
            db.execute("UPDATE runs SET revision=revision+1 WHERE run_id=?", (run_id,))
            return 202, {
                "operation_id": operation,
                "revision": row["revision"] + 1,
                "state": "queued",
                "evidence": f"/v1/runs/{run_id}/events",
            }

        return mutate(request, body.model_dump(), submit)

    return app
