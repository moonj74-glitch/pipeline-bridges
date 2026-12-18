"""Synthetic path-safety regressions. Signed: Vibe Computer Code."""

from __future__ import annotations

from pathlib import Path

import pytest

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


# Signed: Vibe Computer Code.
