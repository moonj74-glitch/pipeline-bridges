"""Known chord and word times, independent of either listening program."""
from song_package import cli, words


def test_final_chorus_key_lift_is_not_silently_lost():
    lines = ["[Chorus]", "Copper sky", "[Final Chorus]", "Copper sky"]
    rows = [{}, {"start": 0, "end": 2, "word_starts": [0, 1]},
            {}, {"start": 8, "end": 10, "word_starts": [8, 9]}]
    changes = [{"start": 0, "chord": "G"}, {"start": 8, "chord": "A"}]
    parts, _ = cli.with_chords(words.sheet(lines), rows, changes)
    printed = [c for p in parts for _, _, over in p["lines"] for _, c in over]
    assert printed == ["G", "A"], parts


def test_change_on_way_not_home():
    # Lyric Timer gives half, way and home three separate onsets.
    line = "half-way home"
    row = {"start": 0, "word_starts": [0, .75, 1]}
    changes = [{"start": 0, "chord": "C"}, {"start": .75, "chord": "G"}]
    over = words.chords_over(line, row, changes, 2)
    assert any(at < line.index("home") and chord == "G" for at, chord in over), over


def test_two_changes_under_one_held_word():
    row = {"start": 0, "end": 4, "word_starts": [0]}
    changes = [{"start": t, "chord": c} for t, c in enumerate("CFG")]
    over = words.chords_over("Stay", row, changes, 4)
    assert [name for _, name in over] == ["C", "F", "G"]
