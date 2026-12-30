import pytest
pytest.importorskip("tkinter")
from pipeline_bridges import suite_window as ui
from types import SimpleNamespace as Stub


def test_relative_input_not_rebased_to_home(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    job = {"tool": "song-catcher", "fields": [("sound", "Sound", "file", "")]}
    sent = []
    monkeypatch.setattr(ui, "begin", lambda args, **kw: sent.append(args))
    monkeypatch.setattr(ui.threading, "Thread", lambda **kw: Stub(start=lambda: None))
    w = Stub(job=job, inputs={"sound": Stub(get=lambda: "take.wav")}, state={}, results={},
             stop={}, buttons=[], write=lambda *a, **kw: None, listen=None)
    ui.Window.go(w, ["{sound}"], False)
    assert sent[0][-1] == str(tmp_path / "take.wav")
