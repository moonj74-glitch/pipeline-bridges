from song_package.cli import part_of


def test_bass_drum_is_not_a_pitched_bass():
    assert part_of("Bass Drum.wav") == "drums"
