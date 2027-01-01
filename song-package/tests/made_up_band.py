"""Made-up bands: drums, bass, strummed chords and a singer, with a tempo that moves. All made with numbers."""
import wave

import numpy as np

R = 22050


def note(midi, seconds, parts=(1, .5, .3, .2), fade=2.5):
    t = np.arange(int(seconds * R)) / R
    hz = 440 * 2 ** ((midi - 69) / 12)
    return sum(a * np.sin(2 * np.pi * hz * (n + 1) * t) for n, a in enumerate(parts)) * np.exp(-t * fade) * np.minimum(1, t / .005)


def play(path, seed, moving=.06, drums=True, half=.2, early=.1, beats=4, seconds=210, odd=0):
    """Writes the song. Returns (the time of every bar line, the time of every chord change, the tempo in the middle).
    moving: how much the tempo drifts. half: how often a chord changes inside a bar. odd: how many bars have one beat too few or too many. early: how often half a beat too soon."""
    r = np.random.default_rng(seed)
    bpm = r.uniform(68, 120)
    bars = int(seconds * bpm / 60 / beats)
    lengths = np.full(bars, beats)
    for m in r.choice(np.arange(bars // 8, bars * 7 // 8), odd, replace=False):
        lengths[m] += r.choice([-1, 1])
    starts = np.concatenate([[0], np.cumsum(lengths)])
    k = np.arange(starts[-1] + 1)
    speed = bpm * (1 + moving * np.sin(r.uniform(0, 6) + k / len(k) * r.uniform(2, 7)) + r.normal(0, .008, len(k)))
    at_beat = r.uniform(.3, 3) + np.concatenate([[0], np.cumsum(60 / speed[:-1])])
    x, one = np.zeros(int((at_beat[-1] + 2) * R)), 60 / bpm
    s = np.arange(3000)
    kick = np.sin(2 * np.pi * (50 * s / R + 8 * (1 - np.exp(-s / 300)) / 6)) * np.exp(-s / 900)

    def put(b, sound, loud, loose=.008):
        i = int(max(0, np.interp(b, k, at_beat) + r.normal(0, loose)) * R)
        x[i:i + len(sound)] += loud * sound[:len(x) - i]
    changes, now, pattern = [], None, r.integers(0, 3)
    for m in range(bars):
        b0, size = starts[m], lengths[m]
        for a, b in ([(0, size)] if r.random() > half else [(0, beats // 2), (beats // 2, size)]):
            root = int(r.choice([0, 5, 7, 9, 2, 4])) if r.random() < .8 or now is None else now
            push = -.5 if r.random() < early else 0
            if root != now:
                changes.append(float(np.interp(b0 + a + push, k, at_beat)))
            now = root
            for q in np.arange(a + push, b, .5):
                if q == a + push or r.random() < .6:
                    for step in (0, 3 if root in (9, 2, 4) else 4, 7):
                        put(b0 + q, note(55 + root + step - (12 if root > 6 else 0), .7 * one), .09)
            for q in range(a, b):
                if q == a or r.random() < .5:
                    put(b0 + q + (push if q == a else 0), note(36 + root, .8 * one, (1, .6, .3), 1.5), .25)
        for q in range(size * drums):
            put(b0 + q, kick, .5) if q % 2 == 0 else put(b0 + q, r.normal(0, 1, 2500) * np.exp(-np.arange(2500) / 500), .18)
            for h in (0, .5):
                put(b0 + q + h, r.normal(0, 1, 700) * np.exp(-np.arange(700) / 120), .05)
        if drums and pattern and r.random() < .6:
            put(b0 + 2.5, kick, .4)
        b = b0 + r.choice([-.5, 0, .5, 1])
        while b < b0 + size - .5:
            long = r.choice([.5, .5, 1, 1.5])
            put(b, note(67 + int(r.choice([0, 2, 4, 5, 7, 9])), long * one * .9, (1, .6, .4, .3), .5), .12, .03)
            b += long
    x += r.normal(0, .002, len(x))
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, R, 0, "NONE", ""))
        w.writeframes((x / np.abs(x).max() / 1.1 * 32000).astype("<i2").tobytes())
    return at_beat[starts], changes, bpm
