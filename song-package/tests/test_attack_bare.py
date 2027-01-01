from song_package import cli, words


def test_no_chord_symbol_cannot_make_a_chord_sheet():
    rows = [{"start": 1, "word_starts": [1]}]
    _, bare = cli.with_chords(words.sheet(["glint"]), rows, [{"start": 0, "chord": "N"}])
    assert bare == 1
