"""Clip Catcher: copies new video clips from Downloads into the right song's folder, under the right name.

    py -m pipeline_bridges.clip_catcher --lists FOLDER            shows what it would do, changes nothing
    py -m pipeline_bridges.clip_catcher --lists FOLDER --run      copies

Whoever orders clips puts a text file named "CLIP LIST - <anything>.txt" in that folder:

    TO: C:\\Users\\jason\\Dropbox\\AAA - Music Videos\\Where I Want to Be\\03 Cut
    26445501 | WIWTB 18 - A1 S02 Clay Rising On The Wheel - Try 1.mp4

A line that begins with # is a note. The number is the clip's exact size in bytes. A clip is copied only when its size fits one line and no other.
The size is all it knows: another clip of exactly that size would pass, so look at a clip before it is used.
It never moves, deletes or overwrites, and clips only go into a project that has a "03 Cut" folder. What was copied, and what needs a look, goes into
"CLIP CATCHER - Record.txt" beside the lists. Claude Code PC seat (claude-opus-5-6), idea by Claude Duet.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import os
import re
import struct
import sys
import time
import uuid
from pathlib import Path

from . import paths
from .own_file import OwnFile

CLIPS = {".mp4", ".mov"}
RECORD = "CLIP CATCHER - Record.txt"
MISSED = "the same clip is already there, but this record did not have it"
SETTLED = 10  # seconds without a change before a download counts as finished
BOXES = {b"ftyp", b"mdat", b"moov", b"free", b"skip", b"wide", b"uuid"}  # what an mp4 or mov can begin with


def videos_root() -> Path:
    return paths.ROOT / "Dropbox" / "AAA - Music Videos"


def plain(path: Path) -> bool:
    """A normal file that is really here, not a link to somewhere else."""
    try:
        return paths.approved_path(path, exists=True).is_file()
    except (ValueError, OSError):
        return False


def settled(path: Path) -> bool:
    """Nobody is still writing it. shortcut: only Windows can say that a program has it open to write; elsewhere a paused download passes."""
    if time.time() - path.stat().st_mtime <= SETTLED:
        return False
    if os.name == "nt":
        import _winapi
        try:  # open to read, and let nobody write (share mode 1): refused when a writer has it
            _winapi.CloseHandle(_winapi.CreateFile(str(path), _winapi.GENERIC_READ, 1, 0, _winapi.OPEN_EXISTING, 0, 0))
        except OSError:
            return False
    return True


def extra_block(path: Path) -> tuple[int, bool]:
    """(bytes of origin information, not a whole video). Kling's download adds "uuid" blocks, which the size on its own page leaves out."""
    total, at, size, first, film = 0, 0, path.stat().st_size, None, False
    with path.open("rb") as f:
        while at + 8 <= size:
            f.seek(at)
            head = f.read(16)
            length, kind = struct.unpack(">I4s", head[:8])
            if length == 1 and len(head) == 16:
                length = struct.unpack(">Q", head[8:])[0]
            first = first or kind
            if length == 0:  # "to the end of the file"
                length = size - at
            if length < 8:  # not a video box
                break
            total += length if kind == b"uuid" else 0
            film = film or kind == b"mdat"
            at += length
    return total if at == size else 0, first not in BOXES or at != size or not film


