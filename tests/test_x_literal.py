import pytest
pytest.importorskip("tkinter")
from pipeline_bridges import suite_window as ui
from types import SimpleNamespace as Stub


def test_literal_braces_in_song_path():
    job = next(j for _, group in ui.TOOLS for j in group if j.get("tool") == "song-catcher")
    values = dict(sound=r"C:\Mix\{kind}\take.wav", kind=list(ui.HEARD)[1], out=r"C:\New")
    args = ui.meant(ui.fill(job["go"], values), job["means"])
    assert args == [values["sound"], r"C:\New\Song Catcher", "--band"]
