"""Where the beats and the bar lines are, heard in the whole song and followed through it, because people speed up and slow
down. Following the beat was tried out first by the Claude Code PC seat on six real songs (January 1, 2027); a single tempo
taken from the singing found the bars in none of them.

Bars are only given when the song tells them clearly: where the harmony changes, and where the low drum and the bass come in.
Otherwise the answer is None, and no sheet music is made."""
from __future__ import annotations

import os
import subprocess

import numpy as np

RATE, HOP, SIZE = 22050, 220, 1024
FPS = RATE / HOP
LOW, HIGH = 62.0, 126.0  # beats in a minute: a song between 126 and 250 is read at half speed


def hear(path) -> np.ndarray:
    r = subprocess.run([os.environ.get("FFMPEG") or "ffmpeg", "-v", "error", "-nostdin", "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(RATE),
                        "-f", "f32le", "-"], capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return np.frombuffer(r.stdout[:len(r.stdout) // 4 * 4], np.float32)


def _onsets(x):
    """How strongly new sounds begin, 100 times a second: everything, the low drum and bass, and the snare and cymbals."""
    n = (len(x) - SIZE) // HOP
    window, last = np.hanning(SIZE), None
    every, low, high = np.zeros(n), np.zeros(n), np.zeros(n)
    cut = int(160 / RATE * SIZE) + 1
    for a in range(0, n, 4000):
        i = np.arange(a, min(n, a + 4000))
        now = np.log1p(400 * np.abs(np.fft.rfft(x[i[:, None] * HOP + np.arange(SIZE)] * window, axis=1)) / SIZE)
        rise = np.maximum(0, now - np.vstack([now[:1] if last is None else last, now[:-1]]))
        every[i], low[i], high[i], last = rise.sum(1), rise[:, :cut].sum(1), rise[:, int(1800 / RATE * SIZE):].sum(1), now[-1:]
    for v in (every, low, high):
        v -= np.convolve(v, np.ones(100) / 100, "same")
        np.maximum(v, 0, out=v)
        v /= v.std() + 1e-9
    return every, low, high


def _chroma(x):
    """How strong each of the 12 note names is, ten times a second."""
    size, hop = 8192, RATE // 10
    n = (len(x) - size) // hop
    hz = np.fft.rfftfreq(size, 1 / RATE)
    use = (hz > 60) & (hz < 1700)
    name = np.round(12 * np.log2(hz[use] / 440)).astype(int) % 12
    to = np.zeros((use.sum(), 12))
    to[np.arange(len(name)), name] = 1 / np.sqrt(hz[use])
    out = np.zeros((n, 12))
    for a in range(0, n, 500):
        i = np.arange(a, min(n, a + 500))
        out[i] = np.sqrt(np.abs(np.fft.rfft(x[i[:, None] * hop + np.arange(size)] * np.hanning(size), axis=1))[:, use]) @ to
    return out / (np.linalg.norm(out, axis=1, keepdims=True) + 1e-9), (size / 2) / RATE


def follow(every, tempo=None):
    """The time of every beat. tempo: what the person says it is; then only speeds near it are tried."""
    lo, hi = (tempo * .9, tempo * 1.1) if tempo else (LOW, HIGH)
    t = np.arange(len(every)) / FPS
    speeds = np.exp(np.arange(np.log(lo), np.log(hi), .01))
    at = np.arange(0, t[-1], 1.0)
    fits, loud = np.zeros((len(at), len(speeds))), np.zeros(len(at))
    wave = {k: np.exp(2j * np.pi * np.outer(speeds * k / 60, t[:int(14 * FPS) + 2])) for k in (1, 2)}
    for i, a in enumerate(at):
        m = np.flatnonzero((t >= a - 7) & (t < a + 7))
        w = every[m] * np.hanning(len(m))
        fits[i] = sum(f * np.abs(wave[k][:, :len(m)] @ w) for k, f in ((1, 1), (2, .6)))
        loud[i] = w.sum()
    fits /= np.maximum(loud, np.median(loud))[:, None] + 1e-9  # a quiet end or opening has little to say about the speed
    far = np.abs(np.log(speeds)[:, None] - np.log(speeds)[None, :])
    cost = np.where(far < .035, far * 3, .1 + far)  # a slow drift is cheap, a jump is not
    best, back = fits[0].copy(), []
    for row in fits[1:]:
        q = best[None, :] - cost
        b = q.argmax(1)
        back.append(b)
        best = q[np.arange(len(speeds)), b] + row
    k = [int(best.argmax())]
    for b in back[::-1]:
        k.append(int(b[k[-1]]))
    period = np.interp(t, at, 60 / speeds[k[::-1]]) * FPS
    e = np.convolve(every, np.hanning(9), "same")
    e /= e.std() + 1e-9
    total, before = np.zeros(len(e)), np.full(len(e), -1)
    for i in range(len(e)):
        p = period[i]
        a, b = int(i - 1.4 * p), int(i - .7 * p)
        total[i] = e[i]
        if a >= 0:
            j = np.arange(a, b)
            q = total[j] - 400 * np.log((i - j) / p) ** 2
            n = q.argmax()
            total[i] += q[n]
            before[i] = j[n]
    last = int(period[-1])
    i, beats = len(e) - last + int(total[-last:].argmax()), []
    while i >= 0:
        beats.append(i / FPS)
        i = before[i]
    return np.array(beats[::-1])


def _first(beats, x, low, high, changes, count):
    """Which beat of the bar each beat is: (number of the first beat that starts a bar, how clear that is from 0 to 1)."""
    chroma, late = _chroma(x)
    def mean(a, b):
        i = np.arange(max(0, int((a - late) * 10 + 5)), max(0, int((b - late) * 10 + 5)) + 1)
        i = i[i < len(chroma)]
        v = chroma[i].mean(0) if len(i) else np.zeros(12)
        return v / (np.linalg.norm(v) + 1e-9)
    n = len(beats)
    span = np.diff(beats, append=2 * beats[-1] - beats[-2])
    turn = np.array([1 - mean(beats[max(0, i - 2)], beats[i]) @ mean(beats[i], beats[min(n - 1, i + 2)]) for i in range(n)])
    def struck(v):
        return np.array([v[max(0, int((b - .05) * FPS)):int((b + .07) * FPS) + 1].max(initial=0) for b in beats])
    drum, snare = struck(low), struck(high)
    named = np.zeros(n)
    for c in changes:
        i = int(np.searchsorted(beats, c - .3 * span[0]))  # a chord often comes half a beat before its bar
        if i < n:
            named[i] += 1 if abs(beats[i] - c) < .3 * span[i] else .5 if beats[i] - c < .7 * span[i] else 0
    score = sum(w * (v - v.mean()) / (v.std() + 1e-9) for w, v in ((1, turn), (.6, drum), (-.5, snare), (1, named)))
    score = np.clip(score, -3, 4)
    whole = np.array([score[k::count].mean() for k in range(count)])
    top = int(whole.argmax())
    # It has to hold all through the song, not only in one part of it.
    parts = [p for p in np.array_split(np.arange(n), max(3, min(10, n // (6 * count)))) if len(p) >= 2 * count]
    won = [int(np.argmax([score[p[p % count == k]].mean() for k in range(count)])) == top for p in parts]
    others = np.sort(whole)[-2]
    sure = (whole[top] - others) / (score.std() / np.sqrt(n / count) + 1e-9)
    return top, float(np.mean(won)), float(sure)


def bars(path, changes, count=4, tempo=None, bar_one=None):
    """{"beats": times, "first": number of a beat that starts a bar, "tempo": in the middle} or (None, why not).
    bar_one: a time in seconds where the person hears a bar begin. Then nothing has to be guessed."""
    x = hear(path)
    if len(x) < 15 * RATE or np.abs(x).max(initial=0) < 1e-4:
        return None, "the song is too short or too quiet"
    every, low, high = _onsets(x)
    beats = follow(every, tempo)
    if len(beats) < 6 * count:
        return None, "no beat was found"
    if bar_one is not None:
        first = int(np.abs(beats - bar_one).argmin()) % count
    else:
        first, won, sure = _first(beats, x, low, high, changes, count)
        # Chosen on 180 made-up bands: 79 right, 100 left out, 1 wrong.
        if not (won >= .88 and sure >= 2.4 or won >= .75 and sure >= 3.2):
            return None, f"the song does not tell clearly where a bar begins (clear in {won:.0%} of it)"
    return {"beats": beats, "first": first, "tempo": float(60 / np.median(np.diff(beats)))}, ""


def place(grid, t):
    """A time in the song as a number of beats; 0 is the first beat of the first whole bar."""
    beats = grid["beats"]
    n = np.arange(len(beats))
    t = np.asarray(t, float)
    head, tail = beats[1] - beats[0], beats[-1] - beats[-2]
    p = np.interp(t, beats, n)
    p = np.where(t < beats[0], (t - beats[0]) / head, np.where(t > beats[-1], n[-1] + (t - beats[-1]) / tail, p))
    return p - grid["first"]
