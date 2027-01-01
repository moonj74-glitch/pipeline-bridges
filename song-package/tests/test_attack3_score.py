"""Check the actual exported MusicXML and the entries used by READ ME FIRST."""
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from song_package import cli, score


def draw(tmp_path, monkeypatch, name, main):
    monkeypatch.setattr(score, "write_pdf", lambda *args: None)
    xml = ('<score-partwise><part-list><score-part id="P"><part-name>Melody</part-name>'
           '</score-part></part-list><part id="P"><measure number="1"><note><pitch>'
           '<step>C</step><octave>4</octave></pitch><duration>4</duration></note>'
           '</measure></part></score-partwise>')
    made = []
    cli.draw(SimpleNamespace(file_title="Fog"), tmp_path, {}, [(name, main)],
             [{"xml": xml, "origin": 0}], [], {"tempo": 120}, "120", made, [])
    return made


def test_guitar_musicxml_names_the_instrument(tmp_path, monkeypatch):
    draw(tmp_path, monkeypatch, "Lead guitar", False)
    path = tmp_path / "6 Sheet music" / "Fog - Lead guitar.musicxml"
    assert "guitar" in ET.parse(path).findtext(".//part-name").lower()


def test_wordless_chart_not_advertised_with_words(tmp_path, monkeypatch):
    made = draw(tmp_path, monkeypatch, "Vocal melody", True)
    chart = tmp_path / "7 Lead chart" / "Fog - Lead chart.musicxml"
    assert not ET.parse(chart).findall(".//lyric")
    assert not any("and words" in entry.lower() for entry in made), made
