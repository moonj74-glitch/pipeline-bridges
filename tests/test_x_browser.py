import pytest
pytest.importorskip("tkinter")
from pipeline_bridges import suite_window as ui
from types import SimpleNamespace as Stub


def test_browser_refusal_is_not_open(monkeypatch):
    monkeypatch.setattr(ui.webbrowser, "open", lambda address: False)
    assert "could not" in ui.open_program({"page": "https://example.invalid/"}).lower()
