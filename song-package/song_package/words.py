"""The lyrics as sung, laid out as in Jason's songbooks: a chorus is printed once, and after that only "(Chorus)"."""
from __future__ import annotations

import re
import unicodedata

# [Verse 1]  (Chorus)  [Guitar Solo]  Chorus:  (Chorus) x2
KINDS = "verse|pre[- ]?chorus|chorus|refrain|hook|bridge|break|interlude|instrumental|intro|outro|solo|tag|end"
_HEAD = re.compile(rf"\s*[\[(]\s*([^\])]*\b(?:{KINDS})\b[^\])]*)[\])]\s*(?:x\s*(\d+))?\s*|\s*((?:{KINDS})(?:\s+\d+)?)\s*:\s*", re.I)
TIMES = r"x\s*\d+|\d+\s*(?:x|times)"
AGAIN = r"repeat(?:s|ed)?|again|twice"  # only after the name of a part that nobody sings: "(break again)" may be a line
REPEATS = {"Chorus", "Refrain", "Hook"}  # other names for one thing
_SUNG = re.compile(r"\b(i|i'm|you|we|he|she|it|they|me|my|your|our|his|her|their|the|a|an|this|that|no|never|don't|to|of|in|on)\b", re.I)


def _heading(raw: str):
    """Is this line the name of a part? In round brackets it may be something that is sung, like "(we never end)"."""
    head = _HEAD.fullmatch(raw)
    if head and head.group(1) and raw.strip().startswith("("):
        name = re.search(KINDS, head.group(1), re.I)
        before, after = head.group(1)[:name.start()], head.group(1)[name.end():]
        if name.group().lower() == "end" and before.strip().lower() not in ("", "the"):
            return None  # "(love without end)" is sung
        often = f"{TIMES}|{AGAIN}" if re.fullmatch("verse|pre[- ]?chorus|chorus|refrain|bridge", name.group(), re.I) else TIMES
        if _SUNG.search(before.replace("’", "'")) or len(before.split()) > 3 or not re.fullmatch(rf"\s*(\d+|{often}|[A-Z])?\s*([-:,.].*)?", after, re.I):
            return None
    return head


def plain(text: str) -> list[str]:
    """The words of a line as Lyric Timer counts them, so that its time for each word can be used."""
    flat = unicodedata.normalize("NFKD", (text or "").casefold().replace("’", "'"))
    return re.findall(r"[^\W_]+", "".join(c for c in flat if not unicodedata.combining(c)).replace("'", ""))


def _kind(raw: str) -> str:
    """The short name that is printed: "Guitar Solo" stays, "Chorus 2 - louder" becomes "Chorus", a verse gets none."""
    name = re.search(KINDS, raw, re.I).group().lower()
    if name == "verse":
        return ""
    if name.startswith("pre"):
        return "Pre-Chorus"
    if name in ("solo", "break"):
        return " ".join(w.capitalize() for w in re.sub(r"[^A-Za-z ]", " ", re.sub(rf"\b(?:{TIMES})\b", " ", raw, flags=re.I)).split())
    return name.capitalize()


def _times(head) -> int:
    """How often: "(Chorus) x2", "(Chorus x2)", "(Chorus twice)". "Chorus 2" is the second one, not two of them."""
    said = head.group(1) or ""
    inside = re.search(r"\bx\s*(\d+)|\b(\d+)\s*(?:x|times)\b", said, re.I)
    return int(head.group(2) or (inside and (inside.group(1) or inside.group(2))) or (2 if re.search(r"\btwice\b", said, re.I) else 1))


def blocks(lines: list[str]) -> list[dict]:
    """Verses, choruses and so on, in order: {kind, times, lines: [(number of the line in the file, text)]}."""
    found, open_ = [], None
    for n, raw in enumerate(lines):
        text, head = raw.strip(), _heading(raw)
        if head:
            open_ = {"kind": _kind(head.group(1) or head.group(3)), "times": _times(head), "lines": [], "named": True}
            found.append(open_)
        elif not text:
            if open_ and open_["lines"]:
                open_ = None
        elif plain(text):
            if open_ is None:
                open_ = {"kind": "", "times": 1, "lines": [], "named": False}
                found.append(open_)
            open_["lines"].append((n, " ".join(text.split())))
    return [b for b in found if b["lines"] or b["kind"]]


