"""A made-up song: made-up words, made-up tune, sounds made with numbers. 90 beats in a minute, G major."""
import json
import wave

import numpy as np

RATE, BEAT = 44100, 60 / 90
LINES = ["Copper kettle singing low", "Snow is on the garden wall", "Carry the lantern home", "Carry it over the hill",
         "Seven sparrows in a row", "Nobody saw them fall"]
VERSE1, CHORUS, VERSE2 = LINES[:2], LINES[2:4], LINES[4:]
LYRICS = "\n".join(["Lantern Hill", "", "[Verse 1]", *VERSE1, "", "[Chorus]", *CHORUS, "", "[Verse 2]", *VERSE2, "", "[Chorus]", *CHORUS, ""])
TUNE = [67, 69, 71, 72, 74, 71, 69, 67]
CHORDS = {"G": (55, 59, 62), "C": (60, 64, 67), "D": (57, 62, 66), "Em": (55, 59, 64)}
PLAYED = ["G", "C", "D", "G", "Em", "C", "D", "G", "G", "C", "D", "G", "Em", "C", "D", "G"]  # one for each bar of 4 beats


def hz(midi):
    return 440 * 2 ** ((midi - 69) / 12)


def tone(midi, seconds, parts=(1, .5, .3, .15), loud=.25):
    t = np.arange(int(seconds * RATE)) / RATE
    x = sum(a * np.sin(2 * np.pi * hz(midi) * (n + 1) * t) for n, a in enumerate(parts))
    ease = np.minimum(1, np.minimum(t / .015, (seconds - t) / .04)).clip(0)
    return loud * x * ease


def write(path, *sides):
    data = np.stack([np.clip(s, -1, 1) for s in sides], 1)
    with wave.open(str(path), "wb") as w:
        w.setparams((len(sides), 2, RATE, 0, "NONE", ""))
        w.writeframes((data * 32000).astype("<i2").tobytes())
    return path


def build(folder, lead=0, early=0):
    """Writes the song, its stems, the lyrics and Lyric Timer's file. Returns (song, stems, lyrics, timed, truth).
    lead: bars played before the singing. early: beats that the singer starts before the bar."""
    length = int(RATE * BEAT * 4 * (lead + len(PLAYED)))
    voice, bass, left, right = (np.zeros(length) for _ in range(4))

    def put(track, at, sound):
        a = int(at * RATE)
        track[a:a + len(sound)] += sound[:max(0, length - a)]
    for bar, name in enumerate(PLAYED[-lead:] * bool(lead) + PLAYED):
        at, notes = bar * 4 * BEAT, CHORDS[name]
        put(bass, at, tone(notes[0] - 12 if notes[0] > 52 else notes[0], 4 * BEAT - .05, (1, .4, .2), .2))
        for n, m in enumerate(notes):
            put(left, at, tone(m, 4 * BEAT - .03, (1, .3, .1), .10 if n % 2 == 0 else .03))
            put(right, at, tone(m, 4 * BEAT - .03, (1, .3, .1), .03 if n % 2 == 0 else .10))
    sheet, rows, said = LYRICS.splitlines(), [], []
    sung = 0
    for n, text in enumerate(sheet):
        row = {"line_index": n, "text": text, "start": None, "end": None, "word_starts": [], "flagged": False, "reasons": []}
        if text in LINES:
            at, starts = ((lead + 2 * sung) * 4 - early) * BEAT, []
            for k, word in enumerate(text.split()):
                start = at + k * BEAT
                put(voice, start, tone(TUNE[(sung + k) % 8], BEAT * .9))
                starts.append(round(start, 3))
                said.append((start, word, TUNE[(sung + k) % 8]))
            row.update(start=starts[0], end=starts[-1] + BEAT, word_starts=starts)
            sung += 1
        rows.append(row)
    stems = folder / "stems"
    stems.mkdir()
    write(stems / "Lantern Hill (Vocals).wav", voice, voice)
    write(stems / "Lantern Hill (Bass).wav", bass, bass)
    write(stems / "Lantern Hill (Keys).wav", left, right)
    song = write(folder / "Lantern Hill.wav", voice + bass + left, voice + bass + right)
    lyrics = folder / "Lantern Hill.txt"
    lyrics.write_text(LYRICS, encoding="utf-8")
    timed = folder / "timed.json"
    timed.write_text(json.dumps({"lines": rows}), encoding="utf-8")
    return song, stems, lyrics, timed, said
