"""Round four. Claude (claude-opus-5-6), 2027-01-01. Made-up song, made-up words."""
import shutil

import pytest

from song_package import cli
from test_package import ask, package, pytestmark, song, text  # noqa: F401


@pytest.mark.parametrize("name", ["Lantern Hill.wav", "Full Mix.wav", "Lantern Hill (Master).wav", "01 Lantern Hill - Full Song.wav", "Another name.wav"])
def test_the_whole_song_among_the_stems_is_not_the_band(song, tmp_path, name, capsys):  # noqa: F811
    stems = tmp_path / "Stems"
    shutil.copytree(song[1], stems)
    shutil.copy(song[0], stems / name)
    cli.main(ask((song[0], stems, *song[2:]), tmp_path / "P", "--tempo", "90", "--key", "G major"))
    said = next(x for x in capsys.readouterr().out.splitlines() if "heard in the band without the voice" in x)
    assert name not in said and "Keys" in said


def test_every_page_and_file_says_that_ai_helped(package):  # noqa: F811
    notice, owner = cli.NOTICE, "Full Moon Music 2026"
    lacks = []
    for p in package.rglob("*"):
        if p.relative_to(package).parts[0].startswith(("1 ", "2 ", "8 ")) or p.is_dir():
            continue
        if p.suffix == ".pdf":
            said = text(p)
        elif p.suffix == ".docx":
            import docx
            said = "\n".join(x.text for x in docx.Document(p).sections[0].footer.paragraphs)
        else:
            said = p.read_bytes().decode("utf-8", "replace")
        if notice not in said or (p.suffix != ".txt" or "tab" in p.name) and owner not in said:
            lacks.append(p.name)
    assert not lacks


def test_a_midi_file_with_the_notice_is_still_whole(package):  # noqa: F811
    for p in package.rglob("*.mid"):
        raw = p.read_bytes()
        at, tracks = 14, 0
        while at < len(raw):
            assert raw[at:at + 4] == b"MTrk"
            at += 8 + int.from_bytes(raw[at + 4:at + 8], "big")
            tracks += 1
        assert at == len(raw) and tracks == int.from_bytes(raw[10:12], "big")


@pytest.mark.parametrize("more", [["--title", " "], ["--by", ""], ["--year", "26"], ["--ai-notice", " "], ["--bar-one", "nan"], ["--bar-one", "-4"], ["--tempo", "nan"]])
def test_an_answer_that_cannot_be_right_stops_before_the_work(song, tmp_path, more, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(cli, "listen", lambda *a: pytest.fail("the work began"))
    assert cli.main([*ask(song, tmp_path / "P"), *more]) == 2
    assert more[0] in capsys.readouterr().err and not list(tmp_path.iterdir())


def test_lyrics_in_two_byte_letters_stop_with_a_plain_word(song, tmp_path, capsys):  # noqa: F811
    words = tmp_path / "words.txt"
    words.write_bytes("Carry the lantern home".encode("utf-16-le"))
    assert cli.main(ask((song[0], song[1], words, *song[3:]), tmp_path / "P", timed=False)) == 2
    assert "UTF-8" in capsys.readouterr().err
