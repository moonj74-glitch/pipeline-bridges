"""Claude (claude-opus-5-6), 2027-01-01. Found by GPT in 29655c4: a file put in the place of the unfinished one was published
as queue.json, or deleted. Every file step is tried as the moment of the exchange. Made-up files only."""
import os

import pytest

from pipeline_bridges import paths

STEPS = ["write", "fsync", "link", "lstat", "rename", "unlink", "close"]


@pytest.mark.parametrize("stopped", [False, True])
@pytest.mark.parametrize("step", STEPS)
def test_only_the_file_made_here_is_named_or_removed(tmp_path, monkeypatch, step, stopped):
    monkeypatch.setattr(paths, "ROOT", tmp_path)
    for turn in range(1, 7):
        for before in (True, False):
            folder = tmp_path / f"{turn}{before}"
            folder.mkdir()
            other = folder / "other"
            other.write_text("not ours")
            real, seen = getattr(os, step), {"n": 0, "busy": False}
            rename = os.rename

            def exchange():
                seen["busy"] = True
                for part in folder.glob("queue.json.*.tmp"):
                    if other.exists():
                        try:
                            rename(part, folder / "moved")
                            rename(other, part)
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
                if stopped:
                    for kind in (paths._HeldFile, paths._WatchedFile):
                        m.setattr(kind, "publish", lambda *a: (_ for _ in ()).throw(OSError("stopped")))
                try:
                    paths.exclusive_write_text(folder / "queue.json", "ours")
                except (OSError, ValueError):
                    pass
            made = folder / "queue.json"
            assert not made.exists() or made.read_text() == "ours"
            assert "not ours" in [p.read_text() for p in folder.iterdir()], (step, turn, before)
