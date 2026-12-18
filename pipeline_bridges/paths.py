"""Approved local paths and exclusive outputs. Signed: Vibe Computer Code."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

ROOT = Path(r"C:\Users\jason")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".aiff", ".aif"}


def _rejected_reparse(path: Path) -> bool:
    """Refuse symlinks/reparse points in every existing component."""
    for candidate in (path, *path.parents):
        try:
            stat = candidate.lstat()
        except (FileNotFoundError, OSError):
            continue
        if candidate.is_symlink() or (getattr(stat, "st_file_attributes", 0) & 1024):
            return True
        if candidate.parent == candidate:
            break
    return False


def _resolve_new_path(path: Path) -> Path:
    """Resolve a new path through its nearest existing ancestor without creating it."""
    missing = []
    parent = path.parent
    while not parent.exists() and parent.parent != parent:
        missing.append(parent.name)
        parent = parent.parent
    base = parent.resolve(strict=True)
    if not base.is_dir():
        raise ValueError(f"Parent is not a folder: {base}")
    return base.joinpath(*reversed(missing), path.name)


def approved_path(raw: str | os.PathLike[str], *, exists: bool | None, folder: bool = False) -> Path:
    """Return a normal absolute C:\\Users\\jason path outside OneDrive.

    exists=True requires an existing input of the requested type; False requires
    a new output; None revalidates safety/type while allowing either state.
    Exclusive creation still happens at the final write/mkdir to close races.
    """
    p = Path(raw)
    text = str(p)
    if not p.is_absolute() or p.drive.lower() != "c:" or text.startswith(("\\\\", "//")):
        raise ValueError("Use an absolute local path on C: outside OneDrive.")
    if ":" in text[2:] or ".." in p.parts or any(part.endswith((" ", ".")) for part in p.parts):
        raise ValueError("Use a normal absolute path without '..', extra colons, or trailing spaces/dots.")
    if "onedrive" in text.lower():
        raise ValueError("OneDrive paths are not allowed.")
    if _rejected_reparse(p):
        raise ValueError("Redirected paths, symlinks, and reparse points are not allowed.")
    root = ROOT.resolve(strict=True)
    resolve_existing = exists is True or (exists is None and p.exists())
    actual = p.resolve(strict=True) if resolve_existing else _resolve_new_path(p)
    if not actual.is_relative_to(root) or str(actual).startswith(("\\\\", "//")):
        raise ValueError("Path resolves outside C:\\Users\\jason.")
    if "onedrive" in str(actual).lower() or _rejected_reparse(actual):
        raise ValueError("Path resolves into OneDrive or a redirected location.")
    if exists is True or (exists is None and actual.exists()):
        if folder and not actual.is_dir():
            raise ValueError(f"Not a folder: {actual}")
        if not folder and not actual.is_file():
            raise ValueError(f"Not a file: {actual}")
    elif exists is False and actual.exists():
        raise ValueError(f"Output already exists; refusing to overwrite: {actual}")
    return actual


def sha256(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def path_entry(raw: str | os.PathLike[str], *, folder: bool = False) -> dict:
    path = approved_path(raw, exists=True, folder=folder)
    entry = {"path": str(path)}
    if not folder:
        entry["sha256"] = sha256(path)
    return entry


def exclusive_write_text(raw: str | os.PathLike[str], content: str) -> Path:
    path = approved_path(raw, exists=False)
    with path.open("x", encoding="utf-8", newline="") as handle:
        handle.write(content)
    return path


def exclusive_mkdir(raw: str | os.PathLike[str]) -> Path:
    path = approved_path(raw, exists=False, folder=True)
    path.mkdir(exist_ok=False)
    return path
