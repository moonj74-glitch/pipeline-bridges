"""Approved local paths and exclusive outputs. Signed: Vibe Computer Code."""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import stat
from pathlib import Path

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
    unfinished = path.with_name(f"{path.name}.{secrets.token_hex(8)}.tmp")
    with (_HeldFile if os.name == "nt" else _WatchedFile)(unfinished) as stage:
        left = memoryview(content.encode("utf-8"))
        while left:
            left = left[os.write(stage.fd, left):]
        os.fsync(stage.fd)
        stage.publish(path)
    return path


class _HeldFile:
    """Windows: one new file, written, named and if need be removed through the same open handle. Nobody else can rename,
    delete or replace it meanwhile. The same way as in Pick Board."""

    def __init__(self, place: Path):
        import ctypes
        import msvcrt
        from ctypes import wintypes
        self._ctypes, self._types, self._published = ctypes, wintypes, False
        k32 = self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k32.CreateFileW.restype = wintypes.HANDLE
        k32.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k32.SetFileInformationByHandle.restype = wintypes.BOOL
        write, delete, read_attributes, share_read, create_new, normal = 0x40000000, 0x00010000, 0x80, 0x1, 1, 0x80
        handle = k32.CreateFileW(str(place), write | delete | read_attributes, share_read, None, create_new, normal, None)
        if handle is None or handle == wintypes.HANDLE(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        self._handle = handle
        self.fd = msvcrt.open_osfhandle(handle, os.O_WRONLY | os.O_BINARY)  # closing fd closes the handle

    def _tell(self, kind: int, info) -> None:
        if not self._k32.SetFileInformationByHandle(self._handle, kind, self._ctypes.byref(info), self._ctypes.sizeof(info)):
            raise self._ctypes.WinError(self._ctypes.get_last_error())

    def publish(self, path: Path) -> None:
        ctypes, types = self._ctypes, self._types
        words = str(path).encode("utf-16-le")
        room = ctypes.c_ubyte * (len(words) + 2)  # not c_char: that would stop at the first zero byte

        class Rename(ctypes.Structure):  # FILE_RENAME_INFO; replace = 0: refused when the name is taken
            _fields_ = [("replace", types.DWORD), ("root", types.HANDLE), ("length", types.DWORD), ("name", room)]

        self._tell(3, Rename(0, None, len(words), room.from_buffer_copy(words + b"\0\0")))
        self._published = True

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        try:
            if not self._published:
                self._tell(4, self._types.BOOLEAN(1))  # FILE_DISPOSITION_INFO: gone when it is closed
        finally:
            os.close(self.fd)


class _WatchedFile:
    """Elsewhere a file can't be held, so it is known by its number and looked at before and after every step."""

    def __init__(self, place: Path):
        self.place = place
        self.fd = os.open(place, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self._me = os.fstat(self.fd)

    @staticmethod
    def _look(path: Path):
        try:
            return os.lstat(path)
        except OSError:
            return None

    def _mine(self, path: Path) -> bool:
        there = self._look(path)
        return there is not None and os.path.samestat(there, self._me)

    def publish(self, path: Path) -> None:
        if not self._mine(self.place):
            raise ValueError("The unfinished file was replaced by another one; nothing was saved.")
        os.link(self.place, path)  # never replaces a file that appeared meanwhile
        if self._mine(path):
            return
        got, kept = self._look(path), self._look(self.place)
        if got and kept and got.st_nlink > 1 and os.path.samestat(got, kept):
            os.unlink(path)  # the strange file loses the name it got here, and keeps its own
        raise ValueError(f"Another file took the place of the finished one; nothing was saved: {path}")

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        try:
            if self._mine(self.place):  # moved out of everyone's way first, and looked at there
                away = self.place.with_name(self.place.name + ".away")
                os.rename(self.place, away)
                if self._mine(away):
                    os.unlink(away)
                elif self._look(self.place) is None:
                    os.rename(away, self.place)
        finally:
            os.close(self.fd)  # open until here, so the file's number cannot have gone to another file


def exclusive_mkdir(raw: str | os.PathLike[str]) -> Path:
    path = approved_path(raw, exists=False, folder=True)
    path.mkdir(exist_ok=False)
    return path
