"""py -m song_package make --song ... --lyrics ... --title ... --by ... --year ... --out NEW_FOLDER

One finished AI-written song in, every file that belongs with it out: the song, its stems, the lyric sheet, the chord sheet,
MIDI, sheet music and the lead chart. Free, on this computer only. Nothing is written over. What could not be made is named."""
from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from xml.sax.saxutils import escape

from . import VERSION, beat, words

NEEDS = {"numpy": "numpy", "reportlab": "reportlab", "docx": "python-docx", "verovio": "verovio"}  # what Python calls it: what it is called to get it

SOUNDS = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".aif", ".aiff"}
NOTICE = "Made with the help of AI."
# What is in a stem, by its file name. Only a part that plays one note at a time can be written down note for note.
PARTS = [("instrumental", r"instrumental|karaoke|no[ _-]*voca|without[ _-]*(the[ _-]*)?(voca|voice)|minus[ _-]*one|(voca\w*|voice)[ _-]*(removed|off|out|muted)"), ("backing vocals", r"back(ing|up)?[ _-]*(vocal|vox)|choir|^(?!.*(guitar|fiddle|violin|cello|strings|horn|brass|sax|flute|synth|keys|piano|organ|banjo|mandolin)).*harmon(y|ies)"), ("vocals", r"vocal|vox|voice|sing"),
         ("bass", r"^(?!.*(drum|percussion|kick|snare)).*bass(?!oon)"), ("drums", r"drum|percussion|kick|snare"), ("lead guitar", r"lead[ _-]*guitar|guitar[ _-]*lead|guitar[ _-]*solo|solo[ _-]*((acoustic|electric)[ _-]*)?guitar|^\W*(lead[ _-]*)?solo\W*$")]
SINGLE = ("vocals", "bass", "lead guitar")
AND = re.compile(r"\s*(?:[&+,/]|(?<![a-z])(?:and|plus|with|n)(?![a-z]))\s*", re.I)
OTHERS = re.compile(r"guitar|lead|rhythm|keys|keyboard|piano|organ|synth|strings|horn|brass|sax|flute|fiddle|violin|cello|banjo|mandolin|harmonica|ukulele|pad|bells", re.I)
WHOLE = re.compile(r"master|mixdown|(full|whole|complete|final|stereo|original|main)[ _-]*(mix|song|track|version)|^\W*mix\W*$", re.I)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Problem(Exception):
    """Something the person can put right. Told in one sentence."""


def _home() -> Path:
    return Path(os.environ.get("USERPROFILE") or Path.home())


def _run(command, **more):
    try:
        return subprocess.run([str(c) for c in command], capture_output=True, text=True, encoding="utf-8", errors="replace",
                              creationflags=NO_WINDOW, **more)
    except FileNotFoundError:
        raise Problem(f"{command[0]} was not found on this computer.") from None


