"""Drive publication and provider contracts with no live transfers."""

import hashlib
import io
import json
from contextlib import nullcontext

import pytest

from ideogram_manager.adapters.providers import Providers
from ideogram_manager.adapters.rclone import Rclone
from ideogram_manager.inventory import Inventory
from ideogram_manager.staging import stage

pytestmark = pytest.mark.offline


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Drive:
    def __init__(self):
        self.data = {"unrelated": b"keep"}
        self.writes = []
        self.corrupt = False
        self.free = 10**6

    def check_space(self, size):
        if size > self.free:
            raise OSError("capacity")

    def inspect(self, path):
        if path in self.data:
            data = self.data[path]
            return {"id": path, "size": len(data), "sha256": sha(data)}

    def write(self, path, source, size):
        self.writes.append(path)
        self.data[path] = b"broken" if self.corrupt else source.read()

    def promote(self, temp, path, *, previous):
        self.data[path] = self.data.pop(temp)


@pytest.fixture
def drive(monkeypatch):
    monkeypatch.setattr(
        "ideogram_manager.adapters.providers.shutil.which", lambda _: "/bin/hf"
    )
    return Drive()


def entry(root, name, data, **changes):
    (root / name).write_bytes(data)
    return dict(
        {
            "role": "model",
            "name": name,
            "path": "Models/" + name,
            "revision": "v1",
            "size": len(data),
            "sha256": sha(data),
            "source": name,
        },
        **changes,
    )


def job(*assets, run="run1"):
    return {"drive_root": "ideogram:Ideogram", "run_id": run, "assets": list(assets)}


def test_incremental_and_receipt_last(private_root, drive):
    encoder = entry(private_root, "encoder", b"a")
    helper = entry(private_root, "helper", b"b")
    initial = stage(private_root, job(encoder, helper), drive=drive)
    assert initial["transfers"] == 2
    helper = entry(private_root, "helper", b"c", revision="v2")
    photo = entry(private_root, "photo", b"d")
    second = job(encoder, helper, photo, run="run2")
    report = stage(private_root, second, drive=drive)
    assert report["transfers"] == 2
    assert drive.data["unrelated"] == b"keep"
    assert json.loads(drive.data[report["receipt_path"]])["sha256"] == sha(
        drive.data[report["manifest_path"]]
    )
    assert stage(private_root, second, drive=drive)["transfers"] == 0
    inventory = Inventory(private_root)
    assert not inventory.ready("run1")
    assert inventory.ready("run2")


def test_existing_alias_private_notebook_and_corrupt_copy(private_root, drive):
    data = entry(private_root, "asset", b"ok", alternates=["Shared/model"])
    drive.data["Shared/model"] = b"ok"
    output = stage(private_root, job(data), drive=drive)
    assert output["assets"][0]["path"] == "Shared/model"
    assert output["transfers"] == 0
    nb = private_root / "runs/run1/op"
    nb.mkdir(parents=True)
    (nb / "ideogram.remote.ipynb").write_bytes(b"ok")
    data.update(
        source="runs/run1/op/ideogram.remote.ipynb",
        role="notebook",
        name="copy",
        path="Runs/run1/ideogram.remote.ipynb",
        alternates=[],
    )
    data["sha256"] = sha(b"wrong")
    with pytest.raises(ValueError):
        stage(private_root, job(data), drive=drive)
    assert data["path"] not in drive.data
    data["sha256"] = sha(b"ok")
    assert stage(private_root, job(data), drive=drive)["transfers"] == 1


def test_reader_blocks_replacement_and_interruption_preserves_old(private_root, drive):
    original = entry(private_root, "a", b"one")
    stage(private_root, job(original), drive=drive)
    inventory = Inventory(private_root)
    updated = entry(private_root, "a", b"two", revision="v2")
    with inventory.reader("run1"), pytest.raises(ValueError, match="reader"):
        stage(private_root, job(updated, run="run2"), drive=drive)
    drive.corrupt = True
    with pytest.raises(OSError):
        stage(private_root, job(updated, run="run2"), drive=drive)
    assert drive.data["Models/a"] == b"one"
    assert not inventory.ready("run1")
    assert not inventory.ready("run2")
    assert not any("Runs/run2" in path for path in drive.data)


