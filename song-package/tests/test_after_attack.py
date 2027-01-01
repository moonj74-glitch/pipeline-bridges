"""The other side of the repairs: what was right must stay right. Claude (claude-opus-5-6), 2027-01-01."""
import pytest

from song_package import sheets
from song_package.cli import part_of
from song_package.words import _heading, chords_over, sheet


@pytest.mark.parametrize("line", ["(Chorus)", "(Chorus x2)", "(Chorus) x2", "(Guitar Solo)", "(Last Chorus)", "(Guitar and Harmonica Solo)",
                                  "[Chorus 2 - louder]", "[The End]", "(Verse 2)", "Chorus:", "(Pre-Chorus)", "(Bridge - softly)", "[Verse 1: both]"])
def test_names_of_parts(line):
    assert _heading(line)


@pytest.mark.parametrize("line", ["(we never end)", "(the end)", "(my solo)", "(bridge over water)", "(don't end)", "(oh, break my heart)"])
def test_words_that_are_sung(line):
    assert not _heading(line)


def test_a_repeat_without_a_name_or_with_another_name_for_a_chorus_is_printed_once():
    for head in ("", "[Refrain]", "[Final Chorus]"):
        parts = sheet(["[Chorus]", "Tin rain!", "", *([head] if head else []), "tin rain"])
        assert [bool(p["lines"]) for p in parts] == [True, False], head


@pytest.mark.parametrize("name, part", [("Bass.wav", "bass"), ("Fog Solo.wav", "lead guitar"), ("Guitar Solo.wav", "lead guitar"), ("Kick.wav", "drums"),
                                        ("Fog (Bass).wav", "bass"), ("Foghorn.wav", ""), ("Bass Vocals.wav", "vocals")])
def test_parts(name, part):
    assert part_of(name, "Fog") == part


def test_a_chord_just_after_the_first_word_stands_over_it():
    row = {"start": 1, "word_starts": [1, 2]}
    assert chords_over("red kite", row, [{"start": 0, "chord": "C"}, {"start": 1.2, "chord": "G"}], 3) == [(0, "G")]


def test_chords_go_with_their_words_to_the_next_line():
    text = "rain " * 32 + "cinder"
    body = list(sheets._wrapped([("chords", text, [(0, "G"), (len(text) - 6, "D")])], 10))
    assert len(body) > 1 and " ".join(r[1] for r in body) == text
    assert body[0][2] == [(0, "G")] and body[-1][1][body[-1][2][-1][0]:] == "cinder"


@pytest.mark.parametrize("name, part", [("Vocals and Bass.wav", "several with voice"), ("Lead Guitar + Bass.wav", "several"), ("Drums & Bass.wav", "drums and bass"),
                                        ("Fog - Vocals_and_Keys.wav", "several with voice"), ("Lead and Bass Guitar.wav", "several"), ("Fog (Piano, Bass).wav", "several"),
                                        ("Drums and Percussion.wav", "drums"), ("Bass Vocals.wav", "vocals"), ("Bass Drum.wav", "drums"), ("Lead Guitar.wav", "lead guitar"),
                                        ("Lead and Backing Vocals.wav", "several with voice"), ("Instrumental (no vocals and drums).wav", "instrumental"),
                                        ("Sand and Sea - Bass.wav", "bass"), ("Band.wav", ""), ("Synth and Strings.wav", "")])
def test_two_parts_in_one_file(name, part):
    """Found by GPT, January 1, 2027: "Vocals and Bass.wav" was taken for the voice alone."""
    assert part_of(name, "Fog") == part


def test_repeat_words_are_not_taken_from_the_song():
    assert sheet(["Hold on", "(break again)"])[0]["lines"][1][1] == "(break again)"
    assert sheet(["Mist", "", "(Guitar Solo x2)"])[1]["mark"] == "(Guitar Solo) x2"
    assert sheet(["[Chorus]", "Mist", "(Chorus 2)"])[1]["mark"] == "(Chorus)"
    assert sheet(["[Chorus]", "Mist", "(Chorus twice)"])[1]["mark"] == "(Chorus) x2"


def test_the_same_words_as_verse_then_without_a_name():
    parts = sheet(["[Verse 1]", "Tin rain", "", "Tin rain"])
    assert [p["lines"][0][1] for p in parts] == ["Tin rain", "Tin rain"] and not parts[1]["mark"]


def test_a_chorus_heard_differently_is_still_printed_once():
    from song_package import cli
    lines = ["[Chorus]", "Copper sky", "[Chorus]", "Copper sky"]
    rows = [{}, {"start": 0, "end": 2, "word_starts": [0, 1]}, {}, {"start": 8, "end": 10, "word_starts": [8, 9]}]
    for later in (["G", "C"], ["A", "C"], ["G", "D"]):  # the same, or one chord heard as another: no new key
        changes = [{"start": t, "chord": c} for t, c in zip((0, 1, 8, 9), ["G", "C", *later])]
        parts, _ = cli.with_chords(sheet(lines), rows, changes)
        assert [p["mark"] for p in parts] == ["(Chorus)", "(Chorus)"] and not parts[1]["lines"], later


def test_two_plain_choruses_then_one_in_a_new_key():
    from song_package import cli
    lines = ["[Chorus]", "Copper sky", "[Chorus]", "Copper sky", "[Chorus]", "Copper sky", "[Chorus]", "Copper sky"]
    rows, changes = [], []
    for n, names in enumerate((["G", "C"], ["G", "C"], ["G", "C"], ["A", "D"])):
        rows += [{}, {"start": 8 * n, "end": 8 * n + 2, "word_starts": [8 * n, 8 * n + 1]}]
        changes += [{"start": 8 * n + k, "chord": c} for k, c in enumerate(names)]
    parts, _ = cli.with_chords(sheet(lines), rows, changes)
    assert [(p["mark"], bool(p["lines"])) for p in parts] == [("(Chorus)", True), ("(Chorus) x2", False), ("(Chorus)", True)]
    assert [c for *_, over in parts[2]["lines"] for _, c in over] == ["A", "D"]
