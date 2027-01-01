"""The whole road on a made-up song, with the real Song Catcher, FFmpeg and Verovio. Lyric Timer's answer is made up."""
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

import docx
import made_up
import pytest
from pypdf import PdfReader

from song_package import cli, sheets

CATCHER = Path(os.environ.get("SONG_CATCHER") or Path(os.environ.get("USERPROFILE") or Path.home()) / "CodeTests" / "song-catcher-private")
pytestmark = pytest.mark.skipif(not (CATCHER / "tools" / "listen.js").exists() or not shutil.which("node") or not (shutil.which("ffmpeg") or os.environ.get("FFMPEG")),
                                reason="needs Song Catcher, Node and FFmpeg")


def text(pdf):
    return "\n".join(p.extract_text() for p in PdfReader(pdf).pages)


@pytest.fixture(scope="module")
def song(tmp_path_factory):
    return made_up.build(tmp_path_factory.mktemp("song"))


def ask(song, out, *more, stems=True, timed=True):
    return ["make", "--song", str(song[0]), "--lyrics", str(song[2]), "--title", "Lantern Hill", "--by", "Jason Moon", "--year", "2026",
            "--song-catcher", str(CATCHER), "--out", str(out), *(["--stems", str(song[1])] if stems else []),
            *(["--timed", str(song[3])] if timed else []), *more]


@pytest.fixture(scope="module")
def package(song, tmp_path_factory):
    out = tmp_path_factory.mktemp("out") / "Package"
    assert cli.main(ask(song, out, "--tempo", "90", "--key", "G major")) == 1  # no lead guitar stem, so not complete
    return out


def test_copies_are_exact(song, package):
    same = lambda a, b: hashlib.sha256(a.read_bytes()).digest() == hashlib.sha256(b.read_bytes()).digest()
    assert same(song[0], package / "1 Song" / song[0].name)
    assert len(list((package / "2 Stems").iterdir())) == 3 and all(same(s, package / "2 Stems" / s.name) for s in song[1].iterdir())


def test_the_chord_sheet_is_laid_out_as_in_his_songbooks(package):
    for tag, folder in (("LYR", "3 Lyric sheet"), ("CRD", "4 Chord sheet")):
        said = text(package / folder / f"Lantern Hill ({tag}).pdf")
        lines = [x.strip() for x in said.splitlines() if x.strip()]
        assert lines[:4] == (["Lantern Hill", "Chords", "2026", "Written By Jason Moon"] if tag == "CRD" else ["Lantern Hill", "2026", "Written By Jason Moon", made_up.LINES[0]])
        assert said.count("(Chorus)") == 2 and said.count("Carry the lantern home") == 1
        assert "\u00a9 Full Moon Music 2026" in said and "Made with the help of AI." in said
        assert "[" not in said


def test_the_right_chords_stand_over_the_right_words(package):
    doc = docx.Document(package / "4 Chord sheet" / "Lantern Hill (CRD).docx")
    got = {}
    paragraphs = [p.text for p in doc.paragraphs]
    for over, line in zip(paragraphs, paragraphs[1:]):
        if line in made_up.LINES:
            got[line] = over.split("\t")
    # Two bars for each line; the second chord starts on its fifth beat
    want = [[made_up.PLAYED[2 * n], made_up.PLAYED[2 * n + 1]] for n in range(6)]
    want = {line: pair for line, pair in zip(made_up.VERSE1 + made_up.CHORUS + made_up.VERSE2, want)}
    assert got == want


def test_the_lead_chart_has_the_tune_the_chords_and_the_words(song, package):
    xml = (package / "7 Lead chart" / "Lantern Hill - Lead chart.musicxml").read_text(encoding="utf-8")
    step = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
    found = []
    for note in re.findall(r"<note>.*?</note>", xml):
        word = re.search(r"<text>(.*?)</text>", note)
        if word:
            s, alter, octave = (re.search(f"<{t}>(.*?)</{t}>", note) for t in ("step", "alter", "octave"))
            found.append((word.group(1), 12 * (int(octave.group(1)) + 1) + step[s.group(1)] + int(alter.group(1) if alter else 0)))
    assert found == [(word, midi) for _, word, midi in song[4]]
    said = text(package / "7 Lead chart" / "Lantern Hill - Lead chart.pdf")
    assert "DRAFT" in said and "kettle" in said and "Em" in said and "Tempo 90, key of G major" in said


