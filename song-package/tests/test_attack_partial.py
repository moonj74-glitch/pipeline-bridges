from types import SimpleNamespace

import numpy as np

from song_package import cli, score


def test_untimed_word_is_included_in_missing_word_count(tmp_path, monkeypatch):
    monkeypatch.setattr(score, "write_pdf", lambda *args: None)
    xml = ("<score-partwise><part><measure><note><pitch><step>C</step><octave>4</octave>"
           "</pitch><duration>4</duration></note></measure></part></score-partwise>")
    grid = {"beats": np.array([0., .5]), "at": np.array([0., 1.]), "tempo": 120}
    rows = [{"text": "tin rain", "start": 0, "word_starts": [0, None]}]
    check = []
    cli.draw(SimpleNamespace(file_title="Fog"), tmp_path, {}, [("Vocal melody", True)],
             [{"xml": xml, "origin": 0}], rows, grid, "120", [], check)
    assert any("1 of 2" in warning for warning in check), check
