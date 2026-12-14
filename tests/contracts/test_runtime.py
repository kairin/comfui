"""Offline argv fixtures modeled on google-colab-cli 0.8.1 command formatters."""

import subprocess
from hashlib import sha256
from pathlib import Path

import pytest

from ideogram_manager.adapters.colab import Colab, parse_sessions, parse_usage
from ideogram_manager.journal import Journal, ReconciliationRequired

NAME = "ideogram-a1"
OTHER = "[another] ep-other | Hardware: T4 | Shape: Standard | Variant: GPU"
OWN = f"[{NAME}] ep-1 | Hardware: L4 | Shape: High-RAM | Variant: GPU"
USAGE = "Current balance: 100.25 compute units\nUsage rate: 2.50/hr\nActive assignments: 1\n"


class Fake:
    def __init__(self):
        self.calls = []
        self.listing = OTHER
        self.gpu = "L4"
        self.fail = None
        self.version = "0.8.1"
        self.usage = USAGE
        self.sticky = False

    def __call__(self, argv, timeout):
        self.calls.append((argv, timeout))
        assert argv[0] == "colab" and "--all" not in argv and timeout > 0
        command = argv[1]
        if command == "new":
            self.listing += "\n" + OWN.replace("L4", self.gpu)
        if command == self.fail:
            raise subprocess.TimeoutExpired(argv, timeout)
        if command == "version":
            return f"Version: {self.version}"
        if command == "usage":
            return self.usage
        if command == "sessions":
            return self.listing
        if command == "new":
            return f"[colab] Creating session '{NAME}'...\n[colab] Session READY."
        assert argv[2:4] == ["-s", "ep-1" if command == "stop" else NAME]
        if command == "status":
            return OWN + " | Status: IDLE"
        if command == "stop" and not self.sticky:
            self.listing = OTHER
        if command == "download":
            Path(argv[-1]).write_bytes(b"artifact")
        if command == "log":
            Path(argv[-1]).write_text(
                '{"event_type":"session_created","endpoint":"ep-1","accelerator":"L4","code":"private"}\n'
            )
        return ""


@pytest.fixture
def runtime(private_root, clock):
    fake = Fake()
    adapter = Colab(
        Journal(private_root / "db.sqlite"),
        invoke=fake,
        clock=clock,
        authorize=lambda *_: True,
    )
    return adapter, fake, clock


def start(runtime):
    adapter, fake, clock = runtime
    adapter.allocate("run", "a1", "L4", clock() + 120)
    return adapter, fake, clock


def test_cli_formats():
    assert parse_sessions("[colab] No active sessions found on server.") == {}
    assert (
        parse_sessions("[colab] Pruned 1 stale local session(s).\n" + OWN)["ep-1"][
            "name"
        ]
        == NAME
    )
    assert parse_usage(USAGE)["balance"] == 100.25
    with pytest.raises(ReconciliationRequired):
        parse_usage(USAGE + "unexpected")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "unknown",
        OWN + "\n" + OWN,
        OWN + "\n" + OWN.replace("ep-1", "ep-2"),
        OWN + "\nerror",
    ],
)
def test_listing_fails_closed(text):
    with pytest.raises(ReconciliationRequired):
        parse_sessions(text)


def test_owned_session_roundtrip(runtime, private_root):
    adapter, fake, _clock = start(runtime)
    assert adapter.status("a1")["endpoint"] == "ep-1"
    assert adapter.record("a1")["version"] == "0.8.1"
    assert adapter.record("a1")["observed_gpu"] == "L4"
    runner = private_root / "runner.py"
    runner.write_bytes(b"pass")
    adapter.mount("a1", verify=lambda: True)
    adapter.upload("a1", runner, "/content/runner.py")
    adapter.execute("a1", runner, silence=12)
    adapter.logs("a1", private_root / "trace.jsonl")
    assert "private" not in (private_root / "trace.jsonl").read_text()
    saved = private_root / "copy"
    adapter.download("a1", "/content/file", saved, sha256(b"artifact").hexdigest())
    assert saved.read_bytes() == b"artifact"
    calls = [a for a, _ in fake.calls]
    assert ["colab", "exec", "-s", NAME, "-f", str(runner), "--timeout", "12"] in calls
    assert ["colab", "drivemount", "-s", NAME, "/content/drive"] in calls
    adapter.stop("a1")
    assert fake.calls[-2][0] == ["colab", "stop", "-s", "ep-1"]
    assert fake.calls[-1][0] == ["colab", "sessions"]
    assert adapter.record("a1")["state"] == "released"


@pytest.mark.parametrize("problem", ["version", "usage", "listing", "refused", "name"])
def test_allocations_block_before_new(runtime, problem):
    adapter, fake, _clock = runtime
    if problem == "version":
        fake.version = "9.9.9"
    elif problem == "usage":
        fake.usage = "unknown"
    elif problem == "listing":
        fake.listing = "unrecognized"
    elif problem == "refused":
        adapter.authorize = lambda *_: False
    else:
        fake.listing = OWN
    with pytest.raises(ReconciliationRequired):
        start(runtime)
    assert not any(a[1] == "new" for a, _ in fake.calls)