def _hash(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _copy(source: Path, folder: Path) -> Path:
    folder.mkdir(exist_ok=True)
    target = folder / source.name
    shutil.copy2(source, target)
    if _hash(source) != _hash(target):
        raise Problem(f"The copy of {source.name} is not the same as the original. Nothing was finished.")
    return target


def part_of(name: str, title: str = "") -> str:
    """The title is left out first: "The Singer (Bass)" is a bass, and the words in brackets count before the others."""
    name = re.sub(rf"(?<![^\W_]){re.escape(title)}(?![^\W_])", " ", Path(name).stem, flags=re.I) if title else Path(name).stem
    for said in [*re.findall(r"[(\[]([^)\]]*)[)\]]", name)[::-1], name]:
        part = _one_part(said)
        if part == "instrumental":  # unless it says, next to "no vocals" and the like, that there is a voice as well
            rest = re.sub(PARTS[0][1], " ", said, flags=re.I)
            return "several with voice" if _one_part(rest) in ("vocals", "backing vocals") else part
        # "Vocals and Bass" is two parts in one file: a copy of it goes along, but nobody can write it down note for note.
        named = [_one_part(piece) or ("other" if OTHERS.search(piece) else "") for piece in AND.split(said)]
        named = {name for name in named if name}
        if len(named) > 1:
            return "several with voice" if named & {"vocals", "backing vocals"} else "drums and bass" if named == {"drums", "bass"} else "several"
        if part:
            return part
    return ""


def is_whole(name: str, title: str) -> bool:
    """The finished song lying among its stems, by its name: nothing but the title and a number, or "Full Mix"."""
    rest = re.sub(rf"(?<![^\W_]){re.escape(title)}(?![^\W_])", " ", Path(name).stem, flags=re.I)
    return not re.search(r"[^\W\d_]", rest) or bool(WHOLE.search(rest)) and not OTHERS.search(rest)


def _one_part(said: str) -> str:
    return next((part for part, pattern in PARTS if re.search(pattern, said, re.I)), "")


def read_text(path: Path) -> list[str]:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16").splitlines()
    if b"\0" in raw:
        raise Problem(f"The letters in {path.name} cannot be read. Save it as UTF-8 and run this again.")
    try:
        return raw.decode("utf-8-sig").splitlines()
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace").splitlines()


def listen(catcher: Path, sound: Path, folder: Path, band: bool, tempo, key) -> dict:
    """What Song Catcher hears: its own folder, kept with the package, and its notes as data."""
    more = (["--band"] if band else []) + (["--tempo", tempo] if tempo else []) + (["--key", key] if key else [])
    r = _run(["node", catcher / "tools" / "listen.js", sound, folder, *more])
    if r.returncode:
        raise Problem(f"Song Catcher could not hear {sound.name}: {(r.stderr or r.stdout).strip()[-300:]}")
    return json.loads((folder / "notes.json").read_text(encoding="utf-8"))


def mixed(sounds: list, out: Path) -> Path:
    """Several stems as one sound, only to listen to."""
    r = _run([os.environ.get("FFMPEG") or "ffmpeg", "-v", "error", "-nostdin", *(x for s in sounds for x in ("-i", s)), "-filter_complex",
              "".join(f"[{n}:a:0]" for n in range(len(sounds))) + f"amix=inputs={len(sounds)}:duration=longest[out]", "-map", "[out]", "-ar", "44100", "-ac", "2", out])
    if r.returncode:
        raise Problem(f"The stems could not be put together: {r.stderr.strip()[-300:]}")
    return out


def time_words(sound: Path, lyrics: Path, folder: Path) -> dict:
    out = folder / "Timed lyrics.lrc"
    # Lyric Timer may live with the speech program and its own Python; the launcher says where.
    env = dict(os.environ)
    if env.get("LYRIC_TIMER_PATH"):
        env["PYTHONPATH"] = env["LYRIC_TIMER_PATH"]
    r = _run([env.get("LYRIC_TIMER_PYTHON") or sys.executable, "-m", "lyric_timer", "--audio", sound, "--lyrics", lyrics,
              "--output", out, "--run", "--json"], env=env)
    told = Path(f"{out}.confidence.json")
    if r.returncode or not told.exists():
        raise Problem(f"Lyric Timer could not time the words: {(r.stderr or r.stdout).strip()[-300:]}")
    return json.loads(told.read_text(encoding="utf-8"))


def engrave(catcher: Path, asks: list) -> list:
    r = _run(["node", Path(__file__).with_name("score.js"), catcher], input=json.dumps(asks))
    if r.returncode:
        raise Problem(f"The sheet music could not be made: {r.stderr.strip()[-300:]}")
    return json.loads(r.stdout)


def with_chords(parts: list, rows: list, chords: list) -> tuple[list, int]:
    """Each printed line with its chords. A line that is sung several times takes them from the singing heard best."""
    timed = sorted(r["start"] for r in rows if r.get("start") is not None)
    out, bare = [], 0

    def one(places, text):
        """(the chords over this line, the singing they were taken from)"""
        sung = [rows[n] for n in places if n < len(rows) and rows[n].get("start") is not None]
        if not chords or not sung:
            return None, {}
        row = max(sung, key=lambda r: (not r.get("flagged"), sum(t is not None for t in r.get("word_starts") or [])))
        after = next((t for t in timed if t > row["start"]), None)
        until = (row.get("end") or row["start"]) + 2
        if after is not None:  # from here on it belongs to the next line, which may follow at once
            last = max((t for t in row.get("word_starts") or [] if t is not None and t < after), default=row["start"])
            until = min(until, max(after - 0.5, (last + after) / 2))
        return words.chords_over(text, row, chords, until), row

    higher = [(singing, lines) for part in parts for singing in part.get("again", []) if (lines := _raised(singing, one))]
    for part in parts:
        lines, unsure = [], []
        keys = any(singing["first"] is part for singing, _ in higher)
        for places, text in part["lines"]:
            over, row = one(places[:1] if keys else places, text)
            bare += not over
            if over and row.get("flagged"):
                unsure.append(text)
            lines.append([places, text, over])
        new = {**part, "lines": lines, "unsure": unsure}
        out += _apart(new, higher) if part.get("again") else [new]
    return out, bare


NOTES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _raised(singing: dict, one) -> list:
    """The lines of this singing with their own chords, when every chord lies the same number of half steps above the first
    time. Anything less regular is a computer that heard two choruses differently, and the first one is printed."""
    def read(lines):
        found = [re.fullmatch(r"([A-G])([#b♯♭]?)(.*)", name) for *_, over in lines for _, name in over or []]
        return [((NOTES[m[1]] + {"#": 1, "♯": 1, "b": -1, "♭": -1}.get(m[2], 0)) % 12, m[3]) for m in found] if all(found) else []
    if not singing["first"]:
        return []
    then = [[places, text, one(places[:1], text)[0]] for places, text in singing["first"]["lines"]]
    now = [[[n], text, one([n], text)[0]] for n, (_, text) in zip(singing["places"], singing["first"]["lines"])]
    a, b = read(then), read(now)
    steps = {(y[0] - x[0]) % 12 for x, y in zip(a, b)}
    sure = a and len(a) == len(b) and [x[1] for x in a] == [y[1] for y in b] and all(over for *_, over in then + now)
    return now if sure and len(steps) == 1 and steps != {0} else []


def _apart(part: dict, higher: list) -> list:
    """A chorus is printed once. Sung again in another key it is printed again on the chord sheet, with the new chords."""
    out = []
    for singing in part["again"]:
        lines = next((found for one, found in higher if one is singing), [])
        if lines or not out or out[-1]["lines"]:
            out.append({**part, "times": 0, "lines": lines, "lifted": bool(lines)})
        out[-1]["times"] += singing["times"]
    for p in out:
        p["mark"] = f"({p['kind']})" + (f" x{p['times']}" if p["times"] > 1 else "")
    return out


def ready():
    """Everything the program needs, looked for before the work starts: listening to a song takes minutes."""
    lack = [name for module, name in NEEDS.items() if importlib.util.find_spec(module) is None]
    if lack:
        raise Problem(f"Not on this computer yet: {', '.join(lack)}. Free. Nothing was started. To get {'it' if len(lack) == 1 else 'them'}: py -m pip install {' '.join(lack)}")
    lack = [name for name in ("node", os.environ.get("FFMPEG") or "ffmpeg") if not shutil.which(name)]
    if lack:
        raise Problem(f"Not found on this computer: {', '.join(lack)}. Nothing was started.")


def make(a) -> dict:
    """Builds in a folder called "(unfinished)". If it stops halfway, that folder goes away, so the next try can start."""
    ready()
    making = Path(a.out).with_name(Path(a.out).name + " (unfinished)")
    a.started = False
    try:
        return build(a, making)
    except BaseException:
        if a.started:  # only what this try made itself: copies and drafts. Another try may be using the same name
            shutil.rmtree(making, ignore_errors=True)
        raise


def build(a, making: Path) -> dict:
    from . import sheets
    song, lyrics, out = Path(a.song), Path(a.lyrics), Path(a.out)
    for path in (song, lyrics, *([Path(a.timed)] if a.timed else [])):
        if not path.is_file():
            raise Problem(f"No file here: {path}")
    if "onedrive" in str(out.resolve()).lower():
        raise Problem("The package never goes into OneDrive. Choose another folder.")
    if out.exists():
        raise Problem(f"This folder is already there, and nothing is written over: {out}")
    if making.exists():
        raise Problem(f"Left from a try that stopped. Move it away first: {making}")
    catcher = Path(a.song_catcher or os.environ.get("SONG_CATCHER") or _home() / "CodeTests" / "song-catcher-private")
    if not (catcher / "tools" / "listen.js").is_file():
        raise Problem(f"Song Catcher was not found in {catcher}. Name its folder with --song-catcher.")
    stems = []
    if a.stems:
        if not Path(a.stems).is_dir():
            raise Problem(f"No folder here: {a.stems}")
        stems = sorted(p for p in Path(a.stems).iterdir() if p.suffix.lower() in SOUNDS and p.resolve() != song.resolve())
    lines = read_text(lyrics)
    parts, heading = words.sheet(lines), None
    if parts and not parts[0]["mark"] and not parts[0].get("named") and [words.plain(t) for _, t in parts[0]["lines"]] == [words.plain(a.title)]:
        heading, parts = parts[0], parts[1:]  # the title at the top of the lyrics is printed once
    if not any(p["lines"] for p in parts):
        raise Problem(f"No lyrics were found in {lyrics.name}.")
    info = {"title": a.title, "by": a.by, "date": a.date or str(a.year), "foot": f"\u00a9 {a.owner} {a.year}", "notice": a.ai_notice}

    made, missing, check = [], [], []
    making.mkdir(parents=True)
    a.started = True
    _copy(song, making / "1 Song")
    made.append("The song, an exact copy")
    if stems:
        for s in stems:
            _copy(s, making / "2 Stems")
        made.append(f"Stems: {len(stems)}, exact copies")
    else:
        missing.append("STEMS. This program cannot split a song. Download them from the service that made the song, and run it again with --stems.")
    same = _hash(song)
    kinds = {s: part_of(s.name, a.title) for s in stems}
    kinds = {s: "whole song" if not k and (_hash(s) == same or is_whole(s.name, a.title)) else k for s, k in kinds.items()}
    kind = kinds.get
    by_part = {kind(s): s for s in reversed(stems)}
    voice = by_part.get("vocals")

    work = making / "8 Heard by the computer"
    work.mkdir()
    # A loud voice is easily taken for a part of the chord. So the chords are heard in the band alone, when there is such a sound.
    band = [s for s in stems if kind(s) not in ("instrumental", "vocals", "backing vocals", "drums", "several with voice", "whole song")]
    if not any(kind(s) not in ("bass", "drums and bass") for s in band):
        band = [by_part["instrumental"]] if "instrumental" in by_part else []
    size = len(beat.hear(song))
    uneven = [s.name for s in band if abs(len(beat.hear(s)) - size) > 2 * beat.RATE]
    alone = bool(band) and not uneven
    heard = None if voice and alone else listen(catcher, song, work / "Whole song", True, a.tempo, a.key)
    if alone:
        together = mixed(band, work / "band.wav")
        whole = listen(catcher, together, work / "Band without the voice", True, a.tempo, a.key)
        together.unlink()
        check.append("The chords were heard in the band without the voice: " + ", ".join(s.name for s in band) + ". If a part of the band is not in these files, its chords are missing.")
    else:
        whole = heard
        check.append("The chords were heard with the voice in the sound, so some of them may be notes of the tune."
                     + (f" The stems were not used for that, because they are not as long as the song: {', '.join(uneven)}." if uneven else " With all stems, or an instrumental version, they are heard better."))
    sung = listen(catcher, voice, work / "Vocals", False, a.tempo, a.key) if voice else heard
    key = a.key or sung["key"]["name"] or whole["key"]["name"]
    chords = whole["chords"] or []
    grid, why = beat.find(song, [c["start"] for c in chords if c["chord"] != "N"], a.beats, a.tempo, a.bar_one)
    guess, grid = grid, None if why else grid
    tempo = a.tempo or (grid["tempo"] if grid else None)
    if guess:
        beat.count_aloud(song, guess, work / COUNTED)
        made.append("The song with every beat counted, to hear whether the bar lines are right")
    else:
        missing.append(f"THE SONG WITH THE BEAT COUNTED. No beat was found: {why}.")
    if grid and not a.tempo:
        check.append(f"The tempo, about {round(tempo)}, was measured from the sound. It may be half or double.")
    if grid and a.bar_one is None:
        check.append("The bar lines were found by the computer. " + by_ear(guess, a.beats))
    if grid and grid["agree"] < .7:
        check.append("Only the chord changes say where a bar begins here. The drums and the bass alone point to another beat, so listen to the first bars before you trust the bar lines.")
    if grid and a.bar_one is None and grid["opens_on"] != 1:
        check.append(f"By this count the first sound of the song falls on beat {grid['opens_on']}, not on 1. That is right for a song with a pickup. If the song begins with a full bar or a count-in, the bar lines are wrong: listen first.")
    def clock(t):
        return f"{int(t // 60)}:{int(t % 60):02d}"
    if grid and a.bar_one is not None:
        check.append(f'The bar lines start from the seconds you gave. Play "{COUNTED}" in folder 8 to hear whether they hold to the end.')
    if grid and grid["weak"]:
        check.append("The bar lines are least certain from " + ", ".join(f"{clock(x)} to {clock(y)}" for x, y in grid["weak"]) + ".")
    if grid and grid["odd"]:
        told = ", ".join(map(clock, grid["odd"]))
        check.append(f"Look at {told}. A bar there came out one beat longer or shorter. The computer may have lost a beat, or the song really does that.")
    moves = (whole.get("key") or {}).get("half_steps_by_quarter")
    if moves:
        check.append("The song seems to change key. Half steps away from the start, quarter by quarter: " + ", ".join(map(str, moves)) + ". The sheet music keeps the first key all the way through.")
    if not a.key:
        check.append(f"The key {key or 'was not found'} is a guess. Give it with --key.")
    both = [s.name for s in stems if kind(s).startswith("several") or kind(s) == "drums and bass"]
    if both:
        check.append("More than one part is in the same file, so it was not written down note for note: " + ", ".join(both) + ".")
    if not voice:
        check.append("There is no vocal stem, so the melody was picked out of the whole song. Expect more wrong notes.")

    rows = []
    try:
        rows = (json.loads(Path(a.timed).read_text(encoding="utf-8")) if a.timed else time_words(voice or song, lyrics, work))["lines"]
        if [(r.get("text") or "").strip() for r in rows] != [x.strip() for x in lines]:
            rows = []
            raise Problem("The timed lyrics belong to another lyric file.")
    except Problem as problem:
        check.append(f"The words have no times, so no chord could be placed. {problem}")
    if heading:
        sung_first = rows[heading["lines"][0][0][0]] if rows else {}
        if sung_first.get("start") is not None and not sung_first.get("flagged"):
            parts = [heading, *parts]  # it was heard, so it is not only the title
        else:
            check.append(f'The first line of the lyrics, "{heading["lines"][0][1]}", was taken for the title and is not printed as a lyric. If it is sung, write [Verse 1] above it and run this again.')
    parts, bare = with_chords(parts, rows, chords)
    if any(p.get("lifted") for p in parts):
        check.append("A part is sung again in another key. The chord sheet prints it again with the new chords.")

    def sheet_pair(number, name, tag, chorded):
        folder = making / f"{number} {name}"
        folder.mkdir()
        sheets.write_pdf(folder / f"{a.file_title} ({tag}).pdf", info, parts, chorded)
        sheets.write_docx(folder / f"{a.file_title} ({tag}).docx", info, parts, chorded)
    sheet_pair(3, "Lyric sheet", "LYR", False)
    made.append("Lyric sheet, PDF and Word")
    total = sum(len(p["lines"]) for p in parts)
    if bare == total:
        missing.append("CHORD SHEET. No chord could be placed over a word.")
    else:
        sheet_pair(4, "Chord sheet", "CRD", True)
        made.append("Chord sheet, PDF and Word (DRAFT)")
        check.append("The chords were heard by the computer. Sevenths and slash chords read as plain chords.")
        if bare:
            check.append(f"{bare} of {total} lines on the chord sheet have no chords: it was not certain when they are sung, or no chord was heard there.")
        unsure = [text for part in parts for text in part["unsure"]]
        if unsure:
            check.append(f"Look at the chords over these {len(unsure)} lines first, because it is not quite certain when they are sung: " + "; ".join(unsure) + ".")
    if not all(sheets.readable(x[1]) for p in parts for x in p["lines"]) or not sheets.readable(a.title):
        check.append("Some letters in the lyrics cannot be shown in the PDFs. The Word files are right.")

    asks, names = [], []
    playing = [("Vocal melody", sung, True)]
    for part in ("bass", "lead guitar"):
        if part in by_part:
            playing.append((part.capitalize(), listen(catcher, by_part[part], work / part.capitalize(), False, tempo, key), False))
    for name, heard, main in playing:
        if heard["notes"]:
            names.append((name, main))
            even = on_beats(grid, heard["notes"], chords)
            asks.append({"notes": even[0], "chords": even[1], "title": a.title, "bpm": EVEN, "origin": 0 if grid else None, "key": key,
                         "beats": a.beats, "heard": heard["notes"], "tempo": tempo or 120})
        else:
            missing.append(f"{name.upper()}{' AND LEAD CHART' if main else ''}. No notes were found.")
    if asks:
        midi = making / "5 MIDI and guitar tab"
        midi.mkdir()
        tab = (work / ("Vocals" if voice else "Whole song") / "tab.txt").read_text(encoding="utf-8")
        (midi / f"{a.file_title} - Guitar tab of the melody.txt").write_text(f"{tab.rstrip()}\n\n{info['foot']}\n{info['notice']}\n", encoding="utf-8")
        drawn = engrave(catcher, asks)
        for (name, _), got in zip(names, drawn):
            (midi / f"{a.file_title} - {name}.mid").write_bytes(signed_midi(base64.b64decode(got["midi"]), f"{info['foot']}. {info['notice']}"))
        parts_heard = ", ".join(n.lower() for n, _ in names)
        made.append(f"MIDI, at the times of the recording: {parts_heard}; guitar tab of the melody (DRAFT)")
        check.append("Notes were heard by the computer. Listen and correct before anyone plays from them.")
        if grid:
            draw(a, making, info, names, drawn, rows, grid, f"Tempo {round(tempo)}" + (f", key of {key}" if key else ""), made, check)
        else:
            missing.append(f"SHEET MUSIC AND LEAD CHART. They need bar lines, and {why}. Wrong bar lines are worse than none. "
                           + (by_ear(guess, a.beats, True) if guess else "Listen for the second where a bar begins and run it again with --bar-one."))
    else:
        missing.append("MIDI AND GUITAR TAB. There are no notes to make them from.")
    skipped = [s.name for s in stems if kind(s) not in ("instrumental", "whole song") and kind(s) not in SINGLE or s != by_part[kind(s)]]
    skipped = [name for name in skipped if name not in both]
    if skipped:
        check.append("Not written down note for note, because a part with several notes at once cannot be heard reliably: " + ", ".join(skipped) + ".")
    if "lead guitar" not in by_part:
        there = [name for name, folder in (("the chord sheet", "4 Chord sheet"), ("the tab of the melody", "5 MIDI and guitar tab")) if (making / folder).exists()]
        missing.append("GUITAR PART, NOTE FOR NOTE. It needs a stem with the lead guitar alone." + (f" There is {' and '.join(there)}." if there else ""))

    done = not missing
    page = [f"{a.title}", f"Written By {a.by}", "", "WHAT IS HERE", *(f"- {m}" for m in made), "",
            "MISSING" if missing else "NOTHING IS MISSING", *(f"- {m}" for m in missing), "",
            "CHECK BEFORE ANYONE USES IT", *(f"- {c}" for c in check), "",
            f"Everything marked DRAFT was made by a computer. A person has to listen to it. Made by Song Package Maker {VERSION}.",
            info["foot"], info["notice"], ""]
    (making / "READ ME FIRST.txt").write_text("\n".join(page), encoding="utf-8-sig")
    files = {p.relative_to(making).as_posix(): _hash(p) for p in sorted(making.rglob("*")) if p.is_file()}
    result = {"made_with": f"Song Package Maker {VERSION}", "title": a.title, "by": a.by, "year": a.year, "complete": done,
              "made": made, "missing": missing, "check": check, "tempo": tempo, "key": key, "files": files}
    (work / "package.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    making.rename(out)
    return {**{k: v for k, v in result.items() if k != "files"}, "folder": str(out.resolve()), "files": len(files) + 1}


COUNTED = "Song with the beat counted.wav"


def by_ear(grid, count, unsure=False):
    """What to do after listening to the counted song. Nobody has to look for a second in the song."""
    ones = beat.other_ones(grid, count)
    return f'Play "{COUNTED}" in folder 8. The high click should fall on 1.' + "".join(
        f" If it falls on {k}, run it again with --bar-one {t:.2f}." for k, t in ones[0 if unsure else 1:]) + " If it moves to another beat later in the song, add a second from there where a bar begins."


EVEN = 120  # on the page every beat is equally long, whatever the band did; this is only the number used to count them


def signed_midi(raw: bytes, text: str) -> bytes:
    """The same MIDI file with the owner and the AI notice at the start of its first track, where programs show them."""
    said = text.encode("utf-8")
    size, count = b"", len(said)
    while True:  # MIDI writes a length seven bits at a time
        size, count = bytes([count & 127 | (128 if size else 0)]) + size, count >> 7
        if not count:
            break
    event = b"\x00\xff\x02" + size + said
    at = raw.index(b"MTrk")
    return raw[:at + 4] + (int.from_bytes(raw[at + 4:at + 8], "big") + len(event)).to_bytes(4, "big") + event + raw[at + 8:]


def on_beats(grid, notes, chords):
    """The notes and chords with their places counted in beats, for the page. Without a beat they stay as they are."""
    if not grid:
        return notes, []
    def at(t):
        return float(beat.place(grid, t)) * 60 / EVEN
    return [{**n, "start": at(n["start"]), "end": at(n["end"])} for n in notes], [{"chord": c["chord"], "start": at(c["start"])} for c in chords if c["chord"] != "N"]


def draw(a, making, info, names, drawn, rows, grid, label, made, check):
    """The pages with bar lines: sheet music for each part, and the lead chart."""
    from . import score
    rights = "".join(f"<rights>{escape(x)}</rights>" for x in (info.get("foot"), info.get("notice")) if x)
    def signed(xml):  # the owner and the AI notice go along when the file is opened in a notation program
        return xml.replace("<identification>", "<identification>" + rights, 1)
    paper, chart = making / "6 Sheet music", making / "7 Lead chart"
    paper.mkdir()
    said = [(float(beat.place(grid, t)) * 60 / EVEN, w) for r in rows if r.get("start") is not None and r.get("word_starts")
            for t, w in zip(_word_times(r), re.findall(r"\S+", r["text"])) if t is not None]
    sung = sum(len([w for w in r["text"].split() if words.plain(w)]) for r in rows if r.get("start") is not None and r.get("word_starts"))
    late = [r["text"] for r in rows if words.plain(r.get("text") or "") and not words._heading(r["text"]) and not (r.get("start") is not None and r.get("word_starts"))]
    for (name, main), got in zip(names, drawn):
        if not main and name != "Bass":
            got = {**got, "xml": got["xml"].replace("<part-name>Melody</part-name>", f"<part-name>{name}</part-name>")}
        plain_page = score.add_beams(got["xml"].replace(f"at {EVEN} BPM", f"at about {round(grid['tempo'])} BPM"))
        xml = plain_page if name != "Bass" else score.bass_clef(plain_page, name)
        (paper / f"{a.file_title} - {name}.musicxml").write_text(signed(score.tempo_mark(xml, grid["tempo"])), encoding="utf-8")
        score.write_pdf(paper / f"{a.file_title} - {name}.pdf", xml, info, name, label)
        if main:
            chart.mkdir()
            xml, under = score.add_words(plain_page, got["origin"], EVEN, said)
            (chart / f"{a.file_title} - Lead chart.musicxml").write_text(signed(score.tempo_mark(xml, grid["tempo"])), encoding="utf-8")
            score.write_pdf(chart / f"{a.file_title} - Lead chart.pdf", xml, info, "Lead chart", label)
            there = ["melody", *(["chords"] if "<harmony" in xml else []), *(["words"] if under else [])]
            made.append(f"Lead chart with {' and '.join([', '.join(there[:-1]), there[-1]] if there[1:] else there)}, PDF and MusicXML (DRAFT)")
            if said and under < sung:
                check.append(f"{sung - under} of {sung} sung words have no note above them in the lead chart.")
            if said and late:
                check.append(f"{len(late)} lines of the lyrics have no time for their words, so they are not in the lead chart.")
            if not said:
                check.append("The lead chart has no words under the notes.")
    made.append("Note-for-note sheet music: " + ", ".join(n.lower() for n, _ in names) + ", PDF and MusicXML (DRAFT)")
    check.append("The rhythm on the pages is rounded to sixteenth notes.")


def _word_times(row):
    times, n, out = row["word_starts"], 0, []
    for w in re.findall(r"\S+", row["text"]):
        size = len(words.plain(w))
        out.append(next((t for t in times[n:n + size] if t is not None), None))
        n += size
    return out


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="song_package", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    m = p.add_subparsers(dest="do", required=True).add_parser("make", help="make the package of one finished song")
    m.add_argument("--song", required=True, help="the finished song (WAV is best)")
    m.add_argument("--lyrics", required=True, help="a text file with the words as they are sung, every chorus written out")
    m.add_argument("--title", required=True, help="the title exactly as Jason wrote it")
    m.add_argument("--by", required=True, help="the writers, from the Credits Ledger. Never guessed")
    m.add_argument("--year", required=True, type=int, help="the year after the copyright sign")
    m.add_argument("--out", required=True, help="the new folder; it must not exist yet")
    m.add_argument("--stems", help="the folder with the stems that came with the song")
    m.add_argument("--date", help='the line under the title, like "Circa 1991"; the year if it is left out')
    m.add_argument("--tempo", type=float, help="beats in a minute, if it is known")
    m.add_argument("--bar-one", type=float, nargs="+", metavar="SECONDS", help="a second in the song where a bar begins, if you hear it, or several; then the bars are not guessed")
    m.add_argument("--beats", type=int, choices=(2, 3, 4, 6), default=4, help="beats in a bar: 3 for a waltz (default: 4)")
    m.add_argument("--key", help='the key, if it is known, like "G major" or "Em"')
    m.add_argument("--timed", help="a .confidence.json that Lyric Timer already made for this song and these lyrics")
    m.add_argument("--owner", default="Full Moon Music", help="after the copyright sign (default: Full Moon Music)")
    m.add_argument("--ai-notice", default=NOTICE, help=f'the small line at the foot (default: "{NOTICE}")')
    m.add_argument("--song-catcher", help="the folder of Song Catcher's source")
    m.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    a.file_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", a.title).strip(" .") or "Song"
    if re.match(r"(con|prn|aux|nul|com\d|lpt\d)\s*(\.|$)", a.file_title, re.I):  # names Windows keeps for itself
        a.file_title = "_" + a.file_title
    try:
        if a.tempo is not None and not 30 <= a.tempo <= 260:
            raise Problem("--tempo is a number from 30 to 260.")
        for name, said in (("--title", a.title), ("--by", a.by), ("--owner", a.owner), ("--ai-notice", a.ai_notice)):
            if not said.strip():
                raise Problem(f"{name} is empty. It is printed on every page.")
        if not 1900 <= a.year <= 2100:
            raise Problem("--year is a year in four figures, like 2026.")
        if not all(0 <= t < 86400 for t in a.bar_one or []):
            raise Problem("--bar-one is a number of seconds in the song, from 0.")
        r = make(a)
    except (Problem, OSError, ValueError, ImportError) as why:
        print(json.dumps({"error": str(why)}) if a.json else f"STOPPED: {why}", file=sys.stdout if a.json else sys.stderr)
        return 2
    if a.json:
        print(json.dumps(r))
    else:
        print("\n".join([f"{'COMPLETE' if r['complete'] else 'NOT COMPLETE'}: {r['folder']}", *(f"  {x}" for x in r["made"]),
                         *(f"  MISSING: {x}" for x in r["missing"]), *(f"  CHECK: {x}" for x in r["check"])]))
    return 0 if r["complete"] else 1


if __name__ == "__main__":
    sys.exit(main())
