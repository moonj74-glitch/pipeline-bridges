"""Where the beats and the bar lines are. A singer often starts before the first full bar, and a tempo that is off by one
percent puts the bar lines two beats wrong after three minutes. Chords mostly change on the first beat of a bar, so they tell."""
from __future__ import annotations

import cmath
import math


def _pull(times, beat):
    """How well the times fit a beat of this length (0 to 1), and where that beat falls."""
    total = sum(cmath.exp(2j * math.pi * t / beat) for t in times)
    return abs(total) / len(times), (cmath.phase(total) / (2 * math.pi)) % 1 * beat


def fit(bpm: float, notes: list, changes: list, beats: int = 4, given: bool = False):
    """(beats in a minute, the time of a first beat of a bar, is that certain). The tempo is only tuned a little, never
    halved or doubled. Without clear evidence the bar starts at the first note, as Song Catcher does."""
    starts = [n["start"] for n in notes]
    first = starts[0] if starts else 0.0
    if len(starts) < 8 or len(changes) < 6:
        return bpm, first, False
    wide = 0.005 if given else 0.1
    long = max(*starts, *changes) - min(*starts, *changes)
    steps = max(8, int(wide * bpm / 60 * long * 8))  # fine enough that the last beat moves by an eighth of a beat at most

    def score(b):  # the chords tell the bars, the notes tell the half beats
        beat = 60 / b
        return _pull(changes, beat * beats)[0] + _pull(starts, beat / 2)[0] - 0.02 * abs(b / bpm - 1) / wide
    best = max((bpm * (1 + wide * n / steps) for n in range(-steps, steps + 1)), key=score)
    beat = 60 / best
    bar = beat * beats
    phase = _pull(changes, bar)[1]
    near = [(t - phase) / bar for t in changes]
    off = sorted(x - round(x) for x in near if abs(x - round(x)) < 0.15)
    if len(off) < 0.6 * len(changes):
        return bpm, first, False
    origin = phase + off[len(off) // 2] * bar
    return best, origin + math.floor((first - origin) / bar + 0.03) * bar, True
