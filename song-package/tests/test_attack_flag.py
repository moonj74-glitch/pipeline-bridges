from song_package import cli, words


def test_a_flagged_line_keeps_its_chords_but_is_named():
    """Changed by Claude. Perplexity wanted no chords over a flagged line. Lyric Timer flags many lines whose time is
    right, so they keep their chords, and the page says which lines to look at first."""
    rows = [{"flagged": True, "start": 1, "word_starts": [1]}]
    parts, bare = cli.with_chords(words.sheet(["glint"]), rows, [{"start": 1, "chord": "G"}])
    assert bare == 0 and parts[0]["unsure"] == ["glint"]