def test_bass_and_midi(package):
    xml = (package / "6 Sheet music" / "Lantern Hill - Bass.musicxml").read_text(encoding="utf-8")
    assert "<sign>F</sign>" in xml and "<octave-change>-1</octave-change>" in xml
    assert {p.name for p in (package / "5 MIDI and guitar tab").iterdir()} == {"Lantern Hill - Bass.mid", "Lantern Hill - Vocal melody.mid", "Lantern Hill - Guitar tab of the melody.txt"}
    assert all(p.read_bytes()[:4] == b"MThd" for p in (package / "5 MIDI and guitar tab").glob("*.mid"))


def test_what_is_missing_is_named(package):
    page = (package / "READ ME FIRST.txt").read_text(encoding="utf-8-sig")
    assert "GUITAR PART, NOTE FOR NOTE" in page.split("MISSING")[1] and "Lantern Hill (Keys).wav" in page
    told = json.loads((package / "8 Heard by the computer" / "package.json").read_text(encoding="utf-8"))
    assert told["complete"] is False
    assert all(hashlib.sha256((package / n).read_bytes()).hexdigest() == h for n, h in told["files"].items())


def test_the_counted_song_is_there_to_judge_the_bars(package):
    page = (package / "READ ME FIRST.txt").read_text(encoding="utf-8-sig")
    assert (package / "8 Heard by the computer" / cli.COUNTED).stat().st_size > 1e6
    assert cli.COUNTED in page and "If it falls on 2, run it again with --bar-one" in page and "falls on 4" in page


def test_bars_set_by_ear_are_used(song, tmp_path, capsys):
    bar = 4 * made_up.BEAT
    assert cli.main(ask(song, tmp_path / "P", "--tempo", "90", "--bar-one", str(2 * bar), str(9 * bar))) == 1
    said = capsys.readouterr().out
    assert "start from the seconds you gave" in said and "were found by the computer" not in said and "Lead chart" in said


def test_without_stems_and_times_it_says_so_and_invents_nothing(song, tmp_path, monkeypatch, capsys):
    def no(*a):
        raise cli.Problem("Lyric Timer is not here.")
    monkeypatch.setattr(cli, "time_words", no)
    assert cli.main(ask(song, tmp_path / "P", stems=False, timed=False)) == 1
    said = capsys.readouterr().out
    assert said.startswith("NOT COMPLETE") and "MISSING: STEMS" in said and "MISSING: CHORD SHEET" in said
    assert "no vocal stem" in said and "is a guess" in said and "Lyric Timer is not here." in said
    assert not (tmp_path / "P" / "2 Stems").exists() and not (tmp_path / "P" / "4 Chord sheet").exists()
    assert (tmp_path / "P" / "3 Lyric sheet" / "Lantern Hill (LYR).pdf").exists()


def test_a_line_that_is_not_certain_stays_without_chords(song, tmp_path, capsys):
    rows = json.loads(song[3].read_text(encoding="utf-8"))
    rows["lines"][3].update(start=None, word_starts=[])
    other = tmp_path / "t.json"
    other.write_text(json.dumps(rows), encoding="utf-8")
    cli.main(ask(song, tmp_path / "P", "--timed", str(other), "--tempo", "90"))
    assert "1 of 6 lines on the chord sheet have no chords" in capsys.readouterr().out


@pytest.mark.parametrize("more, told", [(["--timed", "WRONG"], "another lyric file"), (["--tempo", "5"], "30 to 260")])
def test_wrong_input(song, tmp_path, capsys, more, told):
    if "WRONG" in more:
        wrong = tmp_path / "w.json"
        wrong.write_text('{"lines": [{"text": "other words"}]}', encoding="utf-8")
        more = ["--timed", str(wrong)]
    cli.main(ask(song, tmp_path / "P", *more))
    got = capsys.readouterr()
    assert told in got.out + got.err


