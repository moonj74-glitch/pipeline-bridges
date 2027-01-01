import random

import pytest

from song_package.beat import fit


def song(r, change=.75, half=.15):
    """A steady made-up song: (tempo, beats in a bar, start of bar 1, number of bars, notes, chord changes)."""
    bpm, beats, start, bars, notes, changes = r.uniform(70, 150), r.choice([4, 4, 3]), r.uniform(2, 12), r.randint(24, 90), [], []
    b, t = 60 / bpm, -r.choice([0, 1, 2, .5, 1.5])
    while t < bars * beats:
        if r.random() < .85:
            notes.append({"start": start + t * b + r.gauss(0, .035)})
        t += r.choice([.5, .5, 1, 1, 1.5, 2])
    for m in range(bars):
        changes += [start + m * beats * b + r.gauss(0, .06)] * (r.random() < change) + [start + (m * beats + 2) * b] * (r.random() < half)
    return bpm, beats, start, bars, notes, changes


def wrong(found, bar1, bpm, beats, start, bars):
    """How many beats the bar lines are off, at the beginning and at the end."""
    return max(abs(x - round(x)) * beats for x in ((start + n * beats * 60 / bpm - bar1) / (beats * 60 / found) for n in (0, bars - 1)))


def test_the_bars_are_found_although_the_singer_starts_early_and_the_tempo_is_a_guess():
    r = random.Random(1)
    for _ in range(40):
        bpm, beats, start, bars, notes, changes = song(r)
        found, bar1, sure = fit(bpm * r.uniform(.93, 1.07), notes, changes, beats)
        assert sure and wrong(found, bar1, bpm, beats, start, bars) < .35


def test_chords_that_change_anywhere_are_not_taken_for_bars():
    r, sure, off = random.Random(2), 0, 0
    for _ in range(40):
        bpm, beats, start, bars, notes, changes = song(r)
        changes = [r.uniform(start, start + 60) for _ in changes]
        sure += fit(bpm, notes, changes, beats)[2]
    assert sure == 0


@pytest.mark.parametrize("notes, changes", [([], []), ([{"start": 3.0}], [3.0]), ([{"start": n} for n in range(20)], [1.0, 1.0])])
def test_too_little_to_go_by(notes, changes):
    assert fit(100, notes, changes) == (100, notes[0]["start"] if notes else 0.0, False)
