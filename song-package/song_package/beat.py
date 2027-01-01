"""Where the beats and the bar lines are, heard in the whole song and followed through it, because people speed up and slow
down. Following the beat was tried out first by the Claude Code PC seat on six real songs (January 1, 2027); a single tempo
taken from the singing found the bars in none of them.

Bars are only given when the song tells them clearly: where the harmony changes, and where the low drum and the bass come in.
Otherwise the answer is None, and no sheet music is made."""
from __future__ import annotations

import os
import subprocess
import wave

import numpy as np

RATE, HOP, SIZE = 22050, 220, 1024
FPS = RATE / HOP
LOW, HIGH = 54.0, 144.0  # beats in a minute; a faster song is read at half speed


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
    fits *= 1 - .3 * np.abs(np.log2(speeds / 92))  # of two speeds that fit, half and double, the more usual one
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


def _first(beats, sound, low, high, changes, count, bar_one=None):
    """(the place of every beat in its bar, in how much of the song that is clear, how sure it is, the unclear stretches)."""
    chroma, late = sound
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
    pos = _through(score, count, {int(np.abs(beats - t).argmin()) for t in np.atleast_1d([] if bar_one is None else bar_one)})
    whole = np.array([score[pos == k].mean() for k in range(count)])
    # It has to hold all through the song, not only in one part of it.
    parts = [p for p in np.array_split(np.arange(n), max(3, min(10, n // (6 * count)))) if len(p) >= 2 * count]
    def lead(p):  # by how much the first beats stand out here, in the measure of sure
        m = [score[p][pos[p] == k].mean() if (pos[p] == k).any() else -9 for k in range(count)]
        return (m[0] - max(m[1:])) / (score.std() / np.sqrt(len(p) / count) + 1e-9)
    leads = [lead(p) for p in parts]
    won = [x > 0 for x in leads]
    weak = [(float(beats[p[0]]), float(beats[p[-1]])) for p, x in zip(parts, leads) if x < .8]
    sure = (whole[0] - np.sort(whole[1:])[-1]) / (score.std() / np.sqrt(n / count) + 1e-9)
    return pos, float(np.mean(won)), float(sure), weak


SLIP = 14.0


def _through(score, count, fixed=()):
    """The place of every beat in its bar (0 is the first), best for the whole song. A bar may have a beat too many or too
    few, because songs have such bars and the beat follower can lose a beat; but it costs as much as several clear bars tell."""
    n = len(score)
    total, back = np.full((n, count), -1e9), np.zeros((n, count), int)
    for i in range(n):
        tell = np.zeros(count)
        tell[0] = score[i]
        if i == 0:
            total[i] = tell
        else:
            last = total[i - 1]
            for k in range(count):
                steps = [(last[(k - 1) % count], (k - 1) % count)]
                if k == 0:  # the bar ends one beat early
                    steps.append((last[count - 2] - SLIP, count - 2))
                if k == count - 1:  # the last beat is counted twice
                    steps.append((last[k] - SLIP, k))
                total[i, k], back[i, k] = max(steps)
                total[i, k] += tell[k]
        if i in fixed:
            total[i, 1:] = -1e9
    pos = np.zeros(n, int)
    pos[-1] = total[-1].argmax()
    for i in range(n - 1, 0, -1):
        pos[i - 1] = back[i, pos[i]]
    return pos


def _page(pos, count):
    """Where each beat stands on the page, counted in beats, when every bar has room for count beats: a short bar gets a
    rest at its end, and a beat too many gets a bar of its own."""
    at, bar = np.zeros(len(pos)), 0
    for i in range(len(pos)):
        if i and (pos[i] == 0 or pos[i] == pos[i - 1]):
            bar += 1
        at[i] = bar * count + (0 if i and pos[i] == pos[i - 1] else pos[i])
    return at


def bars(path, changes, count=4, tempo=None, bar_one=None):
    """Like find, but None unless the song tells clearly where a bar begins."""
    grid, why = find(path, changes, count, tempo, bar_one)
    return (None if why else grid), why


def find(path, changes, count=4, tempo=None, bar_one=None):
    """{"beats": times, "at": their places on the page, "odd" and "weak": where to look, "agree": how many bar
    lines stay when the named chords are left out, "opens_on": the beat of the first sound, "tempo": in the middle} and "". When it is not clear where a bar
    begins, the best guess and why it is not clear; None when there is no beat at all.
    bar_one: a time in seconds, or several, where the person hears a bar begin. Then nothing has to be guessed."""
    x = hear(path)
    if len(x) < 15 * RATE or np.abs(x).max(initial=0) < 1e-4:
        return None, "the song is too short or too quiet"
    every, low, high = _onsets(x)
    beats = follow(every, tempo)
    if len(beats) < 6 * count:
        return None, "no beat was found"
    sound = _chroma(x)
    pos, won, sure, weak = _first(beats, sound, low, high, changes, count, bar_one)
    # Chosen on made-up songs of three and a half minutes, see the tests.
    why = f"the song does not tell clearly where a bar begins (clear in {won:.0%} of it)" if bar_one is None and (won < .8 or sure < 4) else ""
    # The same again without the named chords. Less than .7 is a warning. More is no proof: in one real song with known bars
    # the drums and the bass alone pointed to beat 3 (Claude Code PC seat, 2027-01-01).
    alone = pos if bar_one is not None else _first(beats, sound, low, high, [], count)[0]
    agree = float((alone[pos == 0] == 0).mean())
    odd = [float(beats[i]) for i in range(1, len(pos)) if pos[i] != (pos[i - 1] + 1) % count]
    heard = np.array([every[max(0, int((b - .05) * FPS)):int((b + .07) * FPS) + 1].max(initial=0) for b in beats])
    opens = int(pos[np.argmax(heard > .25 * np.median(heard[heard > 0]))]) + 1 if (heard > 0).any() else 1
    return {"beats": beats, "pos": pos, "opens_on": opens, "at": _page(pos, count), "odd": odd, "weak": [] if bar_one is not None else weak, "agree": agree, "tempo": float(60 / np.median(np.diff(beats)))}, why


def place(grid, t):
    """A time in the song as a number of beats on the page; whole bars start at 0, 4, 8 and so on (in four-beat bars)."""
    beats, at = grid["beats"], grid["at"]
    t = np.asarray(t, float)
    i = np.clip(np.searchsorted(beats, t, "right") - 1, 0, len(beats) - 2)
    part = (t - beats[i]) / (beats[i + 1] - beats[i])
    last = t >= beats[-1]
    part = np.where(last, (t - beats[-1]) / (beats[-1] - beats[-2]), part)
    return np.where(last, at[-1], at[i]) + part


def count_aloud(path, grid, out):
    """The song with a click on every beat, a high one where a bar begins, so that an ear can judge the bar lines."""
    x = hear(path)
    x = x * (.6 / max(.05, float(np.abs(x).max())))
    t = np.arange(int(.05 * RATE)) / RATE
    for b, k in zip(grid["beats"], grid["pos"]):
        a = int(b * RATE)
        click = (.38 if k == 0 else .2) * np.sin(2 * np.pi * (1760 if k == 0 else 880) * t) * np.exp(-t / .012)
        x[a:a + len(t)] += click[:max(0, len(x) - a)]
    with wave.open(str(out), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes((x * 32000).astype("<i2").tobytes())


def other_ones(grid, count=4):
    """[(1, seconds), (2, seconds), ...]: what to give as --bar-one when the high click falls where a person counts 1, 2, ..."""
    beats, pos = grid["beats"], grid["pos"]
    even = [i for i in range(count, len(pos)) if pos[i] == 0 and (pos[i - count:i] == np.arange(count)).all()
            and not any(a <= beats[i] <= b for a, b in grid["weak"])]
    i = even[len(even) // 4] if even else next((i for i in range(count, len(pos)) if pos[i] == 0), None)
    return [] if i is None else [(k + 1, float(beats[i - k])) for k in range(count)]
