import pytest
pytest.importorskip("tkinter")
from pipeline_bridges import suite_window as ui
from types import SimpleNamespace as Stub


def test_empty_song_catcher_run_not_finished(tmp_path):
    (tmp_path / "Song Catcher").mkdir()
    w = Stub(job={"tool": "song-catcher"}, stopped=False, out=tmp_path,
             buttons=[], stop={}, results={"state": "disabled"}, state={},
             text=Stub(get=lambda *a: ""))
    ui.Window.finished(w, 0)
    assert w.state["text"] != "Finished." and w.results["state"] == "disabled"
