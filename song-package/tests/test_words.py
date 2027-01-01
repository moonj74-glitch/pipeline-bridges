import pytest

from song_package.words import chords_over, plain, sheet

SONG = """[Verse 1]
one two three
four five

[Chorus]
hey now
ho now

[Guitar Solo]

[Chorus]
Hey, now!
ho now

[Chorus]
hey now
ho now

[Bridge]
over it
""".splitlines()


def marks(lines):
    return [(p["mark"], [t for _, t in p["lines"]]) for p in sheet(lines)]


def test_a_chorus_is_printed_once_and_then_only_named():
    assert marks(SONG) == [("", ["one two three", "four five"]), ("(Chorus)", ["hey now", "ho now"]), ("(Guitar Solo)", []),
                           ("(Chorus) x2", []), ("(Bridge)", ["over it"])]
    assert sheet(SONG)[1]["lines"] == [[[5, 11, 15], "hey now"], [[6, 12, 16], "ho now"]]


def test_without_any_headings_a_repeated_verse_is_the_chorus():
    assert marks("a b\n\nhey now\n\nc d\n\nhey now".splitlines()) == [("", ["a b"]), ("(Chorus)", ["hey now"]), ("", ["c d"]), ("(Chorus)", [])]


def test_a_changed_last_chorus_is_printed_in_full():
    assert marks("[Chorus]\nhey now\n\n[Chorus]\nhey now\nand for ever".splitlines()) == [
        ("(Chorus)", ["hey now"]), ("(Chorus)", ["hey now", "and for ever"])]


@pytest.mark.parametrize("head, mark", [("(Chorus) x2", "(Chorus) x2"), ("[Chorus 2 - louder]", "(Chorus)"), ("Chorus:", "(Chorus)"),
                                        ("[Pre-Chorus]", "(Pre-Chorus)"), ("[Outro]", "(Outro)"), ("[Verse 3]", "")])
def test_headings(head, mark):
    assert marks([head, "some words"]) == [(mark, ["some words"])]


def test_a_sung_line_about_a_bridge_is_not_a_heading():
    assert marks(["Under the bridge we waited", "(oh the bridge was cold"]) == [("", ["Under the bridge we waited", "(oh the bridge was cold"])]


ROW = {"start": 1, "word_starts": [1, 1.5, 2, 2.4]}


@pytest.mark.parametrize("chords, over", [
    ([(0, "G")], [(0, "G")]),                                   # the chord that already sounds
    ([(0, "G"), (1.1, "D")], [(0, "D")]),                       # a change as the line begins replaces it
    ([(0, "G"), (2.05, "D")], [(0, "G"), (10, "D")]),           # over the word that is sung when it changes
    ([(0, "G"), (4, "C")], [(0, "G"), (18, "C")]),              # after the last word
    ([(0, "G"), (1.5, "N"), (2, "G")], [(0, "G")]),             # a quiet moment is not a change
    ([(0, "G"), (9, "C")], [(0, "G")]), ([], [])])              # after this line; no chords at all
def test_where_a_chord_stands(chords, over):
    assert chords_over("hey there my love", ROW, [{"start": a, "chord": c} for a, c in chords], 5) == over


def test_a_line_without_a_sure_time_gets_no_chords():
    assert chords_over("hey", {"start": None}, [{"start": 0, "chord": "G"}], 5) is None


def test_words_are_counted_as_lyric_timer_counts_them():
    """A hyphen makes two words and an apostrophe none. Checked against Lyric Timer itself when it is there."""
    lines = ["Ain't no half-way café, 9 o’clock", "—", "ÉTÉ rock'n'roll"]
    assert plain(lines[0]) == ["aint", "no", "half", "way", "cafe", "9", "oclock"]
    align = pytest.importorskip("lyric_timer.align")
    assert [plain(x) for x in lines] == [align.comparison_words(x) for x in lines]
    row = {"start": 1, "word_starts": [1, 2, 3, None, 4, 5, 6]}
    assert chords_over(lines[0], row, [{"start": 0, "chord": "G"}, {"start": 4, "chord": "D"}], 9) == [(0, "G"), (lines[0].index("café"), "D")]
