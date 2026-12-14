"""Target only an explicitly configured rclone alias and private subfolder."""

import json
import os
import re
import select
import subprocess
import time
from pathlib import PureWindowsPath


def relative(name):
    if (
        not isinstance(name, str)
        or PureWindowsPath(name).drive
        or ":" in name
        or "\\" in name
        or not name.isprintable()
        or any(x in ("", ".", "..") for x in name.split("/"))
    ):
        raise ValueError("invalid Drive path")
    return name


class Rclone:
    def __init__(self, root):
        remote, _, folder = root.partition(":")
        if not re.fullmatch(r"[A-Za-z0-9][\w.-]*", remote):
            raise ValueError("invalid rclone alias")
        self.root = remote + ":" + relative(folder)

    def _run(self, *args):
        result = subprocess.run(
            ["rclone", *args], check=False, capture_output=True, text=True, timeout=3600
        )
        if result.returncode in (3, 4) and args[0] == "lsjson":
            return "null"
        if result.returncode:
            raise OSError(f"rclone {args[0]} failed ({result.returncode})")
        return result.stdout

    def check_space(self, size):
        usage = json.loads(self._run("about", self.root, "--json"))
        if usage.get("free", -1) < size:
            raise OSError("insufficient or unknown Drive capacity")

    def inspect(self, path):
        target = self.root + "/" + relative(path)
        info = json.loads(self._run("lsjson", target, "--stat", "--hash"))
        if info is None:
            return None
        if info.get("IsDir") or not info.get("ID"):
            raise ValueError("Drive object identity unavailable")
        sha = info.get("Hashes", {}).get("sha256")
        if not sha:
            result = self._run("hashsum", "sha256", "--download", target).splitlines()
            if len(result) != 1 or not result[0].split():
                raise OSError("missing or ambiguous readback")
            sha = result[0].split()[0]
        if not re.fullmatch("[0-9a-f]{64}", sha):
            raise OSError("invalid SHA-256 readback")
        return {"id": info["ID"], "size": info["Size"], "sha256": sha}

    def write(self, path, source, size):
        cmd = ["rclone", "rcat", self.root + "/" + relative(path), "--size", str(size)]
        with subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            bufsize=0,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as proc:
            try:
                remaining = size
                deadline = time.monotonic() + 3600
                fd = proc.stdin.fileno()
                os.set_blocking(fd, False)
                with proc.stdin:
                    while remaining:
                        chunk = source.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise OSError("short source")
                        view = memoryview(chunk)
                        while view:
                            wait = min(60, deadline - time.monotonic())
                            if wait <= 0 or not select.select([], [fd], [], wait)[1]:
                                raise TimeoutError("Drive upload stalled")
                            try:
                                written = os.write(fd, view)
                            except BlockingIOError:
                                continue
                            if not written:
                                raise OSError("Drive upload closed")
                            view = view[written:]
                        remaining -= len(chunk)
                    if source.read(1):
                        raise OSError("oversized source")
                if proc.wait(timeout=300):
                    raise OSError("Drive transfer failed")
            except BaseException:
                if proc.poll() is None:
                    proc.kill()
                raise

    def _move_new(self, src, dst):
        # Never replace a competing file. Both paths are under the registered root.
        self._run(
            "moveto",
            self.root + "/" + relative(src),
            self.root + "/" + relative(dst),
            "--immutable",
            "--checksum",
        )

    def promote(self, temp, path, *, previous):
        if previous is None:
            self._move_new(temp, path)
            return
        # Keep the old object recoverable until the verified replacement is visible.
        backup = relative(temp) + ".previous"
        expected = self.inspect(temp)
        if not expected or self.inspect(path) != previous:
            raise ValueError("Drive object changed before promotion")
        self._move_new(path, backup)
        try:
            if self.inspect(backup) != previous:
                raise ValueError("Drive object changed while moving")
            self._move_new(temp, path)
            if self.inspect(path) != expected:
                raise OSError("replacement needs reconciliation")
        except BaseException:
            if self.inspect(path) is None:
                self._move_new(backup, path)
            raise
        if self.inspect(backup) == previous:
            self._run("deletefile", self.root + "/" + backup)
