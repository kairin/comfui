"""Prepare a trusted registered inventory without allocating a Colab session."""

import hashlib
import io
import json
import re
from pathlib import Path

from .adapters.providers import Providers
from .adapters.rclone import Rclone, relative
from .inventory import Inventory, publisher
from .profiles import digest
from .storage import opaque_id, safe_child


def _matches(info, asset):
    return info and info["size"] == asset["size"] and info["sha256"] == asset["sha256"]


def _put(drive, path, source, item, previous=None):
    drive.check_space(item["size"])
    temporary = ".staging/" + opaque_id()
    drive.write(temporary, source, item["size"])
    if not _matches(drive.inspect(temporary), item):
        raise OSError("staged file integrity failure")
    if drive.inspect(path) != previous:
        raise ValueError("Drive destination changed during transfer")
    drive.promote(temporary, path, previous=previous)
    result = drive.inspect(path)
    if not _matches(result, item):
        raise OSError("published file integrity failure")
    return result


def _document(drive, path, body):
    data = json.dumps(
        body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()
    info = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    previous = drive.inspect(path)
    if previous is None:
        _put(drive, path, io.BytesIO(data), info)
    elif not _matches(previous, info):
        raise ValueError("attempt already published with different evidence")
    return info["sha256"]


def _validate(root, item, providers):
    for field in ("role", "name", "revision"):
        if not isinstance(item.get(field), str) or not item[field].strip():
            raise ValueError("incomplete asset identity")
    if (
        type(item.get("size")) is not int
        or item["size"] < 0
        or not re.fullmatch("[a-f0-9]{64}", item.get("sha256", ""))
    ):
        raise ValueError("invalid asset size or fingerprint")
    relative(item["path"])
    for alternate in item.get("alternates", []):
        relative(alternate)
    if "provider" in item:
        if "source" in item:
            raise ValueError("ambiguous source")
        providers.resolve(item)
    elif item.get("planned_download"):
        raise ValueError("only registered providers can defer acquisition")
    elif "source" in item:
        safe_child(root, item["source"])


def _stage_item(root, key, item, db, drive, providers):
    old = db.execute("SELECT * FROM assets WHERE key=?", (key,)).fetchone()
    paths = [item["path"], *item.get("alternates", [])]
    if old:
        paths.append(old["location"])
    result = {
        k: item[k] for k in ("role", "name", "revision", "size", "sha256", "path")
    }
    if "provider" in item:
        provider = item["provider"]
        result["provider"] = {
            k: provider[k] for k in ("kind", "repo", "file") if k in provider
        }
    changed = old and (old["revision"], old["sha"]) != (
        item["revision"],
        item["sha256"],
    )
    if changed:
        Inventory.check_update(db, key, previous=old, paths=paths)
    observed = {}
    for path in dict.fromkeys(paths):
        info = drive.inspect(path)
        observed[path] = info
        if _matches(info, item):
            result.update(path=path, disposition="reused")
            break
    else:
        if item.get("planned_download"):
            return dict(result, disposition="planned_download")
        Inventory.check_update(db, key, previous=old, paths=(result["path"],))
        if old:
            result["path"] = old["location"]
        existing = observed[result["path"]]
        if existing and (not old or old["object_id"] != existing["id"]):
            raise ValueError("destination belongs to an unrecognized Drive object")
        if existing and (existing["size"], existing["sha256"]) != (
            old["size"],
            old["sha"],
        ):
            raise ValueError("managed Drive object changed since verification")
        if old:
            # Drive replacement is external to SQLite.  Commit the readiness
            # fence first so a crash after publication cannot leave old runs ready.
            Inventory.invalidate(db, key, previous=old, paths=paths)
            db.commit()
        if "source" in item:
            path = safe_child(root, item["source"])
            with path.open("rb") as source:
                if (
                    path.stat().st_size != item["size"]
                    or hashlib.file_digest(source, "sha256").hexdigest()
                    != item["sha256"]
                ):
                    raise ValueError("local asset integrity failure")
                source.seek(0)
                info = _put(drive, result["path"], source, item, existing)
        elif "provider" in item:
            drive.check_space(item["size"])
            with providers.open(item) as source:
                info = _put(drive, result["path"], source, item, existing)
        else:
            raise ValueError("required asset missing or mismatched")
        result["disposition"] = "transferred"
    result.update(object_id=info["id"], persistence="drive")
    Inventory.publish(db, key, result, info, previous=old, paths=paths)
    return result


def stage(root: Path, manifest: dict, *, drive=None) -> dict:
    """Stage approved files. Relative local sources are rooted in the private workspace."""
    # Character batches have their own acquisition policy. Never restore R13 weights from Drive.
    if (
        manifest.get("workflow", "ideogram-person-transfer")
        != "ideogram-person-transfer"
    ):
        raise ValueError("unsupported workflow for Drive staging")
    run = manifest["run_id"]
    attempt = manifest.get("attempt_id", opaque_id())
    if any(
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", x) for x in (run, attempt)
    ):
        raise ValueError("invalid run or attempt")
    if not manifest["assets"]:
        raise ValueError("empty inventory")
    remote = manifest["drive_root"]
    store = Rclone(remote)
    if drive is None:
        drive = store
    providers = Providers()
    entries = {}
    paths = set()
    for item in manifest["assets"]:
        _validate(root, item, providers)
        scope = item["path"] if item["path"].startswith(("Runs/", "Results/")) else ""
        key = digest([remote, scope, item["role"], item["name"]])
        if key in entries or item["path"] in paths:
            raise ValueError("duplicate asset identity or path")
        entries[key] = item
        paths.add(item["path"])
    plan = manifest.get("plan_digest") or digest(
        [
            [a[k] for k in ("role", "name", "revision", "size", "sha256")]
            for a in entries.values()
        ]
    )
    if not re.fullmatch("[a-f0-9]{64}", plan):
        raise ValueError("invalid plan digest")
    with publisher(root):
        return _publish(root, drive, providers, run, attempt, entries, plan)


def _publish(root, drive, providers, run, attempt, entries, plan):
    inventory = Inventory(root)
    inventory.begin(run)
    assets = []
    for key, item in entries.items():
        with inventory.transaction() as db:
            assets.append(_stage_item(root, key, item, db, drive, providers))
    folder = f"Runs/{run}/{attempt}"
    report = {
        "schema_version": 1,
        "run_id": run,
        "attempt_id": attempt,
        "plan_digest": plan,
        "assets": assets,
        "planned_downloads": [
            a for a in assets if a["disposition"] == "planned_download"
        ],
        "transfers": sum(a["disposition"] == "transferred" for a in assets),
        "manifest_path": folder + "/manifest.json",
        "receipt_path": folder + "/receipt.json",
    }
    with inventory.transaction() as db:
        for key, item in zip(entries, assets, strict=True):
            if (
                item["disposition"] != "planned_download"
                and not db.execute(
                    "SELECT 1 FROM assets WHERE key=? AND revision=? AND sha=? AND location=?",
                    (key, item["revision"], item["sha256"], item["path"]),
                ).fetchone()
            ):
                raise ValueError("inventory changed during preparation")
        checksum = _document(drive, report["manifest_path"], report)
        _document(
            drive,
            report["receipt_path"],
            {
                "schema_version": 1,
                "run_id": run,
                "attempt_id": attempt,
                "plan_digest": plan,
                "sha256": checksum,
            },
        )
        Inventory.snapshot(db, run, entries, report)
    return report
