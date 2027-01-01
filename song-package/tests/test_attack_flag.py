from song_package import cli, words


def test_flagged_line_is_bare_even_with_an_estimated_start():
    rows = [{"flagged": True, "start": 1, "word_starts": [1]}]
    _, bare = cli.with_chords(words.sheet(["glint"]), rows, [{"start": 1, "chord": "G"}])
    assert bare == 1