def test_shared_alias_reader_blocks_replacement_and_stales_all_alias_snapshots(
    private_root, drive
):
    """A logical alias cannot bypass a reader on its shared Drive object."""
    drive.data["Shared/weights"] = b"one"
    first = entry(
        private_root, "a", b"one", path="Models/a", alternates=["Shared/weights"]
    )
    second = entry(
        private_root, "b", b"one", path="Models/b", alternates=["Shared/weights"]
    )
    stage(private_root, job(first, run="run-a"), drive=drive)
    stage(private_root, job(second, run="run-b"), drive=drive)
    inventory = Inventory(private_root)
    assert inventory.ready("run-a")
    assert inventory.ready("run-b")

    updated = entry(
        private_root,
        "a",
        b"two",
        path="Models/a",
        alternates=["Shared/weights"],
        revision="v2",
    )
    with inventory.reader("run-b"), pytest.raises(ValueError, match="reader"):
        stage(private_root, job(updated, run="run-c"), drive=drive)

    report = stage(private_root, job(updated, run="run-c"), drive=drive)
    assert report["assets"][0]["path"] == "Shared/weights"
    assert drive.data["Shared/weights"] == b"two"
    assert not inventory.ready("run-a")
    assert not inventory.ready("run-b")
    assert inventory.ready("run-c")


def test_crash_after_physical_alias_replacement_leaves_old_run_stale(
    private_root, drive, monkeypatch
):
    initial = entry(private_root, "a", b"one")
    stage(private_root, job(initial), drive=drive)
    inventory = Inventory(private_root)
    updated = entry(private_root, "a", b"two", revision="v2")

    def crash_after_drive_write(*args, **kwargs):
        raise RuntimeError("synthetic crash after physical replacement")

    monkeypatch.setattr(Inventory, "publish", crash_after_drive_write)
    with pytest.raises(RuntimeError, match="physical replacement"):
        stage(private_root, job(updated, run="run2"), drive=drive)
    assert drive.data["Models/a"] == b"two"
    assert not inventory.ready("run1")
    assert not inventory.ready("run2")


@pytest.mark.parametrize("path", ["../other", "/abs", "https://other", "A/../../other"])
def test_disallow_unsafe_names(private_root, drive, path):
    with pytest.raises(ValueError):
        stage(
            private_root, job(entry(private_root, "a", b"ok", path=path)), drive=drive
        )
    assert not drive.writes


def test_insufficient_space_or_no_hf(private_root, drive, monkeypatch):
    drive.free = 0
    config = job(entry(private_root, "a", b"ok"))
    with pytest.raises(OSError):
        stage(private_root, config, drive=drive)
    monkeypatch.setattr(
        "ideogram_manager.adapters.providers.shutil.which", lambda _: None
    )
    with pytest.raises(ValueError, match="Hugging Face"):
        stage(private_root, config, drive=drive)
    assert not drive.writes


def test_provider_authority_and_no_repeat_fetch(private_root, drive, monkeypatch):
    item = entry(private_root, "asset", b"ok", revision="a" * 40)
    del item["source"]
    provider = item["provider"] = {
        "kind": "unknown",
        "repo": "org/model",
        "file": "a.bin",
        "access": True,
        "license": True,
    }
    with pytest.raises(ValueError):
        stage(private_root, job(item), drive=drive)
    provider.update(kind="hf", access=False)
    with pytest.raises(ValueError):
        stage(private_root, job(item), drive=drive)
    provider.update(access=True, license=False)
    with pytest.raises(ValueError):
        stage(private_root, job(item), drive=drive)
    provider.update(license=True)
    calls = []

    def read(self, asset):
        calls.append(asset["name"])
        return nullcontext(io.BytesIO(b"ok"))

    monkeypatch.setattr(Providers, "open", read)
    item["planned_download"] = True
    report = stage(private_root, job(item), drive=drive)
    assert report["planned_downloads"] and not calls
    item["planned_download"] = False
    assert stage(private_root, job(item), drive=drive)["transfers"] == 1
    assert stage(private_root, job(item), drive=drive)["transfers"] == 0
    assert calls == ["asset"]