def test_lost_new_response_blocks_reallocation_even_after_restart(runtime):
    adapter, fake, clock = runtime
    fake.fail = "new"
    with pytest.raises(ReconciliationRequired):
        start(runtime)
    assert adapter.record("a1")["state"] == "unknown"
    restarted = Colab(
        adapter.journal, invoke=fake, clock=clock, authorize=lambda *_: True
    )
    with pytest.raises(ReconciliationRequired):
        restarted.allocate("run", "a2", "L4", clock() + 150)
    assert sum(a[1] == "new" for a, _ in fake.calls) == 1


def test_wrong_gpu_never_executes_but_can_release(runtime):
    adapter, fake, _ = runtime
    fake.gpu = "T4"
    with pytest.raises(ReconciliationRequired):
        start(runtime)
    assert adapter.record("a1")["observed_gpu"] == "T4"
    adapter.stop("a1")
    assert adapter.record("a1")["state"] == "released"


@pytest.mark.parametrize(
    "replacement",
    [
        OWN.replace("ep-1", "ep-2"),
        OWN.replace(NAME, "stranger"),
        OWN + "\n" + OTHER.replace("another", "ep-1"),
    ],
)
def test_stop_refuses_ambiguous_or_reassigned_target(runtime, replacement):
    adapter, fake, _ = start(runtime)
    fake.listing = replacement
    with pytest.raises(ReconciliationRequired):
        adapter.stop("a1")
    assert not any(a[1] == "stop" for a, _ in fake.calls)


def test_stop_must_be_confirmed(runtime):
    adapter, fake, _ = start(runtime)
    fake.sticky = True
    with pytest.raises(ReconciliationRequired):
        adapter.stop("a1")
    assert adapter.record("a1")["state"] != "released"


def test_failed_independent_mount_verification_blocks_execution(runtime, private_root):
    adapter, fake, _ = start(runtime)
    runner = private_root / "runner.py"
    runner.write_bytes(b"pass")
    with pytest.raises(ReconciliationRequired):
        adapter.mount("a1", verify=lambda: False)
    with pytest.raises(ReconciliationRequired):
        adapter.execute("a1", runner)
    assert all(a[1] != "exec" for a, _ in fake.calls)


def test_silence_timeout_never_retried(runtime, private_root):
    adapter, fake, _ = start(runtime)
    runner = private_root / "runner.py"
    runner.write_bytes(b"pass")
    adapter.mount("a1", verify=lambda: True)
    fake.fail = "exec"
    for _ in range(2):
        with pytest.raises(ReconciliationRequired):
            adapter.execute("a1", runner)
    times = [timeout for a, timeout in fake.calls if a[1] == "exec"]
    assert times == [90]
    assert adapter.record("a1")["state"] == "unknown"


def test_expired_budget_allows_only_shutdown(runtime):
    adapter, _, clock = start(runtime)
    clock.advance(121)
    with pytest.raises(ReconciliationRequired):
        adapter.mount("a1", verify=lambda: True)
    adapter.stop("a1")
    assert adapter.record("a1")["state"] == "released"


def test_restarted_cli_preserves_original_work_deadline(runtime):
    adapter, fake, clock = start(runtime)
    original_deadline = adapter.record("a1")["deadline"]

    clock.advance(89)
    restarted = Colab(adapter.journal, invoke=fake, clock=clock, authorize=lambda *_: True)
    restarted.mount("a1", verify=lambda: True)
    assert restarted.record("a1")["deadline"] == original_deadline

    clock.advance(1)
    after_reserve = Colab(adapter.journal, invoke=fake, clock=clock, authorize=lambda *_: True)
    with pytest.raises(ReconciliationRequired, match="Deadline reached"):
        after_reserve.mount("a1", verify=lambda: True)


def test_recovery_verifies_download(runtime, private_root):
    adapter, _, _ = start(runtime)
    with pytest.raises(ReconciliationRequired):
        adapter.download("a1", "/content/file", private_root / "copy", "0" * 64)


def test_disconnected_status_never_implies_release(runtime):
    adapter, fake, _ = start(runtime)
    fake.fail = "status"
    with pytest.raises(ReconciliationRequired):
        adapter.status("a1")
    assert adapter.record("a1")["state"] == "unknown"
    assert adapter.record("a1")["released"] is None


def test_lease_revocation_prevents_exec(runtime, private_root):
    adapter, fake, _ = start(runtime)
    adapter.mount("a1", verify=lambda: True)
    adapter.authorize = lambda *_: False
    runner = private_root / "runner.py"
    runner.write_bytes(b"pass")
    with pytest.raises(ReconciliationRequired):
        adapter.execute("a1", runner)
    assert all(argv[1] != "exec" for argv, _ in fake.calls)


def test_lost_stop_requires_fresh_listing(runtime):
    adapter, fake, _ = start(runtime)
    fake.fail = "stop"
    with pytest.raises(ReconciliationRequired):
        adapter.stop("a1")
    assert adapter.record("a1")["released"] is None
    assert fake.calls[-1][0] == ["colab", "sessions"]


def test_no_adoption_of_preexisting_endpoint(runtime):
    adapter, fake, _ = runtime
    fake.listing = OTHER.replace("ep-other", "ep-1")
    with pytest.raises(ReconciliationRequired):
        start(runtime)
    assert adapter.record("a1")["endpoint"] is None


def test_no_partial_recovery_file(runtime, private_root):
    adapter, _, _ = start(runtime)
    target = private_root / "recovery"
    with pytest.raises(ReconciliationRequired):
        adapter.download("a1", "/content/file", target, "0" * 64)
    assert not target.exists()
