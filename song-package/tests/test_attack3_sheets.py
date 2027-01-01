from docx import Document

from song_package import cli, words
from test_attack_page import package  # noqa: F401


def test_timed_opening_title_is_sung(package, monkeypatch):
    rows = [{"text": "Fog", "start": 0, "word_starts": [0]}, {"text": ""},
            {"text": "Pale bells", "start": .5, "word_starts": [.5, .75]}]
    monkeypatch.setattr(cli, "time_words", lambda *args: {"lines": rows})
    out = package("Fog\n\nPale bells")
    doc = Document(next((out / "3 Lyric sheet").glob("*.docx")))
    assert [p.text for p in doc.paragraphs].count("Fog") == 2  # title and first lyric


def test_sung_echo_is_not_an_end_cue():
    parts = words.sheet(["Call across the water", "(Love without end)", "Call again"])
    assert "(Love without end)" in [text for part in parts for _, text in part["lines"]]


def test_spaced_pre_chorus_is_not_the_chorus():
    parts = words.sheet(["[Pre Chorus]", "Gather the sparks", "[Chorus]", "Let them fly"])
    assert [p["mark"] for p in parts] == ["(Pre-Chorus)", "(Chorus)"]


def test_harmony_guitar_is_not_a_singer():
    assert cli.part_of("Fog (Harmony Guitar).wav", "Fog") not in {"vocals", "backing vocals"}


def test_no_notes_names_missing_midi_and_tab(package):
    out = package("Pale bells")
    assert not (out / "5 MIDI and guitar tab").exists()
    page = (out / "READ ME FIRST.txt").read_text(encoding="utf-8-sig")
    missing = page.split("MISSING\n")[1].split("CHECK BEFORE")[0].lower()
    assert "midi" in missing and "tab" in missing, missing
