"""Claude (claude-opus-5-6), 2027-01-01. Found by GPT in 29655c4: a file put in the place of the unfinished one was published
as queue.json, or deleted. Every file step is tried as the moment of the exchange. Made-up files only."""
import json
import os
import subprocess

import pytest

from pipeline_bridges import clip_catcher, job, lipsync, paths

STEPS = ["write", "fsync", "link", "lstat", "rename", "replace", "unlink", "close"]


def text(dest):
    paths.exclusive_write_text(dest, "ours")


def new_job(dest):
    job._exclusive_atomic_write(dest, {"whose": "ours"})


def changed_job(dest):
    dest.write_text("older")
    job._atomic_write(dest, {"whose": "ours"})


def sound(dest):
    lipsync._exclusive_bytes(dest, b"ours")


def clip(dest):
    source = dest.parent.parent / "download.mp4"
    source.write_bytes(b"ours")
    clip_catcher.copy(source, dest)


def film(dest):
    lipsync._run_ffmpeg({}, dest, [], ".wav")


@pytest.mark.parametrize("save", [text, new_job, changed_job, sound, clip, film])
@pytest.mark.parametrize("step", STEPS)
def test_only_the_file_made_here_is_named_or_removed(tmp_path, monkeypatch, step, save):
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    monkeypatch.setattr(lipsync, "_ffmpeg", lambda _job: "ffmpeg")
    monkeypatch.setattr(clip_catcher, "settled", lambda _path: True)

    def ffmpeg(command, **_):
        with open(command[-1], "wb") as out:
            out.write(b"ours")
        return subprocess.CompletedProcess(command, 0, "", "")
    monkeypatch.setattr(lipsync.subprocess, "run", ffmpeg)

    for turn in range(1, 8):
        for before in (True, False):
            folder = tmp_path / f"{turn}{before}"
            folder.mkdir()
            real, rename, seen = getattr(os, step), os.rename, {"n": 0, "busy": False, "done": 0}

            def exchange():
                seen["busy"] = True
                for part in [p for p in folder.iterdir() if ".tmp" in p.name
                             and not p.name.endswith((".away.tmp", ".new.tmp"))]:  # new, random and gone a moment later: nobody can know them
                    other = folder / f"other{seen['done']}"
                    other.write_bytes(b"strange")
                    try:
                        rename(part, folder / f"moved{seen['done']}")
                        rename(other, part)
                        seen["done"] += 1
                    except PermissionError:  # Windows: the file is held, nobody can take its place
                        assert os.name == "nt"
                seen["busy"] = False

            def act(*args, **kwargs):
                if seen["busy"]:
                    return real(*args, **kwargs)
                seen["n"] += 1
                now = seen["n"] == turn
                if now and before:
                    exchange()
                try:
                    return real(*args, **kwargs)
                finally:
                    if now and not before:
                        exchange()

            with monkeypatch.context() as m:
                m.setattr(os, step, act)
                try:
                    save(folder / "queue.json")
                except (OSError, ValueError):
                    pass
            made = folder / "queue.json"
            assert not made.exists() or b"strange" not in made.read_bytes(), (turn, before)
            assert [p.read_bytes() for p in folder.iterdir()].count(b"strange") >= seen["done"], (turn, before)


def test_nothing_is_left_and_nothing_is_replaced(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    dest = tmp_path / "queue.json"
    text(dest)
    for save in (new_job, sound):
        with pytest.raises((OSError, ValueError)):
            save(dest)
    assert dest.read_text() == "ours" and [p.name for p in tmp_path.iterdir()] == ["queue.json"]
    job._atomic_write(dest, {"whose": "newer"})
    assert json.loads(dest.read_text()) == {"whose": "newer"} and [p.name for p in tmp_path.iterdir()] == ["queue.json"]