def test_nothing_is_written_over(song, tmp_path, capsys):
    (tmp_path / "P").mkdir()
    (tmp_path / "P" / "mine.txt").write_text("mine")
    assert cli.main(ask(song, tmp_path / "P")) == 2
    assert [p.name for p in (tmp_path / "P").iterdir()] == ["mine.txt"] and "already there" in capsys.readouterr().err


@pytest.mark.parametrize("name, part", [("Song (Vocals).wav", "vocals"), ("Backing Vocals.wav", "backing vocals"), ("0 Lead Vocals.wav", "vocals"),
                                        ("BASS.wav", "bass"), ("Lead Guitar.wav", "lead guitar"), ("Guitar.wav", ""), ("Drums.wav", "drums")])
def test_stem_names(name, part):
    assert cli.part_of(name) == part


def test_a_long_song_goes_on_to_a_second_page_and_keeps_every_line(tmp_path):
    lines = [f"this is made up line number {n} of a very long song" for n in range(90)]
    parts = [{"mark": "(Bridge)" if k == 40 else "", "lines": [[[k], t, [(0, "G"), (12, "C#m7")]] for t in lines[k:k + 4]]} for k in range(0, 88, 4)]
    song = {"title": "Long", "by": "Jason Moon", "date": "2026", "foot": "\u00a9 Full Moon Music 2026"}
    sheets.write_pdf(tmp_path / "a.pdf", song, parts, True)
    pages = PdfReader(tmp_path / "a.pdf").pages
    said = [p.extract_text() for p in pages]
    assert len(pages) > 1 and all("\u00a9 Full Moon Music 2026" in s for s in said)
    assert all(t in "\n".join(said) for t in lines[:88]) and "\n".join(said).count("C#m7") == 88


def test_flats_sharps_beams_and_many_pages_are_drawn(tmp_path):
    """Chord names with a flat came out as black boxes at first."""
    from song_package import score
    names = ["Bbm", "Eb", "F#m7", "Ab/C", "Dbmaj7", "G#dim7"]
    notes = [{"midi": 58 + n % 20, "start": n * .25, "end": n * .25 + .2} for n in range(600)]
    got = cli.engrave(CATCHER, [{"notes": notes, "title": "Hard", "bpm": 120, "key": "Db", "chords": [{"start": n * 2, "chord": names[n % 6]} for n in range(70)]}])[0]
    xml = score.add_beams(got["xml"])
    assert xml.count(">begin</beam>") == xml.count(">end</beam>") == 300  # two eighths in each beat
    pages = score.write_pdf(tmp_path / "a.pdf", xml, {"title": "Hard", "by": "Jason Moon", "foot": "x"}, "Lead chart", "")
    said = text(tmp_path / "a.pdf")
    assert pages > 1 and all(name in said for name in names) and f"{pages} of {pages}" in said


def test_a_waltz_has_three_beats_in_a_bar(song, tmp_path):
    cli.main(ask(song, tmp_path / "P", "--tempo", "90", "--key", "G", "--beats", "3", "--bar-one", "0"))
    xml = (tmp_path / "P" / "7 Lead chart" / "Lantern Hill - Lead chart.musicxml").read_text(encoding="utf-8")
    assert "<beats>3</beats>" in xml
    bars = [sum(map(int, re.findall(r"<duration>(\d+)</duration>", b))) for b in re.findall(r"<measure.*?</measure>", xml, re.S)]
    assert set(bars) == {12}