def read_list(path: Path) -> tuple[list, list]:
    """One clip list -> (rows of (size, target), problems). A line with a fault keeps its size, with None as target."""
    rows, problems, folder = [], [], None
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("a letter in it cannot be read; save the list as UTF-8") from None
    if "\0" in text:  # two bytes a letter: every line would be passed over without a word
        raise ValueError("its letters cannot be read; save the list as UTF-8")
    for number, line in enumerate(text.splitlines(), 1):
        to, row = re.match(r"\s*TO\s*:\s*(.*?)\s*$", line, re.I), re.match(r"\s*([\d,]+)\s*\|\s*(.+?)\s*$", line)
        try:
            if to:
                folder = None
                found = paths.approved_path(to[1], exists=True, folder=True)
                # "03 Cut" is what every song has and no office folder (AI TESTS, 00 Hub Mailbox) has
                if videos_root() not in found.parents or not (
                        videos_root() / found.relative_to(videos_root()).parts[0] / "03 Cut").is_dir():
                    raise ValueError("clips only go into a song's folder in AAA - Music Videos, one that has a 03 Cut folder")
                folder = found
            elif row:
                name = row[2]
                if not int(row[1].replace(",", "")):
                    raise ValueError("the size is 0")
                if folder is None:
                    raise ValueError("there is no usable TO: folder above this line")
                if re.search(r"[\\/]", name) or Path(name).suffix.lower() not in CLIPS:
                    raise ValueError("the name must be one file name ending in .mp4 or .mov")
                rows.append((int(row[1].replace(",", "")), paths.approved_path(folder / name, exists=None)))
            elif line.lstrip().startswith("#"):
                continue
            elif re.search(r"[A-Za-z]:[\\/]|[\\/].*[\\/]", line):  # or its clips would go to the song above
                folder = None
                raise ValueError("this looks like a folder, but the line does not begin with TO:")
            elif re.search(r"\.(mp4|mov)\b", line, re.I):
                rows += [(int(n), None) for n in re.findall(r"\d{3,}", re.sub(r"(?<=\d)[.,](?=\d)", "", line))]
                raise ValueError("this looks like a clip; write it as: size in bytes | name.mp4")
        except (ValueError, OSError) as exc:
            problems.append(f"{path.name}, line {number}: {exc}")
            if row and not to:
                rows.append((int(row[1].replace(",", "")), None))
    return rows, problems


def copy(source: Path, target: Path, listed: tuple | None = None) -> str:
    """Copy, read the copy back, and only then give it its name. listed: (size, time) when it was fitted to its line. Returns its SHA-256."""
    before = source.stat()
    if listed not in (None, (before.st_size, before.st_mtime_ns)) or not settled(source):
        raise OSError("the download is still changing")
    part = target.with_name(f"~clip {uuid.uuid4().hex}.tmp")  # short, and Dropbox leaves ~*.tmp alone
    digest = hashlib.sha256()
    with OwnFile(part) as out:  # without a name at the end, it is removed: only ever this file
        with source.open("rb") as f:
            for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
                digest.update(block)
                out.write_part(block)
        out.sync()
        after = source.stat()
        if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
            raise OSError("the download changed while it was copied")
        again = hashlib.sha256()
        for block in out.read_back():
            again.update(block)
        if again.digest() != digest.digest():
            raise OSError("the copy did not match the original")
        out.give(target)  # never replaces a file that is there
    return digest.hexdigest()


