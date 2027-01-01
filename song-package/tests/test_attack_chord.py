from song_package.words import chords_over


def test_change_exactly_on_second_eighth_note():
    row = {"start": 1, "word_starts": [1, 1.25]}
    chords = [{"start": 1, "chord": "G"}, {"start": 1.25, "chord": "D"}]
    assert chords_over("red kite", row, chords, 2) == [(0, "G"), (4, "D")]