def test_lyric_timer_is_started_where_the_launcher_says(song, tmp_path, monkeypatch):
    """On Jason's PC it has its own Python and its own folders."""
    home = tmp_path / "timer" / "lyric_timer"
    home.mkdir(parents=True)
    (home / "__init__.py").write_text("")
    (home / "__main__.py").write_text(
        "import shutil, sys\na = sys.argv\nout = a[a.index('--output') + 1]\nassert '--run' in a\n"
        f"shutil.copy({str(song[3])!r}, out + '.confidence.json')\n")
    monkeypatch.setenv("LYRIC_TIMER_PATH", str(home.parent))
    monkeypatch.setenv("LYRIC_TIMER_PYTHON", sys.executable)
    cli.main(ask(song, tmp_path / "P", "--tempo", "90", "--key", "G", timed=False))
    assert (tmp_path / "P" / "4 Chord sheet" / "Lantern Hill (CRD).pdf").exists()


@pytest.mark.parametrize("gone", ["verovio", "reportlab", "docx"])
def test_a_missing_package_is_named_before_anything_starts(song, tmp_path, capsys, monkeypatch, gone):
    """On a real song it worked for minutes first (found by Claude Code PC seat, 2027-01-01)."""
    real = cli.importlib.util.find_spec
    monkeypatch.setattr(cli.importlib.util, "find_spec", lambda name, *a: None if name == gone else real(name, *a))
    monkeypatch.setattr(cli, "listen", lambda *a: pytest.fail("It began to work."))
    assert cli.main(ask(song, tmp_path / "P")) == 2
    told = capsys.readouterr().err
    assert cli.NEEDS[gone] in told and "pip install" in told and not list(tmp_path.iterdir())


def test_a_try_that_stops_leaves_nothing_in_the_way(song, tmp_path, monkeypatch, capsys):
    def stop(*a):
        raise cli.Problem("It stopped here.")
    with monkeypatch.context() as m:
        m.setattr(cli, "engrave", stop)
        assert cli.main(ask(song, tmp_path / "P")) == 2
    assert not list(tmp_path.iterdir()) and "It stopped here." in capsys.readouterr().err
    assert cli.main(ask(song, tmp_path / "P")) == 1 and (tmp_path / "P").is_dir()


def test_an_unfinished_folder_from_somewhere_else_is_not_touched(song, tmp_path, capsys):
    old = tmp_path / "P (unfinished)"
    old.mkdir()
    (old / "mine.txt").write_text("mine")
    assert cli.main(ask(song, tmp_path / "P")) == 2
    assert (old / "mine.txt").exists() and "Move it away first" in capsys.readouterr().err


def test_every_chord_starts_a_bar_although_the_singer_comes_in_early(tmp_path, capsys):
    """Two bars are played first, the singer starts one beat before the third, and nobody tells the tempo."""
    song = made_up.build(tmp_path, lead=2, early=1)
    cli.main(ask(song, tmp_path / "P", "--key", "G"))
    told = json.loads((tmp_path / "P" / "8 Heard by the computer" / "package.json").read_text(encoding="utf-8"))
    assert abs(told["tempo"] - 90) < 1 and "SHEET MUSIC" not in capsys.readouterr().out
    for part in ("7 Lead chart/Lantern Hill - Lead chart", "6 Sheet music/Lantern Hill - Bass"):
        bars = re.findall(r"<measure.*?</measure>", (tmp_path / "P" / f"{part}.musicxml").read_text(encoding="utf-8"), re.S)
        names = [re.findall(r"<root-step>(.)</root-step>", b) for b in bars]
        assert all(len(n) <= 1 for n in names) and sum(map(len, names)) >= 13
        assert all(re.search(r"(<measure[^>]*>|</attributes>|</direction>)<harmony>", b) and "<offset" not in b for b, n in zip(bars, names) if n)


def test_without_clear_bars_there_is_no_sheet_music_but_everything_else(song, tmp_path, capsys):
    """A four-beat song that is called a waltz has no clear bars. A page with wrong bar lines is worse than none."""
    cli.main(ask(song, tmp_path / "P", "--beats", "3"))
    said = capsys.readouterr().out
    assert "MISSING: SHEET MUSIC AND LEAD CHART" in said and "--bar-one" in said
    assert sorted(p.name[0] for p in (tmp_path / "P").iterdir()) == list("123458R")
    assert (tmp_path / "P" / "4 Chord sheet" / "Lantern Hill (CRD).pdf").exists()