def test_rclone_requires_readback_when_hash_unavailable(monkeypatch):
    commands = []

    def run(self, *args):
        commands.append(args)
        if args[0] == "lsjson":
            return json.dumps({"ID": "id", "Size": 2, "Hashes": {}})
        return sha(b"ok") + "  data"

    monkeypatch.setattr(Rclone, "_run", run)
    store = Rclone("ideogram:Ideogram")
    assert store.inspect("Models/data") == {"id": "id", "size": 2, "sha256": sha(b"ok")}
    assert commands[-1][0] == "hashsum" and "--download" in commands[-1]
    for root in ("", "remote:", ":drive:root", "remote:../root", "https://bad"):
        with pytest.raises(ValueError):
            Rclone(root)


def test_unmanaged_collision_is_preserved(private_root, drive):
    drive.data["Models/a"] = b"other"
    with pytest.raises(ValueError, match="unrecognized"):
        stage(private_root, job(entry(private_root, "a", b"our")), drive=drive)
    assert drive.data["Models/a"] == b"other"


def test_generated_notebook_copies_remain_per_run(private_root, drive):
    for run in ("run1", "run2"):
        item = entry(
            private_root,
            "notebook",
            run.encode(),
            role="notebook",
            path=f"Runs/{run}/notebook",
        )
        stage(private_root, job(item, run=run), drive=drive)
    assert drive.data["Runs/run1/notebook"] == b"run1"
    assert drive.data["Runs/run2/notebook"] == b"run2"


def test_civitai_requires_configured_credentials_and_pinned_version(monkeypatch):
    asset = {
        "provider": {"kind": "civitai", "access": True, "license": True},
        "revision": "123",
    }
    with pytest.raises(ValueError, match="not configured"):
        Providers.resolve(asset)
    monkeypatch.setenv("CIVITAI_API_KEY", "synthetic-test")
    url, variable = Providers.resolve(asset)
    assert url.endswith("/123")
    assert variable == "CIVITAI_API_KEY" and "synthetic-test" not in url
    asset["revision"] = "latest"
    with pytest.raises(ValueError):
        Providers.resolve(asset)


@pytest.mark.parametrize(
    "workflow", ["character-batch", "ideogram-character-batch", "other", None]
)
def test_generic_staging_never_restores_character_batch_r13_weights(
    private_root, drive, workflow
):
    """R13 weights for character batches must never enter the Drive staging route."""
    config = job(entry(private_root, "R13", b"synthetic"))
    config["workflow"] = workflow
    with pytest.raises(ValueError, match="workflow"):
        stage(private_root, config, drive=drive)
    assert not drive.writes and not (private_root / "inventory.sqlite3").exists()


def test_changed_object_with_same_id_is_not_overwritten(private_root, drive):
    stage(private_root, job(entry(private_root, "a", b"one")), drive=drive)
    drive.data["Models/a"] = b"someone else's edit"
    with pytest.raises(ValueError, match="changed"):
        stage(
            private_root,
            job(entry(private_root, "a", b"two", revision="v2"), run="run2"),
            drive=drive,
        )
    assert drive.data["Models/a"] == b"someone else's edit"


def test_edit_during_transfer_cannot_be_clobbered(private_root, drive, monkeypatch):
    write = drive.write

    def concurrent_writer(*args):
        write(*args)
        drive.data["Models/a"] = b"concurrent"

    monkeypatch.setattr(drive, "write", concurrent_writer)
    with pytest.raises(ValueError, match="changed"):
        stage(private_root, job(entry(private_root, "a", b"one")), drive=drive)
    assert drive.data["Models/a"] == b"concurrent"


