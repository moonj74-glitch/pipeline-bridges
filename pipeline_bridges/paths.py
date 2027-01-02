"""Approved local paths and exclusive outputs. Signed: Vibe Computer Code."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import stat
from pathlib import Path

from .own_file import OwnFile

ROOT = Path(r"C:\Users\jason")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".aac", ".ogg", ".aiff", ".aif"}

_REPARSE_ATTRIBUTE = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT


def _normcase(text: str) -> str:
    """Case folding hook; tests patch this to simulate Windows on other OSes."""
    return os.path.normcase(text)


def _norm(text: str) -> str:
    return _normcase(os.path.normpath(text))


def _within_root_lexical(p: Path) -> bool:
    """Pure lexical containment check against ROOT; performs no filesystem calls."""
    root_text = _norm(str(ROOT))
    text = _norm(str(p))
    sep = "\\" if "\\" in root_text else os.sep
    return text == root_text or text.startswith(root_text + sep)


def _is_reparse(st: os.stat_result) -> bool:
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & _REPARSE_ATTRIBUTE)


def _component_walk(p: Path) -> tuple[Path, bool, os.stat_result | None]:
    """Validate every existing component of p, ancestor first, with no-follow metadata.

    Returns (path, found, last_stat): path is p rebuilt lexically from the nearest
    verified existing component, found reports whether the full path exists, and
    last_stat is the no-follow stat of the deepest existing component (None only if
    even the anchor is absent). Raises ValueError on symlinks/reparse points and on
    any unreadable metadata other than genuine absence (fail closed).
    """
    parts = p.parts
    current = Path(parts[0])
    last_stat: os.stat_result | None = None
    for index in range(len(parts)):
        if index:
            current = current / parts[index]
        try:
            st = os.lstat(current)
        except (FileNotFoundError, NotADirectoryError):
            tail = parts[index + 1:]
            return (current.joinpath(*tail) if tail else current, False, last_stat)
        except OSError as exc:
            raise ValueError(f"Cannot verify path safely (unreadable metadata): {current}") from exc
        if _is_reparse(st):
            raise ValueError("Redirected paths, symlinks, and reparse points are not allowed.")
        last_stat = st
        if index < len(parts) - 1 and not stat.S_ISDIR(st.st_mode):
            tail = parts[index + 1:]
            return (current.joinpath(*tail), False, last_stat)
    return current, True, last_stat


def approved_path(raw: str | os.PathLike[str], *, exists: bool | None, folder: bool = False) -> Path:
    """Return a normal absolute C:\\Users\\jason path outside OneDrive.

    exists=True requires an existing input of the requested type; False requires
    a new output; None revalidates safety/type while allowing either state.
    Pure lexical checks run before any filesystem metadata call; metadata is then
    read ancestor-first with no-follow semantics and failures close the gate.
    Exclusive creation still happens at the final write/mkdir to close races.
    """
    p = Path(raw)
    text = str(p)
    root_drive = ROOT.drive.lower()
    if not p.is_absolute() or (root_drive and p.drive.lower() != root_drive) or text.startswith(("\\\\", "//")):
        raise ValueError("Use an absolute local path on C: outside OneDrive.")
    if ":" in text[2:] or ".." in p.parts or any(part.endswith((" ", ".")) for part in p.parts):
        raise ValueError("Use a normal absolute path without '..', extra colons, or trailing spaces/dots.")
    for part in p.parts[1:]:
        stem = part.partition(".")[0].rstrip().upper()
        if (re.search(r'[<>"/\\|?*\x00-\x1f]', part)
                or re.fullmatch(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", stem)):
            raise ValueError(f"Invalid Windows file name: {part}")
    if "onedrive" in text.lower():
        raise ValueError("OneDrive paths are not allowed.")
    if not _within_root_lexical(p):
        raise ValueError(f"Path resolves outside {ROOT}.")
    actual, found, last_stat = _component_walk(p)
    if "onedrive" in _norm(str(actual)).lower():
        raise ValueError("Path resolves into OneDrive or a redirected location.")
    if found:
        if exists is False:
            raise ValueError(f"Output already exists; refusing to overwrite: {actual}")
        if folder and not stat.S_ISDIR(last_stat.st_mode):
            raise ValueError(f"Not a folder: {actual}")
        if not folder and not stat.S_ISREG(last_stat.st_mode):
            raise ValueError(f"Not a file: {actual}")
    else:
        if exists is True:
            # compatibility contract (timeline.py:245 and earlier resolve(strict=True)):
            # a genuinely absent existing-path lookup raises FileNotFoundError
            raise FileNotFoundError(f"Path does not exist: {actual}")
        if last_stat is None or not stat.S_ISDIR(last_stat.st_mode):
            raise ValueError(f"Parent is not a folder: {p.parent}")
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
    """A new file that is there completely or not at all: written beside its place, then given its name.

    Only the file made here gets the name or is removed, never another one that took its place meanwhile.
    """
    path = approved_path(raw, exists=False)
    publish_bytes(path, content.encode("utf-8"))
    return path


def publish_bytes(path: Path, data: bytes, replace: bool = False) -> None:
    """A new file, or with replace a newer one, whole or not at all. The path has been approved by the caller."""
    with OwnFile(path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")) as own:
        own.write(data)
        own.give(path, replace)


def exclusive_mkdir(raw: str | os.PathLike[str]) -> Path:
    path = approved_path(raw, exists=False, folder=True)
    path.mkdir(exist_ok=False)
    return path
