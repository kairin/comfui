"""Restartable operation worker. Handlers check their lease before side effects."""

import time
from threading import Event, Thread

from .journal import Claim, Journal, ReconciliationRequired


class LeaseLost(Exception):
    """Operation was cancelled, expired or fenced by another worker."""


class Context:
    def __init__(self, journal: Journal, claim: Claim, ttl: float):
        self.journal = journal
        self.claim = claim
        self.run_id = claim.run_id
        self.operation_id = claim.operation_id
        self.deadline = claim.deadline
        self.ttl = ttl
        self._sequence = 0
        self._started = time.monotonic()

    def check_cancelled(self):
        if not self.journal.heartbeat(self.claim, ttl=self.ttl):
            raise LeaseLost

    def emit(self, event: dict):
        self.check_cancelled()
        self.journal.import_event(
            {
                "chapter": self.claim.mode,
                "elapsed_ms": round((time.monotonic() - self._started) * 1000),
                **event,
                "source": "local",
                "schema_version": 1,
                "run_id": self.run_id,
                "attempt_id": self.operation_id,
                "sequence": self._sequence + 1,
            }
        )
        self._sequence += 1

    def maintain(self, done):
        while not done.wait(self.ttl / 3):
            if not self.journal.heartbeat(self.claim, ttl=self.ttl):
                return


class Worker:
    """Run in a process separate from the web app. Only registered modes can execute."""

    def __init__(self, journal: Journal, handlers, *, ttl=30):
        if ttl <= 0:
            raise ValueError("Invalid lease duration")
        self.journal = journal
        self.handlers = dict(handlers)
        self.ttl = ttl

    def run_once(self) -> bool:
        claim = self.journal.claim(ttl=self.ttl)
        if not claim:
            return False
        context = Context(self.journal, claim, self.ttl)
        done = Event()
        heartbeat = Thread(target=context.maintain, args=(done,), daemon=True)
        heartbeat.start()
        try:
            context.check_cancelled()
            result = self.handlers[claim.mode](claim.payload, context)
            if not isinstance(result, dict):
                raise TypeError("Expected a JSON object")
            self.journal.finish(claim, "succeeded", result)
        except (LeaseLost, ReconciliationRequired):
            self.journal.finish(
                claim, "interrupted", {"code": "reconciliation_required"}
            )
        except Exception:  # noqa: BLE001 - intentional worker isolation boundary
            # Never put a handler's raw exception, arguments or traceback into the API.
            self.journal.finish(claim, "failed", {"code": "operation_failed"})
        finally:
            done.set()
            heartbeat.join()
        return True

    def serve(self, stop: Event, *, idle_seconds=0.5):
        while not stop.is_set():
            if not self.run_once():
                stop.wait(idle_seconds)