def test_hung_rcat_is_killed_before_any_blocking_write(monkeypatch):
    from ideogram_manager.adapters import rclone

    class Process:
        stdin = io.BytesIO()
        stdin.fileno = lambda: 123
        killed = False

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def poll(self):
            return None

        def kill(self):
            self.killed = True

    process = Process()
    monkeypatch.setattr(rclone.subprocess, "Popen", lambda *args, **kwargs: process)
    monkeypatch.setattr(rclone.os, "set_blocking", lambda *args: None)
    monkeypatch.setattr(rclone.select, "select", lambda *args: ([], [], []))
    with pytest.raises(TimeoutError):
        Rclone("ideogram:Ideogram").write("x", io.BytesIO(b"x"), 1)
    assert process.killed


@pytest.mark.parametrize("fail", [False, True])
def test_rclone_promotion_keeps_previous_until_confirmed(monkeypatch, fail):
    store = Rclone("ideogram:Ideogram")
    previous = {"id": "managed", "size": 3, "sha256": sha(b"old")}
    updated = {"id": "new", "size": 3, "sha256": sha(b"new")}
    files = {"Models/a": previous, ".staging/update": updated}
    monkeypatch.setattr(store, "inspect", files.get)

    def run(*args):
        cmd, src, *args = args
        src = src.removeprefix(store.root + "/")
        if cmd == "moveto":
            assert "--immutable" in args
            dst = args[0].removeprefix(store.root + "/")
            assert dst not in files
            if src == ".staging/update" and fail:
                raise OSError("interrupted")
            files[dst] = files.pop(src)
        elif cmd == "deletefile":
            assert files["Models/a"] == updated and files[src] == previous
            del files[src]
        else:
            pytest.fail(cmd)

    monkeypatch.setattr(store, "_run", run)
    if fail:
        with pytest.raises(OSError, match="interrupted"):
            store.promote(".staging/update", "Models/a", previous=previous)
        assert files["Models/a"] == previous
    else:
        store.promote(".staging/update", "Models/a", previous=previous)
        assert files == {"Models/a": updated}


@pytest.mark.parametrize("reader,writer", [("left", "right"), ("right", "left")])
def test_alias_restart_and_reverse_update(private_root, drive, reader, writer):
    for name in (reader, writer):
        item = entry(private_root, name, b"v1", path="Models/same")
        stage(private_root, job(item, run=name), drive=drive)
    replacement = entry(private_root, writer, b"v2", path="Models/same", revision="v2")
    before = list(drive.writes)
    with (
        Inventory(private_root).reader(reader),
        pytest.raises(ValueError, match="reader"),
    ):
        stage(private_root, job(replacement, run="replacement"), drive=drive)
    assert drive.writes == before
    stage(private_root, job(replacement, run="replacement"), drive=drive)
    after = Inventory(private_root)
    assert after.ready("replacement")
    assert not after.ready(reader) and not after.ready(writer)
    with pytest.raises(ValueError, match="stale"), after.reader(reader):
        pytest.fail("A stale reader acquired the replacement")


def test_alias_publisher_cannot_reopen_old_revision_during_replace(
    private_root, drive, monkeypatch
):
    original = entry(private_root, "a", b"v1", path="Models/same")
    stage(private_root, job(original), drive=drive)
    alias = entry(private_root, "b", b"v1", path="Models/same")
    replacement = entry(private_root, "a", b"v2", path="Models/same", revision="v2")
    promote = drive.promote

    def concurrent(temp, path, *, previous):
        if path == "Models/same":
            with pytest.raises(ValueError, match="publisher"):
                stage(private_root, job(alias, run="alias"), drive=drive)
        promote(temp, path, previous=previous)

    monkeypatch.setattr(drive, "promote", concurrent)
    stage(private_root, job(replacement, run="new"), drive=drive)
    assert not Inventory(private_root).ready("alias")
