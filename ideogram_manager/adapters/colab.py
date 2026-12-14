"""Explicit-target Colab CLI 0.8.1 adapter. Never enabled by importing this module."""

import hashlib
import json
import math
import re
import sqlite3
import subprocess
import tempfile
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from ..journal import ReconciliationRequired
from ..storage import atomic_write, private_root, safe_child
from .rclone import relative

_VERSION = "0.8.1"
_GPUS = {"L4", "G4", "T4", "A100", "H100"}
_LINE = re.compile(
    r"\[(?P<name>\?|[A-Za-z0-9][A-Za-z0-9_.-]*)\] (?P<endpoint>[A-Za-z0-9][A-Za-z0-9_.-]*)"
    r" \| Hardware: (?P<gpu>L4|G4|T4|A100|H100|CPU|V5E1|V6E1)"
    r" \| Shape: (?:Standard|High-RAM) \| Variant: (?P<variant>DEFAULT|GPU|TPU)"
)


def _require(valid, message="Unconfirmed Colab state"):
    if not valid:
        raise ReconciliationRequired(message)


def _lines(text):
    lines = text.splitlines()
    if lines and re.fullmatch(
        r"\[colab\] Pruned [0-9]+ stale local session\(s\)\.", lines[0]
    ):
        lines.pop(0)
    _require(lines)
    return lines


def parse_sessions(text):
    lines = _lines(text)
    if lines == ["[colab] No active sessions found on server."]:
        return {}
    sessions = {}
    names = set()
    for line in lines:
        match = _LINE.fullmatch(line)
        _require(match)
        row = match.groupdict()
        endpoint, name = row["endpoint"], row["name"]
        _require(endpoint not in sessions and (name == "?" or name not in names))
        _require((row["gpu"] in _GPUS) == (row["variant"] == "GPU"))
        sessions[endpoint] = row
        names.add(name)
    # stop -s resolves a local session name before attempting endpoint lookup.
    _require(not names.intersection(sessions), "Endpoint collides with a CLI name")
    return sessions


def parse_usage(text):
    match = re.fullmatch(
        r"Current balance: ([0-9]+\.[0-9]{2}) compute units\n"
        r"Usage rate: ([0-9]+\.[0-9]{2})/hr\nActive assignments: ([0-9]+)\n?",
        text,
    )
    _require(match, "Unknown account usage")
    balance, rate, count = match.groups()
    _require(math.isfinite(float(balance)) and math.isfinite(float(rate)))
    return {"balance": float(balance), "rate": float(rate), "assignments": int(count)}


def invoke_cli(argv, timeout):
    """Live transport for explicit injection only. Never log CLI output."""
    result = subprocess.run(
        argv, capture_output=True, text=True, check=True, timeout=timeout
    )
    return result.stdout


def _remote(path):
    _require(path.startswith("/content/"), "Expected a runtime file")
    return "/content/" + relative(path.removeprefix("/content/"))


def _local(path):
    path = Path(path)
    return safe_child(private_root(path.parent), path.name)


