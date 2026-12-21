"""Synthetic path-safety regressions. Signed: Vibe Computer Code."""

from __future__ import annotations

import contextlib
import os
import stat
from pathlib import Path, PureWindowsPath

import pytest

import pipeline_bridges.paths as paths
from pipeline_bridges.paths import approved_path, exclusive_mkdir


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (r"C:\Users\jason\song\..\outside.wav", "normal absolute path"),
        (r"\\server\share\song.wav", "absolute local path"),
        (r"D:\song\outside.wav", "absolute local path"),
        (r"C:\Users\jason\song.\outside.wav", "normal absolute path"),
        (r"C:\Users\jason\song \outside.wav", "normal absolute path"),
        (r"C:\Users\jason\song\bad:name.wav", "normal absolute path"),
    ],
)
def test_path_syntax_rejections(raw, message):
    with pytest.raises(ValueError, match=message):
        approved_path(raw, exists=False)


def test_path_resolving_outside_jason_root_is_refused():
    with pytest.raises(ValueError, match="outside"):
        approved_path(r"C:\Users\Public\pipeline-bridges-must-not-create.wav", exists=False)


def test_symlink_component_is_refused_when_windows_permits_fixture(tmp_path: Path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"Windows symlink fixture unavailable: {exc}")
    with pytest.raises(ValueError, match="Redirected|symlinks|reparse"):
        approved_path(link / "new.wav", exists=False)


def test_exclusive_mkdir_never_reuses_an_existing_folder(tmp_path: Path):
    folder = tmp_path / "new-output"
    assert exclusive_mkdir(folder) == folder.resolve()
    marker = folder / "marker.txt"
    marker.write_text("preserve", encoding="utf-8")
    with pytest.raises(ValueError, match="already exists"):
        exclusive_mkdir(folder)
    assert marker.read_text(encoding="utf-8") == "preserve"


def test_new_nested_output_resolves_without_creating_missing_ancestors(tmp_path: Path):
    nested = tmp_path / "missing-parent" / "missing-child" / "queue.json"
    resolved = approved_path(nested, exists=False)
    assert resolved == nested.resolve()
    assert not (tmp_path / "missing-parent").exists()


def test_new_nested_output_still_refuses_outside_root():
    with pytest.raises(ValueError, match="outside"):
        approved_path(r"C:\Users\Public\missing-parent\queue.json", exists=False)


class _FakeStat:
    def __init__(self, mode: int, attrs: int = 0):
        self.st_mode = mode
        self.st_file_attributes = attrs


def _dir() -> _FakeStat:
    return _FakeStat(stat.S_IFDIR | 0o755)


def _file() -> _FakeStat:
    return _FakeStat(stat.S_IFREG | 0o644)


def _link() -> _FakeStat:
    return _FakeStat(stat.S_IFLNK | 0o777)


def _reparse() -> _FakeStat:
    return _FakeStat(stat.S_IFDIR | 0o755, 0x400)


_ROOT_ENTRIES = {"c:\\": _dir(), "c:\\users": _dir(), "c:\\users\\jason": _dir()}


@contextlib.contextmanager
def _fake_windows_fs(entries: dict, calls: list):
    """Mock os.lstat with a normalized Windows-style key space; no real path is touched."""
    real_lstat = os.lstat
    real_path = paths.Path
    real_normcase = paths._normcase
    real_root = paths.ROOT

    def fake_lstat(target):
        key = paths._norm(str(target))
        calls.append(key)
        if key not in entries:
            raise FileNotFoundError(str(target))
        entry = entries[key]
        if isinstance(entry, OSError):
            raise entry
        return entry

    def win_normcase(text: str) -> str:
        return text.replace("/", "\\").lower() if os.name != "nt" else os.path.normcase(text)

    os.lstat = fake_lstat
    paths._normcase = win_normcase
    if os.name != "nt":
        paths.Path = PureWindowsPath
        paths.ROOT = PureWindowsPath(r"C:\Users\jason")
    try:
        yield
    finally:
        os.lstat = real_lstat
        paths.Path = real_path
        paths._normcase = real_normcase
        paths.ROOT = real_root


def test_outside_home_refused_with_zero_metadata_calls():
    calls: list = []
    with _fake_windows_fs(dict(_ROOT_ENTRIES), calls):
        with pytest.raises(ValueError, match="outside"):
            approved_path(r"C:\Users\Public\evil.wav", exists=False)
    assert calls == []


