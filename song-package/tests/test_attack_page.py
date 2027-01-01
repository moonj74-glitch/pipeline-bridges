"""Exercise real package writing without either companion program."""
import wave
from types import SimpleNamespace

import pytest
from docx import Document

from song_package import cli


@pytest.fixture
def package(tmp_path, monkeypatch):
    # Only the presence check needs a marker. No external program is launched.
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "listen.js").touch()
    sound = tmp_path / "fog.wav"
    with wave.open(str(sound), "wb") as wav:
        wav.setparams((1, 2, 22050, 0, "NONE", ""))
        wav.writeframes(bytes(44100))
    monkeypatch.setattr(cli.beat, "hear", lambda _: [0] * 22050)
    monkeypatch.setattr(cli, "listen", lambda *a: {"notes": [], "chords": []})
    monkeypatch.setattr(cli, "time_words", lambda *a: {"lines": []})

    def run(text):
        lyrics = tmp_path / "fog.txt"
        lyrics.write_text(text, encoding="utf-8")
        out = tmp_path / "package"
        args = SimpleNamespace(song=sound, lyrics=lyrics, out=out, song_catcher=tmp_path,
                               timed=None, stems=None, title="Fog", file_title="Fog",
                               by="Ink", year=2027, owner="Ink", date=None, ai_notice="AI",
                               tempo=120, key="C", beats=4, bar_one=None)
        cli.build(args, tmp_path / "staging")
        return out
    return run


def test_missing_chord_sheet_and_tab_not_promised(package):
    out = package("Tin rain")
    assert not (out / "4 Chord sheet").exists()
    assert not (out / "5 MIDI and guitar tab").exists()
    page = (out / "READ ME FIRST.txt").read_text(encoding="utf-8-sig")
    assert "The chord sheet and the tab of the melody are there" not in page


def test_missing_counted_audio_is_named(package):
    out = package("Tin rain")
    assert not (out / "8 Heard by the computer" / cli.COUNTED).exists()
    missing = (out / "READ ME FIRST.txt").read_text(encoding="utf-8-sig").split(
        "MISSING\n")[1].split("CHECK BEFORE")[0]
    assert "count" in missing.lower()


def test_first_explicit_verse_is_not_title_metadata(package):
    out = package("[Verse 1]\nFog\n[Chorus]\nTin rain")
    doc = Document(next((out / "3 Lyric sheet").glob("*.docx")))
    assert [p.text for p in doc.paragraphs].count("Fog") == 2  # title and sung verse


def test_a_file_with_voice_and_bass_is_not_used_as_the_voice_or_the_band(package, tmp_path, monkeypatch):
    stems = tmp_path / "stems"
    stems.mkdir()
    (stems / "Vocals and Bass.wav").write_bytes((tmp_path / "fog.wav").read_bytes())
    asked, build = [], cli.build

    def listen(catcher, sound, *rest):
        asked.append(sound.name)
        return {"notes": [], "chords": [], "key": {"name": "C", "half_steps_by_quarter": [0, 2, 2, 2]}}
    monkeypatch.setattr(cli, "listen", listen)
    monkeypatch.setattr(cli, "build", lambda args, making: build(SimpleNamespace(**{**vars(args), "stems": stems}), making))
    page = (package("Tin rain") / "READ ME FIRST.txt").read_text(encoding="utf-8-sig")
    assert asked == ["fog.wav"] and "More than one part is in the same file" in page and "0, 2, 2, 2" in page