class Colab:
    """The worker supplies a fresh grant check and a trusted argv transport."""

    def __init__(self, journal, *, invoke, authorize, clock=time.time, reserve=30):
        if not 0 < reserve < math.inf:
            raise ValueError("Invalid recovery reserve")
        self.journal = journal
        self.invoke = invoke
        self.authorize = authorize
        self.clock = clock
        self.reserve = reserve
        with journal.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS colab_sessions(
                attempt_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, name TEXT UNIQUE NOT NULL,
                gpu TEXT NOT NULL, endpoint TEXT, observed_gpu TEXT, started REAL NOT NULL,
                deadline REAL NOT NULL, observed REAL, released REAL, version TEXT NOT NULL,
                state TEXT NOT NULL, prior_endpoints TEXT NOT NULL)""")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS colab_one_unresolved
                       ON colab_sessions(run_id) WHERE state!='released'""")

    def _call(self, *args, until=None):
        timeout = 20 if until is None else until - self.clock()
        _require(timeout > 0, "Deadline reached")
        try:
            return self.invoke(["colab", *args], timeout)
        except (OSError, subprocess.SubprocessError, UnicodeError):
            raise ReconciliationRequired("Colab command failed or timed out") from None

    def record(self, attempt_id):
        with self.journal.transaction(write=False) as db:
            row = db.execute(
                "SELECT * FROM colab_sessions WHERE attempt_id=?", (attempt_id,)
            ).fetchone()
            _require(row, "Unknown session intent")
            return dict(row)

    def _mark(self, attempt_id, state, *, endpoint=None, gpu=None):
        now = self.clock()
        with self.journal.transaction() as db:
            db.execute(
                """UPDATE colab_sessions SET state=?, observed=?, released=?,
                       endpoint=coalesce(endpoint,?), observed_gpu=coalesce(?,observed_gpu)
                       WHERE attempt_id=? AND state!='released'""",
                (
                    state,
                    now,
                    now if state == "released" else None,
                    endpoint,
                    gpu,
                    attempt_id,
                ),
            )

    @contextmanager
    def _uncertain(self, attempt_id):
        try:
            yield
        except ReconciliationRequired:
            self._mark(attempt_id, "unknown")
            raise

    def sessions(self, *, until=None):
        return parse_sessions(self._call("sessions", until=until))

    def usage(self, *, until=None):
        return parse_usage(self._call("usage", until=until))

    def allocate(self, run_id, attempt_id, gpu, deadline):
        _require(re.fullmatch("[a-zA-Z0-9_-]{1,64}", attempt_id) and gpu in _GPUS)
        _require(math.isfinite(deadline))
        until = deadline - self.reserve
        name = f"ideogram-{attempt_id}"
        _require(
            self._call("version", until=until).strip() == f"Version: {_VERSION}",
            "Unsupported Colab CLI",
        )
        previous = self.sessions(until=until)
        _require(
            name not in previous and all(x["name"] != name for x in previous.values())
        )
        _require(self.usage(until=until)["balance"] > 0, "Insufficient balance")
        _require(self.authorize(run_id, attempt_id, "launch") is True, "Launch denied")
        try:
            with self.journal.transaction() as db:
                db.execute(
                    """INSERT INTO colab_sessions
                    (run_id,attempt_id,name,gpu,started,deadline,version,state,prior_endpoints)
                    VALUES(?,?,?,?,?,?,?,'requested',?)""",
                    (
                        run_id,
                        attempt_id,
                        name,
                        gpu,
                        self.clock(),
                        deadline,
                        _VERSION,
                        json.dumps(list(previous)),
                    ),
                )
        except sqlite3.IntegrityError:
            raise ReconciliationRequired("Unresolved or reused attempt") from None
        with self._uncertain(attempt_id):
            receipt = self._call("new", "-s", name, "--gpu", gpu, until=until)
            _require(
                receipt.splitlines()
                == [f"[colab] Creating session '{name}'...", "[colab] Session READY."]
            )
            matches = [
                row
                for row in self.sessions(until=until).values()
                if row["name"] == name
            ]
            _require(len(matches) == 1 and matches[0]["endpoint"] not in previous)
            row = matches[0]
            self._mark(
                attempt_id, "identified", endpoint=row["endpoint"], gpu=row["gpu"]
            )
            _require(row["gpu"] == gpu, "Wrong accelerator")
        return self.record(attempt_id)

    def _owned(self, attempt_id, *, recovery=False):
        row = self.record(attempt_id)
        until = row["deadline"] - (0 if recovery else self.reserve)
        _require(row["endpoint"] and row["state"] != "released")
        actual = self.sessions(until=until).get(row["endpoint"])
        _require(
            actual and actual["name"] == row["name"] and actual["gpu"] == row["gpu"]
        )
        return row, until

    def status(self, attempt_id):
        with self._uncertain(attempt_id):
            row, until = self._owned(attempt_id, recovery=True)
            lines = _lines(self._call("status", "-s", row["name"], until=until))
            _require(
                len(lines) == 1
                or (len(lines) == 2 and lines[1].startswith("  Last Execution: "))
            )
            body, _, status = lines[0].partition(" | Status: ")
            match = _LINE.fullmatch(body)
            _require(
                match
                and match["name"] == row["name"]
                and match["endpoint"] == row["endpoint"]
                and match["gpu"] == row["gpu"]
                and match["variant"] == "GPU"
                and re.fullmatch(r"IDLE|BUSY \(.+\)", status)
            )
            self._mark(attempt_id, row["state"])
            return {"endpoint": row["endpoint"], "busy": status != "IDLE"}

    def _action(self, attempt_id, command, *args):
        with self._uncertain(attempt_id):
            row, until = self._owned(attempt_id)
            _require(
                row["state"] == "active"
                or (row["state"] == "identified" and command == "drivemount")
            )
            _require(self.usage(until=until)["balance"] > 0)
            _require(self.authorize(row["run_id"], attempt_id, command) is True)
            self._call(command, "-s", row["name"], *args, until=until)

    def mount(self, attempt_id, *, verify):
        self._action(attempt_id, "drivemount", "/content/drive")
        _require(verify() is True, "Drive probe failed")
        self._mark(attempt_id, "active")

    def upload(self, attempt_id, local, remote):
        source = _local(local)
        _require(source.is_file())
        self._action(attempt_id, "upload", str(source), _remote(remote))

    def execute(self, attempt_id, runner, *, silence=30):
        source = _local(runner)
        _require(
            source.is_file()
            and source.suffix == ".py"
            and type(silence) is int
            and silence > 0
        )
        self._action(attempt_id, "exec", "-f", str(source), "--timeout", str(silence))

    def logs(self, attempt_id, dest):
        path = _local(dest)
        _require(not path.exists() and path.suffix == ".jsonl")
        row, until = self._owned(attempt_id, recovery=True)
        # CLI history may contain code, output or operator responses. Export only
        # session creation records, then project them to non-sensitive metadata.
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder) / "events.jsonl"
            self._call(
                "log",
                "-s",
                row["name"],
                "-t",
                "session_created",
                "-o",
                str(temp),
                until=until,
            )
            _require(temp.is_file())
            try:
                event = json.loads(temp.read_text())
            except (ValueError, OSError):
                raise ReconciliationRequired("Ambiguous session history") from None
            _require(
                isinstance(event, dict)
                and event.get("event_type") == "session_created"
                and event.get("endpoint") == row["endpoint"]
                and event.get("accelerator") == row["gpu"]
            )
            public = {
                key: event[key] for key in ("event_type", "endpoint", "accelerator")
            }
            atomic_write(path, (json.dumps(public) + "\n").encode())

    def download(self, attempt_id, remote, local, digest):
        path = _local(local)
        _require(not path.exists() and re.fullmatch("[a-f0-9]{64}", digest))
        row, until = self._owned(attempt_id, recovery=True)
        with tempfile.TemporaryDirectory(dir=path.parent) as folder:
            temp = Path(folder) / "download"
            self._call(
                "download", "-s", row["name"], _remote(remote), str(temp), until=until
            )
            _require(temp.is_file() and not temp.is_symlink())
            with temp.open("rb") as source:
                _require(
                    hashlib.file_digest(source, "sha256").hexdigest() == digest,
                    "Recovery digest mismatch",
                )
            temp.chmod(0o600)
            temp.rename(path)

    def stop(self, attempt_id):
        """Allow a bounded cleanup attempt even when the work deadline has passed."""
        row = self.record(attempt_id)
        if row["state"] == "released":
            return
        with self._uncertain(attempt_id):
            endpoint = row["endpoint"]
            _require(endpoint)
            listed = self.sessions()
            _require(endpoint in listed and listed[endpoint]["name"] == row["name"])
            self._mark(attempt_id, "stopping")
            # Stop can time out after successfully releasing. Only the server
            # listing below can confirm release, even when the command succeeds.
            with suppress(ReconciliationRequired):
                self._call("stop", "-s", endpoint)
            listed = self.sessions()
            _require(
                endpoint not in listed
                and all(s["name"] != row["name"] for s in listed.values())
            )
            self._mark(attempt_id, "released")
