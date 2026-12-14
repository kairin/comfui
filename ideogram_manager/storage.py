"""Private run storage for the Linux manager. Never use raw user paths as IDs."""

import os
import re
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath


def opaque_id() -> str:
    return secrets.token_hex(16)


@contextmanager
def _directory(path: Path):
    """Open each component relative to its parent, refusing symlink substitution."""
    if ".." in path.parts:
        raise ValueError("parent traversal")
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for name in path.absolute().parts[1:]:
            try:
                child = os.open(name, flags, dir_fd=fd)
            except FileNotFoundError:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass  # Another worker won the race. Reopen with NOFOLLOW.
                child = os.open(name, flags, dir_fd=fd)
            except NotADirectoryError as exc:
                raise ValueError("unsafe directory component") from exc
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("private directory required")
        yield fd
    finally:
        os.close(fd)


def private_root(path: str | Path) -> Path:
    root = Path(path).absolute()
    with _directory(root):
        return root


def safe_child(root: str | Path, relative: str | Path) -> Path:
    """Validate a manifest path without creating it or following existing links."""
    name = os.fspath(relative)
    if (
        PureWindowsPath(name).drive
        or "\\" in name
        or not name.isprintable()
        or any(part in ("", ".", "..") for part in name.split("/"))
    ):
        raise ValueError("invalid relative path")
    child = Path(root).absolute()
    if child.is_symlink():
        raise ValueError("unsafe root")
    for part in name.split("/"):
        child /= part
        if child.is_symlink():
            raise ValueError("symlink in path")
    return child


def atomic_write(path: str | Path, data: bytes) -> None:
    """Publish a complete owner-only file or leave the previous version intact."""
    path = Path(path)
    with _directory(path.parent) as fd:
        try:
            current = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            if not stat.S_ISREG(current.st_mode):
                raise ValueError("unsafe file type")
        name = f".{opaque_id()}.tmp"
        handle = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
        try:
            with os.fdopen(handle, "wb") as output:
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            os.replace(name, path.name, src_dir_fd=fd, dst_dir_fd=fd)
            os.fsync(fd)
        except BaseException:
            try:
                os.unlink(name, dir_fd=fd)
            except FileNotFoundError:
                pass
            raise


# Defense in depth for text diagnostics. Keep raw payloads out of logs upstream.
_SENSITIVE = re.compile(
    r"""(?ix)
    (?:authorization|(?:set-)?cookie)\s*:\s*[^\r\n]+
    |(?:https?://|data:image/|\b(?:hf|ghp|sk)[_-])[^\s"']+
    |(?<!\w)/(?:[^\s"']+)
    |\bbearer\s+\S+
    |(?:--)?\b(?:[\w-]*?(?:token|password|secret|api[_-]?key|credential|cookie|authorization))
      ["']?\s*(?:[:=]\s*|\s+)(?:"[^"\n]*"|'[^'\n]*'|[^\s,;]+)
    """
)


def redact(message: str) -> str:
    return _SENSITIVE.sub("[REDACTED]", message)