def _same(block):
    """Letter for letter, so that "papa" and "papá" are two words. Capitals and punctuation do not matter."""
    return tuple(tuple(re.findall(r"\w+", unicodedata.normalize("NFC", text.casefold().replace("’", "'")).replace("'", ""))) for _, text in block["lines"])


def sheet(lines: list[str]) -> list[dict]:
    """What to print: {"mark": "(Chorus) x2"} or {"lines": [[places in the file where this line is sung], text], "mark": ...}."""
    parts = blocks(lines)
    def verse(b):  # called a verse in the file: it is printed every time, even with the words of the chorus
        return b["named"] and not b["kind"]
    counts = {}
    for b in parts:
        if b["lines"] and not verse(b):
            counts[_same(b)] = counts.get(_same(b), 0) + 1
    out, seen = [], {}
    def before(b):
        """The part that was printed with these words and this name. An outro with the words of the chorus is still the outro."""
        for part in [] if verse(b) else seen.get(_same(b), []):
            if not b["kind"] or not part["kind"] or b["kind"] == part["kind"] or {b["kind"], part["kind"]} <= REPEATS:
                return part
    for b in parts:
        kind = b["kind"] or ("Chorus" if b["lines"] and not verse(b) and counts[_same(b)] > 1 else "")
        first = before(b)
        if b["lines"] and not first:
            part = {"mark": f"({kind})" if kind else "", "kind": kind, "times": b["times"],
                    "lines": [[[n], text] for n, text in b["lines"]], "named": b["named"]}
            if not verse(b):
                seen.setdefault(_same(b), []).append(part)
            out.append(part)
            continue
        if b["lines"]:  # sung again: print only its name, and remember where
            kind = first["kind"] or kind
            for (places, _), (n, _) in zip(first["lines"], b["lines"]):
                places.append(n)
        last = out[-1] if out else None
        again = {"times": b["times"], "places": [n for n, _ in b["lines"]], "first": first if b["lines"] else None}
        if last and not last["lines"] and last["kind"] == kind:
            last["times"] += b["times"]
            last["again"].append(again)
        else:
            out.append({"mark": f"({kind})", "kind": kind, "times": b["times"], "lines": [], "again": [again]})
    for part in out:
        if part["times"] > 1 and part["mark"]:
            part["mark"] += f" x{part['times']}"
    return out


def chords_over(text: str, row: dict, chords: list[dict], until: float):
    """[(letter position, chord)] for one line, or None when the line has no sure time.
    A chord stands over the word that is sung when it changes. A change after the last word stands behind the line."""
    if row.get("start") is None:
        return None
    words = list(re.finditer(r"\S+", text))
    known, n = [], 0  # (time, first letter, the letter after it): one for each word, and for each half of "half-way"
    times = row.get("word_starts") or []
    for w in words:
        halves = [(w.start() + h.start(), w.start() + h.end()) for h in re.finditer(r"[^\W_]+(?:['’][^\W_]+)*", w.group())]
        size = len(plain(w.group()))
        if len(halves) != size or size < 2:
            halves = [(w.start(), w.end())] * size
        known += [(t, *half) for t, half in zip(times[n:n + size], halves) if t is not None]
        n += size
    if n != len(times):  # no time for each word: only the chord at the start of the line is known
        known = []
    if words and (not known or known[0][1] >= words[0].end()):
        known.insert(0, (row["start"], words[0].start(), words[0].end()))
    first = known[0][0] if known else row["start"]
    def leads(c):  # heard by the time the line begins, and not the change that comes with its second word
        late = c["start"] - first
        return late <= 0 or late <= 0.3 and all(late <= abs(c["start"] - k[0]) for k in known[1:])
    now = [c for c in chords if leads(c)]
    over = {words[0].start(): now[-1]["chord"]} if now and words else {}
    held = []  # changes between two words stand after the one before them; two changes under one long word are both printed
    for c in chords:
        if leads(c) or not c["start"] < until or not known:
            continue
        near = min(known, key=lambda k: abs(k[0] - c["start"]))
        if abs(near[0] - c["start"]) > 0.5:
            end = [k for k in known if k[0] <= c["start"]][-1][2]
            held.append((end + (1 if end == words[-1].end() else 0), c["chord"]))
        else:
            over[near[1]] = c["chord"]
    out = []
    for at, name in sorted([*over.items(), *held], key=lambda x: x[0]):
        if name != "N" and (not out or out[-1][1] != name):
            out.append((at, name))
    return out