def test_onedrive_variants_refused_with_zero_metadata_calls():
    calls: list = []
    with _fake_windows_fs(dict(_ROOT_ENTRIES), calls):
        with pytest.raises(ValueError, match="OneDrive"):
            approved_path(r"C:\Users\jason\OneDrive - Personal\file.wav", exists=False)
        with pytest.raises(ValueError, match="OneDrive"):
            approved_path(r"C:\Users\jason\onedrive2\file.wav", exists=False)
    assert calls == []


def test_linked_ancestor_blocks_descendant_lstat():
    calls: list = []
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\link"] = _link()
    with _fake_windows_fs(entries, calls):
        with pytest.raises(ValueError, match="Redirected|symlinks|reparse"):
            approved_path(r"C:\Users\jason\link\secret.txt", exists=False)
    assert "c:\\users\\jason\\link" in calls
    assert "c:\\users\\jason\\link\\secret.txt" not in calls


def test_unsafe_rejections_stay_valueerror_even_for_existing_lookups():
    # the FileNotFoundError contract covers only genuine absence; unsafe paths
    # must remain ValueError and never be caught by the missing-file context
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\link"] = _link()
    with _fake_windows_fs(entries, []):
        with pytest.raises(ValueError, match="Redirected|symlinks|reparse"):
            approved_path(r"C:\Users\jason\link\secret.txt", exists=True)
        with pytest.raises(ValueError, match="outside"):
            approved_path(r"C:\Users\Public\evil.wav", exists=True)
        with pytest.raises(ValueError, match="OneDrive"):
            approved_path(r"C:\Users\jason\onedrive2\f.wav", exists=True)


def test_reparse_ancestor_refused_before_descendant_lstat():
    calls: list = []
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\mount"] = _reparse()
    with _fake_windows_fs(entries, calls):
        with pytest.raises(ValueError, match="Redirected|symlinks|reparse"):
            approved_path(r"C:\Users\jason\mount\new.wav", exists=False)
    assert "c:\\users\\jason\\mount\\new.wav" not in calls


def test_denied_ancestor_metadata_fails_closed():
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\denied"] = PermissionError("synthetic denial")
    with _fake_windows_fs(entries, []):
        with pytest.raises(ValueError, match="unreadable metadata"):
            approved_path(r"C:\Users\jason\denied\file.txt", exists=False)
        with pytest.raises(ValueError, match="unreadable metadata"):
            approved_path(r"C:\Users\jason\denied\file.txt", exists=True)


def test_valid_existing_file_and_missing_tail():
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\docs"] = _dir()
    entries["c:\\users\\jason\\docs\\song.wav"] = _file()
    with _fake_windows_fs(entries, []):
        p = approved_path(r"C:\Users\jason\docs\song.wav", exists=True)
        assert paths._norm(str(p)) == "c:\\users\\jason\\docs\\song.wav"
        with pytest.raises(ValueError, match="already exists"):
            approved_path(r"C:\Users\jason\docs\song.wav", exists=False)
        new = approved_path(r"C:\Users\jason\docs\new.json", exists=False)
        assert paths._norm(str(new)) == "c:\\users\\jason\\docs\\new.json"
        with pytest.raises(FileNotFoundError, match="does not exist"):
            approved_path(r"C:\Users\jason\docs\ghost.wav", exists=True)
        with pytest.raises(ValueError, match="Not a file"):
            approved_path(r"C:\Users\jason\docs", exists=True)
        folder_ok = approved_path(r"C:\Users\jason\docs", exists=True, folder=True)
        assert paths._norm(str(folder_ok)) == "c:\\users\\jason\\docs"
        with pytest.raises(ValueError, match="Not a folder"):
            approved_path(r"C:\Users\jason\docs\song.wav", exists=True, folder=True)


def test_parent_must_be_folder_for_new_output():
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\file.txt"] = _file()
    with _fake_windows_fs(entries, []):
        with pytest.raises(ValueError, match="Parent is not a folder"):
            approved_path(r"C:\Users\jason\file.txt\child.json", exists=False)


def test_windows_case_insensitive_containment():
    entries = dict(_ROOT_ENTRIES)
    entries["c:\\users\\jason\\docs"] = _dir()
    with _fake_windows_fs(entries, []):
        p = approved_path(r"C:\USERS\Jason\Docs\new.json", exists=False)
        assert paths._norm(str(p)) == "c:\\users\\jason\\docs\\new.json"


# Signed: Vibe Computer Code.
