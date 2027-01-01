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
from pathlib import Path

from . import paths

CLIPS = {".mp4", ".mov", ".webm"}
RECORD = "CLIP CATCHER - Record.txt"
SETTLED = 10  # seconds without a change before a download counts as finished


def videos_root() -> Path:
    return paths.ROOT / "Dropbox" / "AAA - Music Videos"


def plain(path: Path) -> bool:
    """A normal file that is really here, not a link to somewhere else."""
    try:
        return paths.approved_path(path, exists=True).is_file()
    except (ValueError, OSError):
        return False


def extra_block(path: Path) -> int:
    """Bytes of origin information ("uuid" blocks) that Kling's download adds. The size on its own page leaves them out."""
    total, at, size = 0, 0, path.stat().st_size
    with path.open("rb") as f:
        while at + 8 <= size:
            f.seek(at)
            head = f.read(16)
            length, kind = struct.unpack(">I4s", head[:8])
            if length == 1 and len(head) == 16:
                length = struct.unpack(">Q", head[8:])[0]
            if length < 8:  # 0 means "to the end"; anything else is not a video box
                break
            total += length if kind == b"uuid" else 0
            at += length
    return total if at == size else 0


def read_list(path: Path) -> tuple[list, list]:
    """One clip list -> (rows of (size, target), problems)."""
    rows, problems, folder = [], [], None
    for number, line in enumerate(path.read_text(encoding="utf-8-sig", errors="replace").splitlines(), 1):
        to, row = re.match(r"\s*TO:\s*(.+?)\s*$", line), re.match(r"\s*([\d,]+)\s*\|\s*(.+?)\s*$", line)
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
    part = target.with_name(f"~{target.name}.tmp")  # Dropbox leaves ~*.tmp alone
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
            if paths.sha256(part) != digest.hexdigest():
                raise OSError("the copy did not match the original")
            os.link(part, target)  # unlike a rename, this fails on every system when the name is taken
        finally:
            out.close()
            part.unlink()  # only ever the file made four lines up
    return digest.hexdigest()


def one_pass(lists: Path, downloads: Path, run: bool) -> tuple[list, list, list]:
    """Returns (copied or would copy, needs a look, clips on no list)."""
    rows, problems = {}, []
    for path in sorted(lists.glob("CLIP LIST - *.txt")):
        try:
            found, wrong = read_list(paths.approved_path(path, exists=True))
        except (ValueError, OSError) as exc:
            found, wrong = [], [f"{path.name}: {exc}"]
        problems += wrong
        for size, target in found:
            if rows.setdefault(target, size) != size:
                problems.append(f"{target.name}: two lists give it a different size")
                rows[target] = None
    clips = []
    for p in sorted(downloads.iterdir()):
        if p.suffix.lower() in CLIPS and plain(p) and time.time() - p.stat().st_mtime > SETTLED:
            size = p.stat().st_size
            clips.append((p, {size, size - extra_block(p)}))
    fitting = {target: [p for p, sizes in clips if size in sizes and p.suffix.lower() == target.suffix.lower()]
               for target, size in rows.items()}
    done = []
    for target, fits in fitting.items():
        if not fits:
            continue  # not here yet
        if target.exists():
            if not any(target.stat().st_size == p.stat().st_size and paths.sha256(target) == paths.sha256(p) for p in fits):
                problems.append(f"{target.name}: this name is already used by another file; nothing was copied")
        elif any(set(fits) & set(other) for name, other in fitting.items() if name != target):
            problems.append(f"{target.name}: a download fits this line and another one, so a person must choose")
        elif len(fits) > 1 and len({paths.sha256(p) for p in fits}) > 1:
            problems.append(f"{target.name}: {len(fits)} different downloads have this size, so a person must choose")
        else:
            try:
                check = copy(fits[0], target) if run else ""
                done.append(f"{target.parent.relative_to(videos_root())} | {target.name} | from {fits[0].name}"
                            + (f" | SHA-256 {check}" if run else ""))
            except OSError as exc:
                problems.append(f"{target.name}: not copied: {exc}")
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
    done, problems, strangers = one_pass(lists, downloads, a.run)
    if a.run:
        note(record, done, problems)
    for title, lines in (("COPIED" if a.run else "WOULD COPY", done), ("NEEDS A LOOK", problems),
                         ("ON NO LIST, LEFT ALONE", [x.name for x in strangers])):  # on this screen only, never in the record
        print(f"{title}: {len(lines)}", *(f"  {x}" for x in lines), sep="\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
