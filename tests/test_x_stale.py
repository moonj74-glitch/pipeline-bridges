import pytest
pytest.importorskip("tkinter")
from pipeline_bridges import suite_window as ui
from types import SimpleNamespace as Stub


def test_failed_run_does_not_offer_old_output(tmp_path):
    (tmp_path / "old.txt").write_text("old")
    w = Stub(job={"tool": "lipsync", "saves": "output"}, stopped=False, out=tmp_path,
             buttons=[], stop={}, results={"state": "disabled"}, state={},
             text=Stub(get=lambda *a: "failed"))
    ui.Window.finished(w, 2)
    assert w.results["state"] == "disabled"