def one_pass(lists: Path, downloads: Path, run: bool, record: str | None = None) -> tuple[list, list, list]:
    """Returns (copied or would copy, needs a look, clips on no list). record: what the record says so far."""
    rows, problems, unread = {}, [], False
    named = set(lists.glob("CLIP LIST - *.txt"))
    problems += [f"{path.name}: this list is not read, because its name is not CLIP LIST - something.txt"
                 for path in sorted(lists.iterdir()) if path.name.upper().startswith("CLIP LIST") and path not in named]
    for path in sorted(named):
        try:
            found, wrong = read_list(paths.approved_path(path, exists=True))
        except (ValueError, OSError) as exc:
            found, wrong, unread = [], [f"{path.name}: {exc}; nothing is copied until this list can be read"], True
        problems += wrong
        for size, target in found:
            rows.setdefault(target, set()).add(size)
    clips, seen, broken, barred, arriving = [], {}, set(), set(), set()
    for p in sorted(downloads.iterdir()):
        if p.suffix.lower() not in CLIPS or not p.is_file():
            continue
        try:
            size = p.stat().st_size
        except OSError:
            continue  # gone since the folder was read
        if not plain(p):  # it may not be opened, but it can still be the clip that was meant
            barred.add(p)
            clips.append((p, {size}))
            continue
        try:
            if settled(p):
                now = p.stat()
                extra, cut = extra_block(p)
                clips.append((p, {now.st_size, now.st_size - extra}))
                seen[p] = (now.st_size, now.st_mtime_ns)
                if cut:
                    broken.add(p)
            else:  # not opened while something still writes it
                arriving.add(p)
                clips.append((p, {size}))
        except FileNotFoundError:
            continue
        except OSError:
            barred.add(p)
            clips.append((p, {size}))
    fitting = {target: [p for p, sizes in clips if sizes & wanted and (target is None or p.suffix.lower() == target.suffix.lower())]
               for target, wanted in rows.items()}
    doubtful = set(fitting.pop(None, []))
    done, left, said = [], {p for p, _ in clips} - arriving, (record or "").casefold().splitlines()
    for target, fits in fitting.items():
        place = f"{target.parent.relative_to(videos_root())} | {target.name}"  # two songs may both have a shot.mp4
        if len(rows[target]) > 1:
            problems.append(f"{place}: the lists give it more than one size")
            continue
        told = [x for x in said if f" | {place} | from ".casefold() in x or f" | {place}: {MISSED}".casefold() in x]
        if arriving & set(fits):
            continue  # it may be the one that was meant: wait until it is done
        if not fits:  # not here yet, or already copied and cleared away
            if target.exists() and record is not None and not told:
                problems.append(f"{place}: {MISSED}; its download is gone, so it was not compared")
            continue
        try:
            if target.exists():
                there = paths.sha256(target)
                same = {p for p in fits if p not in barred and target.stat().st_size == p.stat().st_size and paths.sha256(p) == there}
                left -= same
                if not same:
                    problems.append(f"{place}: this name is already used by another file; nothing was copied")
                elif record is not None and not any(there in x for x in told):
                    problems.append(f"{place}: {MISSED} | SHA-256 {there}")
                continue
            left -= set(fits)
            if unread:
                continue
            if doubtful & set(fits):
                problems.append(f"{place}: a download fits this line and one with a fault in it, so a person must choose")
            elif any(set(fits) & set(other) for name, other in fitting.items() if name != target):
                problems.append(f"{place}: a download fits this line and another one, so a person must choose")
            elif barred & set(fits):
                problems.append(f"{place}: a download of this size may not be opened here, so a person must choose")
            elif len(fits) > 1 and len({paths.sha256(p) for p in fits}) > 1:
                problems.append(f"{place}: {len(fits)} different downloads have this size, so a person must choose")
            elif broken & set(fits):
                problems.append(f"{place}: the download is not a whole video; get it again")
            else:
                try:
                    check = copy(fits[0], target, seen[fits[0]]) if run else ""
                    done.append(f"{place} | from {fits[0].name}"
                                + (f" | SHA-256 {check}" if run else ""))
                except OSError as exc:
                    problems.append(f"{place}: not copied: {exc}")
        except OSError as exc:  # one file that is held, or gone, does not stop the others
            left -= set(fits)
            problems.append(f"{place}: could not be looked at now: {exc.strerror or 'a file is not readable'}")
    return done, problems, sorted(left)


def note(record: Path, done: list, problems: list) -> None:
    """Add new lines only; a problem that stays is written once."""
    old = record.read_text(encoding="utf-8") if record.exists() else ""
    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    new = [f"{now} | COPIED | {x}" for x in done] + [
        f"{now} | LOOK | {x}" for x in dict.fromkeys(problems) if f"| LOOK | {x}\n" not in old]
    if new:
        with record.open("a", encoding="utf-8", newline="\n") as f:
            f.write("".join(x + "\n" for x in new))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="clip-catcher", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--lists", required=True, help="the folder with the CLIP LIST files")
    p.add_argument("--downloads", default=str(paths.ROOT / "Downloads"))
    p.add_argument("--run", action="store_true", help="copy; without it nothing is changed")
    a = p.parse_args(argv)
    if sys.stdout and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    try:
        lists = paths.approved_path(a.lists, exists=True, folder=True)
        downloads = paths.approved_path(a.downloads, exists=True, folder=True)
        record = paths.approved_path(lists / RECORD, exists=None)  # before anything is copied
        try:
            said = record.read_text(encoding="utf-8") if record.exists() else ""
        except UnicodeDecodeError:
            raise ValueError(f"A letter in {RECORD} cannot be read; save it as UTF-8. Nothing was copied.") from None
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    done, problems, strangers = one_pass(lists, downloads, a.run, said)
    if a.run:
        note(record, done, problems)
    for title, lines in (("COPIED" if a.run else "WOULD COPY", done), ("NEEDS A LOOK", problems),
                         ("ON NO LIST, LEFT ALONE", [x.name for x in strangers])):  # on this screen only, never in the record
        print(f"{title}: {len(lines)}", *(f"  {x}" for x in lines), sep="\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
