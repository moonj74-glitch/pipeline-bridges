"""The bars have to be found although the tempo moves, and never be claimed wrongly. A single tempo taken from the singing
found the bars in none of six real songs (Claude Code PC seat, 2027-01-01)."""
import shutil
import wave

import numpy as np
import pytest
from made_up_band import play

from song_package.beat import bars, place

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def judge(path, seed, beats=4, **how):
    """"right", "wrong" or "not certain". Right: nine of ten true bar lines fall on a bar line that was found."""
    at, changes, bpm = play(path, seed, beats=beats, **how)
    r = np.random.default_rng(seed)
    heard = [t + r.normal(0, .05) for t in changes if r.random() < .85] + list(r.uniform(0, at[-1], len(changes) // 5))
    grid, why = bars(path, heard, beats)
    if grid is None:
        assert why
        return "not certain"
    d = place(grid, at[:-1:beats]) / beats
    return "right" if (np.abs(d - np.round(d)) * beats < .3).mean() > .9 else "wrong"


@pytest.mark.parametrize("how, least", [({}, 5), ({"drums": False}, 6), ({"moving": 0}, 6), ({"early": .5}, 1), ({"beats": 3}, 5), ({"half": .7}, 0)],
                         ids=["moving tempo", "no drums", "steady", "chords come early", "waltz", "chords inside the bar"])
def test_bars_of_a_band(tmp_path, how, least):
    got = [judge(tmp_path / "a.wav", seed, **how) for seed in range(7)]
    assert "wrong" not in got and got.count("right") >= least, got


def test_when_the_music_does_not_tell_it_says_so(tmp_path):
    got = [judge(tmp_path / "a.wav", seed, drums=False, half=1, early=.5) for seed in range(7)]
    assert "wrong" not in got and "not certain" in got


def test_the_person_can_say_where_a_bar_begins(tmp_path):
    at, _, bpm = play(tmp_path / "a.wav", 3, half=1, early=.5)
    for bar in (0, 10):
        grid, _ = bars(tmp_path / "a.wav", [], 4, round(bpm), float(at[bar * 4]) + .05)
        d = place(grid, at[:-1:4]) / 4
        assert (np.abs(d - np.round(d)) * 4 < .3).mean() > .9


@pytest.mark.parametrize("seconds, loud", [(5, .3), (30, 0), (30, .3)])
def test_silence_noise_and_very_short_sounds(tmp_path, seconds, loud):
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", ""))
        w.writeframes((np.random.default_rng(1).normal(0, loud, seconds * 22050).clip(-1, 1) * 30000).astype("<i2").tobytes())
    grid, why = bars(tmp_path / "a.wav", [])
    assert grid is None and why


def test_places_before_after_and_between_the_beats():
    grid = {"beats": np.array([1.0, 2.0, 3.0, 5.0]), "first": 1}
    assert place(grid, [0, 1, 2.5, 4, 7]).tolist() == [-2, -1, .5, 1.5, 3]