def test_no_times_and_no_clear_bars_at_once(song, tmp_path, monkeypatch, capsys):
    def no(*a):
        raise cli.Problem("Lyric Timer is not here.")
    monkeypatch.setattr(cli, "time_words", no)
    assert cli.main(ask(song, tmp_path / "P", "--beats", "3", timed=False)) == 1
    said = capsys.readouterr().out
    assert "Lyric Timer is not here." in said and "does not tell clearly where a bar begins" in said


@pytest.mark.parametrize("name, part", [("The Singer (Bass).wav", "bass"), ("The Singer (Vocals).wav", "vocals"), ("The Singer (Instrumental - The Wolf).wav", "instrumental"),
                                        ("The Singer - Backing Vocals.wav", "backing vocals"), ("The Singer no vocals.mp3", "instrumental"), ("The Singer (Keys).wav", ""), ("drums.wav", "drums")])
def test_what_is_in_a_stem(name, part):
    assert cli.part_of(name, "The Singer") == part


def test_an_instrumental_alone_is_enough_for_the_chords(song, tmp_path, capsys):
    folder = tmp_path / "s"
    folder.mkdir()
    shutil.copy2(song[1] / "Lantern Hill (Keys).wav", folder / "Lantern Hill (Instrumental).wav")
    cli.main([*ask(song, tmp_path / "P", "--tempo", "90", stems=False), "--stems", str(folder)])
    said = capsys.readouterr().out
    assert "without the voice: Lantern Hill (Instrumental).wav" in said and "no vocal stem" in said and "Lead chart" in said
    assert {p.name for p in (tmp_path / "P" / "8 Heard by the computer").iterdir()} >= {"Whole song", "Band without the voice"}


def test_stems_of_another_length_are_not_trusted_for_the_chords(song, tmp_path, capsys):
    folder = tmp_path / "s"
    shutil.copytree(song[1], folder)
    with cli.beat.wave.open(str(song[1] / "Lantern Hill (Keys).wav")) as r, cli.beat.wave.open(str(folder / "Lantern Hill (Keys).wav"), "wb") as w:
        w.setparams(r.getparams())
        w.writeframes(r.readframes(20 * 44100))
    cli.main([*ask(song, tmp_path / "P", "--tempo", "90", stems=False), "--stems", str(folder)])
    assert "not as long as the song: Lantern Hill (Keys).wav" in capsys.readouterr().out


def test_midi_keeps_the_times_of_the_recording(tmp_path):
    """Also when the tempo moves. The page counts beats; the MIDI has to run along with the song."""
    notes = [{"midi": 60 + n, "start": s, "end": s + .2} for n, s in enumerate((.5, 1.0, 1.7, 2.6))]
    got = cli.engrave(CATCHER, [{"notes": [{**n, "start": k * .5, "end": k * .5 + .4} for k, n in enumerate(notes)], "heard": notes, "title": "T",
                                 "bpm": 120, "tempo": 77, "key": "C", "chords": []}])[0]
    data = cli.base64.b64decode(got["midi"])
    per_beat, tempo = int.from_bytes(data[12:14], "big"), int.from_bytes(data[data.index(b"\xff\x51\x03") + 3:][:3], "big")
    track = data[data.index(b"MTrk", 14 if data.count(b"MTrk") == 1 else data.index(b"MTrk") + 4) + 8:] if data.count(b"MTrk") > 1 else data[data.index(b"MTrk") + 8:]
    t, i, found = 0, 0, []
    while i < len(track):
        step = 0
        while True:
            step, more, i = step << 7 | track[i] & 127, track[i] & 128, i + 1
            if not more:
                break
        t, kind = t + step, track[i]
        if kind == 0xff:
            if track[i + 1] == 0x2f:
                break
            i += 3 + track[i + 2]
        else:
            if kind & 0xf0 == 0x90 and track[i + 2]:
                found.append(t / per_beat * tempo / 1e6)
            i += 2 if kind & 0xf0 in (0xc0, 0xd0) else 3
    assert found == pytest.approx([.5, 1.0, 1.7, 2.6], abs=.01)
