"""Round two: the repair boundaries, with no companion apps required."""
import xml.etree.ElementTree as ET

from song_package import cli, score, sheets, words


def test_wrap_untimed_line():
    # A timed line makes a chord sheet necessary; the next has no timing.
    lines = ["glow", "cloud " * 30 + "ember"]
    parts, bare = cli.with_chords(words.sheet(lines), [{"start": 1}, {"start": None}],
                                  [{"start": 1, "chord": "G"}])
    assert bare == 1
    body = sheets.rows({"title": "Mist", "by": "Ink"}, parts, True)
    rows = [r[1] for r in sheets._wrapped(body, 10) if r[0] == "chords"]
    assert " ".join(rows) == " ".join(lines)


def test_last_word_before_quick_line_break():
    rows = [{"start": 1, "word_starts": [1, 1.25]}, {"start": 1.5, "word_starts": [1.5]}]
    chords = [{"start": 1, "chord": "G"}, {"start": 1.25, "chord": "D"}]
    parts, _ = cli.with_chords(words.sheet(["red kite", "blue"]), rows, chords)
    assert parts[0]["lines"][0][2] == [(0, "G"), (4, "D")]


def test_title_before_underscore():
    assert cli.part_of("Voice_Lead Guitar.wav", "Voice") == "lead guitar"


def test_solo_guitar_label():
    assert cli.part_of("Solo Guitar.wav") == "lead guitar"


def test_parenthesized_repeat_instruction():
    parts = words.sheet(["[Verse 1]", "Mist", "(Chorus repeat)"])
    assert parts[-1]["mark"] == "(Chorus)" and not parts[-1]["lines"]


def test_chorus_repeated_after_matching_bridge():
    parts = words.sheet(["[Bridge]", "Tin rain", "[Chorus]", "Tin rain", "[Chorus]", "Tin rain"])
    assert [bool(p["lines"]) for p in parts] == [True, True, False]


def test_explicit_verse_after_matching_chorus():
    parts = words.sheet(["[Chorus]", "Tin rain", "[Verse 2]", "Tin rain"])
    assert parts[1]["mark"] == "" and parts[1]["lines"] == [[[3], "Tin rain"]]


def test_repeat_count_inside_heading():
    parts = words.sheet(["[Chorus]", "Tin rain", "(Chorus x2)"])
    assert parts[-1]["mark"] == "(Chorus) x2"


def test_divisions_change_at_barline():
    # Two 3/4 bars. The fifth note starts at 2 s, not the sixth.
    def bar(n, div, pitches):
        notes = "".join(f"<note><pitch><step>{s}</step><octave>4</octave></pitch>"
                        f"<duration>{div}</duration></note>" for s in pitches)
        return (f'<measure number="{n}"><attributes><divisions>{div}</divisions>'
                f'<time><beats>3</beats><beat-type>4</beat-type></time></attributes>{notes}</measure>')

    xml = ('<score-partwise><part id="P">' + bar(1, 4, "CDE") + bar(2, 2, "FGA")
           + '</part></score-partwise>')
    result, _ = score.add_words(xml, 0, 120, [(2, "glow")])
    assert ET.fromstring(result).findall(".//note")[4].findtext("lyric/text") == "glow"
