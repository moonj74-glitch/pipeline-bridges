"""A file with a voice in it is never the band alone. GPT, 2027-01-01."""
import pytest

from song_package.cli import part_of


@pytest.mark.parametrize("name", ["Vocals and Instrumental.wav", "Instrumental + Vocals.wav", "Mist (Instrumental with backing vocals).wav", "Vocals_Instrumental.wav"])
def test_a_voice_next_to_the_band(name):
    assert part_of(name) == "several with voice"


@pytest.mark.parametrize("name", ["Instrumental.wav", "No Vocals.wav", "Mist (Karaoke).wav", "Instrumental (no vocals).wav", "Instrumental - without the voice.wav",
                                  "Mist (Vocals removed).wav", "Mist (Minus One).wav", "Instrumental_NoVocals.wav"])
def test_the_band_alone(name):
    assert part_of(name) == "instrumental"
