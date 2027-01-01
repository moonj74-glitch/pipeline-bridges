"""Clip Catcher: copies new video clips from Downloads into the right song's folder, under the right name.

    py -m pipeline_bridges.clip_catcher --lists FOLDER            shows what it would do, changes nothing
    py -m pipeline_bridges.clip_catcher --lists FOLDER --run      copies

Whoever orders clips puts a text file named "CLIP LIST - <anything>.txt" in that folder:

    TO: C:\\Users\\jason\\Dropbox\\AAA - Music Videos\\Where I Want to Be\\03 Cut
    26445501 | WIWTB 18 - A1 S02 Clay Rising On The Wheel - Try 1.mp4

The number is the clip's exact size in bytes. A clip is copied only when its size fits one line and no other.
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

CLIPS = {".mp4", ".mov", ".webm"}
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
    """(bytes of origin information, cut short). Kling's download adds "uuid" blocks, which the size on its own page leaves out."""
    total, at, size, first = 0, 0, path.stat().st_size, None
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
            at += length
    return total if at == size else 0, at != size and first in BOXES


def read_list(path: Path) -> tuple[list, list]:
    """One clip list -> (rows of (size, target), problems)."""
    rows, problems, folder = [], [], None
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("a letter in it cannot be read; save the list as UTF-8") from None
    for number, line in enumerate(text.splitlines(), 1):
        to, row = re.match(r"\s*TO:\s*(.*?)\s*$", line), re.match(r"\s*([\d,]+)\s*\|\s*(.+?)\s*$", line)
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
                if folder is None:
                    raise ValueError("there is no usable TO: folder above this line")
                if re.search(r"[\\/]", name) or Path(name).suffix.lower() not in CLIPS:
                    raise ValueError("the name must be one file name ending in .mp4, .mov or .webm")
                rows.append((int(row[1].replace(",", "")), paths.approved_path(folder / name, exists=None)))
        except (ValueError, OSError) as exc:
            problems.append(f"{path.name}, line {number}: {exc}")
    return rows, problems


def copy(source: Path, target: Path) -> str:
    """Copy, read the copy back, and only then give it its name. Returns its SHA-256."""
    before = source.stat()
    if not settled(source):
        raise OSError("the download is still changing")
    part = target.with_name(f"~clip {uuid.uuid4().hex}.tmp")  # short, and Dropbox leaves ~*.tmp alone
    digest = hashlib.sha256()
    with part.open("xb") as out:
        try:
            with source.open("rb") as f:
                for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
                    digest.update(block)
                    out.write(block)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            after = source.stat()
            if (after.st_size, after.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                raise OSError("the download changed while it was copied")
            if paths.sha256(part) != digest.hexdigest():
                raise OSError("the copy did not match the original")
            os.link(part, target)  # unlike a rename, this fails on every system when the name is taken
        finally:
            out.close()
            part.unlink()  # only ever the file made four lines up
    return digest.hexdigest()


def one_pass(lists: Path, downloads: Path, run: bool, record: str | None = None) -> tuple[list, list, list]:
    """Returns (copied or would copy, needs a look, clips on no list). record: what the record says so far."""
    rows, problems = {}, []
    for path in sorted(lists.glob("CLIP LIST - *.txt")):
        try:
            found, wrong = read_list(paths.approved_path(path, exists=True))
        except (ValueError, OSError) as exc:
            found, wrong = [], [f"{path.name}: {exc}"]
        problems += wrong
        for size, target in found:
            rows.setdefault(target, set()).add(size)
    clips, broken = [], set()
    for p in sorted(downloads.iterdir()):
        if p.suffix.lower() in CLIPS and plain(p) and settled(p):
            size, (extra, cut) = p.stat().st_size, extra_block(p)
            clips.append((p, {size, size - extra}))
            if cut:
                broken.add(p)
    fitting = {target: [p for p, sizes in clips if sizes & wanted and p.suffix.lower() == target.suffix.lower()]
               for target, wanted in rows.items()}
    done, said = [], (record or "").casefold()
    for target, fits in fitting.items():
        place = f"{target.parent.relative_to(videos_root())} | {target.name}"  # two songs may both have a shot.mp4
        if len(rows[target]) > 1:
            problems.append(f"{place}: the lists give it more than one size")
            continue
        if not fits:
            continue  # not here yet
        if target.exists():
            if not any(target.stat().st_size == p.stat().st_size and paths.sha256(target) == paths.sha256(p) for p in fits):
                problems.append(f"{place}: this name is already used by another file; nothing was copied")
            elif record is not None and not any(x.casefold() in said for x in (f"| COPIED | {place} | from ", f"| LOOK | {place}: {MISSED}\n")):
                problems.append(f"{place}: {MISSED}")
        elif any(set(fits) & set(other) for name, other in fitting.items() if name != target):
            problems.append(f"{place}: a download fits this line and another one, so a person must choose")
        elif len(fits) > 1 and len({paths.sha256(p) for p in fits}) > 1:
            problems.append(f"{place}: {len(fits)} different downloads have this size, so a person must choose")
        elif broken & set(fits):
            problems.append(f"{place}: the download is not a whole video; get it again")
        else:
            try:
                check = copy(fits[0], target) if run else ""
                done.append(f"{place} | from {fits[0].name}"
                            + (f" | SHA-256 {check}" if run else ""))
            except OSError as exc:
                problems.append(f"{place}: not copied: {exc}")
    return done, problems, [p for p, _ in clips if not any(p in fits for fits in fitting.values())]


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
    except (ValueError, OSError) as exc:
        p.error(str(exc))
    done, problems, strangers = one_pass(lists, downloads, a.run, record.read_text(encoding="utf-8") if record.exists() else "")
    if a.run:
        note(record, done, problems)
    for title, lines in (("COPIED" if a.run else "WOULD COPY", done), ("NEEDS A LOOK", problems),
                         ("ON NO LIST, LEFT ALONE", [x.name for x in strangers])):  # on this screen only, never in the record
        print(f"{title}: {len(lines)}", *(f"  {x}" for x in lines), sep="\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
