import pytest
pytest.importorskip("tkinter")
from pipeline_bridges import suite_window as ui
from types import SimpleNamespace as Stub


def test_missing_launcher_does_not_leave_working(monkeypatch):
    def fail(*a, **kw):
        raise FileNotFoundError("no interpreter")
    monkeypatch.setattr(ui, "begin", fail)
    w = Stub(job={"tool": "song-catcher"}, inputs={}, state={}, results={}, stop={},
             buttons=[{}], write=lambda *a, **kw: None, child=None)
    ui.Window.go(w, ["demo.wav"], False)
    assert "no interpreter" in w.state["text"]
    assert w.buttons[0]["state"] == "normal" and w.stop["state"] == "disabled"
