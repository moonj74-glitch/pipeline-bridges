"""The bars have to be found although the tempo moves, and never be claimed wrongly. A single tempo taken from the singing
found the bars in none of six real songs (Claude Code PC seat, 2027-01-01)."""
import shutil
import wave

import numpy as np
import pytest
from made_up_band import play

from song_package.beat import _page, bars, count_aloud, find, hear, other_ones, place

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="needs FFmpeg")


def judge(path, seed, beats=4, **how):
    """Right: nine of ten true bar lines fall on a bar line that was found. Or the others lie in a stretch that it calls unclear."""
    at, changes, bpm = play(path, seed, beats=beats, **how)
    r = np.random.default_rng(seed)
    heard = [t + r.normal(0, .05) for t in changes if r.random() < .85] + list(r.uniform(0, at[-1], len(changes) // 5))
    grid, why = bars(path, heard, beats)
    if grid is None:
        assert why
        return "not certain"
    d = place(grid, at[:-1]) / beats
    good = np.abs(d - np.round(d)) * beats < .3
    named = np.array([any(a - 8 <= t <= b + 8 for a, b in grid["weak"]) for t in at[:-1]])
    return "right" if good.mean() > .9 else "right, but for the stretch it names" if good[~named].mean() > .95 else "wrong"


@pytest.mark.parametrize("how, least", [({}, 3), ({"drums": False}, 4), ({"moving": 0}, 3), ({"early": .5}, 0), ({"beats": 3}, 3), ({"half": .7}, 0), ({"odd": 1}, 3)],
                         ids=["moving tempo", "no drums", "steady", "chords come early", "waltz", "chords inside the bar", "one odd bar"])
def test_bars_of_a_band(tmp_path, how, least):
    got = [judge(tmp_path / "a.wav", seed, **how) for seed in range(4)]
    assert "wrong" not in got and sum(g.startswith("right") for g in got) >= least, got


def test_when_the_music_does_not_tell_it_says_so(tmp_path):
    got = [judge(tmp_path / "a.wav", seed, drums=False, half=1, early=.5) for seed in range(4)]
    assert "wrong" not in got and "not certain" in got


def test_the_person_can_say_where_a_bar_begins(tmp_path):
    at, _, bpm = play(tmp_path / "a.wav", 3, half=1, early=.5)
    for bar in (0, 10):
        grid, _ = bars(tmp_path / "a.wav", [], 4, round(bpm), float(at[bar]) + .05)
        d = place(grid, at[:-1]) / 4
        assert (np.abs(d - np.round(d)) * 4 < .3).mean() > .9


@pytest.mark.parametrize("seconds, loud", [(5, .3), (30, 0), (30, .3)])
def test_silence_noise_and_very_short_sounds(tmp_path, seconds, loud):
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", ""))
        w.writeframes((np.random.default_rng(1).normal(0, loud, seconds * 22050).clip(-1, 1) * 30000).astype("<i2").tobytes())
    grid, why = bars(tmp_path / "a.wav", [])
    assert grid is None and why


def test_places_before_after_and_between_the_beats():
    grid = {"beats": np.array([1.0, 2.0, 3.0, 5.0]), "at": _page([3, 0, 1, 2], 4)}
    assert place(grid, [0, 1, 2.5, 4, 7]).tolist() == [2, 3, 4.5, 5.5, 7]


def test_a_bar_that_is_too_short_or_too_long_keeps_the_others_in_place():
    """A short bar gets a rest at its end, and a beat too many a bar of its own: the next bar starts where a bar starts."""
    assert _page([0, 1, 2, 3, 0, 1, 2, 0, 1, 2, 3, 3, 0], 4).tolist() == [0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 16]


def test_it_says_when_only_the_chords_tell_the_bar(tmp_path):
    """The Claude Code PC seat found a real song whose bar lines all moved to another beat without the named chords."""
    x = np.zeros(22050 * 60, np.float32)
    beats = np.arange(1, 59, .5)
    for i, b in enumerate(beats):  # the same drum on every beat, and one held chord: the sound tells no bar
        a = int(b * 22050)
        x[a:a + 2000] += .5 * np.sin(2 * np.pi * 70 * np.arange(2000) / 22050) * np.exp(-np.arange(2000) / 400)
        x[a:a + 11025] += (.25 if i % 4 == 1 else .15) * np.sin(2 * np.pi * 220 * np.arange(11025) / 22050)
    with wave.open(str(tmp_path / "a.wav"), "wb") as w:
        w.setparams((1, 2, 22050, 0, "NONE", ""))
        w.writeframes((x.clip(-1, 1) * 30000).astype("<i2").tobytes())
    told, _ = bars(tmp_path / "a.wav", list(beats[::4]), 4, 120)
    assert told and told["agree"] < .7
    at, changes, _ = play(tmp_path / "a.wav", 1)
    both, _ = bars(tmp_path / "a.wav", [], 4)
    if both:
        assert both["agree"] == 1
    assert bars(tmp_path / "a.wav", [], 4, None, 10.0)[0]["agree"] == 1


@pytest.mark.parametrize("seed, how", [(3, dict(half=1, early=.5, drums=False)), (1, {})])
def test_an_ear_can_put_the_bars_right(tmp_path, seed, how):
    """Whatever beat the computer chose: who counts along with the clicks and runs it again gets the right bars."""
    at, changes, bpm = play(tmp_path / "a.wav", seed, **how)
    grid, _ = find(tmp_path / "a.wav", changes, 4, round(bpm))
    count_aloud(tmp_path / "a.wav", grid, tmp_path / "counted.wav")
    assert abs(len(hear(tmp_path / "counted.wav")) - len(hear(tmp_path / "a.wav"))) < 100
    ones = other_ones(grid)
    high = ones[0][1]  # the high click, and the number that a person who hears the true bars counts there
    step = np.median(np.diff(at)) / 4
    said = 1 + round((high - at[at <= high + .3 * step][-1]) / step) % 4
    again, why = bars(tmp_path / "a.wav", changes, 4, round(bpm), dict(ones)[said])
    d = place(again, at[:-1]) / 4
    assert not why and (np.abs(d - np.round(d)) * 4 < .3).mean() > .9
