"""One command for every editing and utility tool on Jason's PC, so any AI starts them the same way.

    py -m pipeline_bridges.suite list [--json]
    py -m pipeline_bridges.suite <tool> [the tool's own arguments]
    py -m pipeline_bridges.suite check [P12 [its own arguments]]     the small checking programs in Dropbox
    py -m pipeline_bridges.suite window        the same tools with buttons, for Jason

From any other folder: py C:\\Users\\jason\\api-programs\\pipeline-bridges\\tools.py list

It finds the tool, gives it the right Python and the shared transcriber, and passes back its output and exit code.
A command that can spend money is refused unless --jason-said-yes comes right after the tool's name: only for a run
Jason has approved himself. Your own folder stays the working folder. Claude Code PC seat (claude-opus-5-6).
"""
import json
import os
import re
import subprocess
import sys
import webbrowser
from pathlib import Path

HOME = Path(r"C:\Users\jason")
ROOT = Path(os.environ.get("AAA_TOOLS_ROOT") or HOME / "api-programs")
SPEECH = ROOT / "local-tape-transcriber"
YES = "--jason-said-yes"
SURGE = HOME / "Dropbox" / "AAA - Music Videos" / "AI TESTS" / "16 Claude Surge 2"
CREATIVE_PYTHON = HOME / "WanGP" / "environments" / "1e98bb6cb4e24b9f94e9c658cb6a7208" / "Scripts" / "python.exe"

# name: (folder, module or script, what it does, which arguments keep a paid tool free)
# None = never paid. A set = free only when the first word, or a -- option, is in it. A "--word" = paid only with that option.
TOOLS = {
    "shotlist": (ROOT / "shotlist-maker", "shotlist_maker", "lyrics to a timed shot list",
                 {"check", "export", "usage", "--dry-run"}),
    "lyric-timer": (ROOT / "lyric-timer", "lyric_timer", "song and lyrics to timed lyrics", None),
    "song-catcher": (HOME / "CodeTests" / "song-catcher-private", "tools/listen.js",
                     "one sound file to MIDI, tab, chords and sheet music", None),
    "song-package": (ROOT / "song-package", "song_package", "a finished AI song to its sheets, MIDI and lead chart", None),
    "draft-stills": (ROOT / "draft-stills", "draft_stills", "shot list to draft pictures", "--run"),
    "animator": (ROOT / "offline-music-animator-v2", "music-video.js", "pictures and song to video", "--run"),
    "lipsync": (HOME / "CodeTests" / "lip-sync-studio", "lipsync", "cartoon lip-sync shots", None),
    "lipsync-queue": (HOME / "CodeTests" / "lip-sync-studio", "lipsync.queue", "a list of lip-sync shots", None),
    "effects": (ROOT / "studio-effects", "src/standalone.js", "one sound effect on a WAV file", None),
    "qc": (ROOT / "qc-gate", "qc_gate", "checks finished videos", None),
    "bridges": (ROOT / "pipeline-bridges", "pipeline_bridges", "the song's job file and the steps between tools",
                "--approve-spend"),
    "status-board": (ROOT / "status-board", "status_board", "one page from notes and tool results", None),
    "drift": (ROOT / "drift-checker", "drift_checker", "finds copies and notes that no longer match", None),
    "publishing-check": (HOME / "publishing-checker", "publishing_checker", "approved chapters against a book file", None),
    "transcribe": (SPEECH, "transcriber", "one recording to text", None),
    "recordings": (ROOT / "recording-command-center", "rcc", "recordings: add, search, label, export", None),
    "plaud-switch": (ROOT / "recording-command-center", "rcc.keeper", "is the Plaud program on; turn it on or off", None),
    "plaud": (ROOT / "plaud-sorter", "plaud_sorter", "Plaud recordings into book folders",
              {"--dry-run", "--show-books", "--usage", "--apply-review"}),
    "pitch-kit": (ROOT / "sync-pitch-kit", "pitchkit", "draft licensing one-sheets", {"render", "usage", "--dry-run"}),
    "archive-index": (ROOT / "archive-indexer", "archive_indexer", "catalog of old papers",
                      {"--dry-run", "--usage", "--check"}),
    "manuscript-review": (ROOT / "manuscript-review-bot", "manuscript_review_bot", "whole-manuscript reviews",
                          {"init", "status", "usage", "--dry-run"}),
    "songs-page": (ROOT / "pipeline-bridges" / "one-page", "show", "songs, videos, sales and what is next on one page", None),
    "health": (HOME / "CodeTests" / "health-page", "health_page", "an Apple Health export to one page, on this PC only", None),
    "dispatch-desk": (ROOT / "pipeline-bridges", "dispatch_desk", "one prompt to several AI reviewers", None),
    "local-studio": (HOME / "Creative Tools" / "AAA Local Studio 02" / "Phone", "studio_client.py",
                     "titles, storyboard pages and silent test cuts", None),
    "book-command-center": (HOME / "Documents" / "Book Command Center", "bookcc", "every book, its files and its state", None),
    "local-ai": (HOME / "Desktop" / "LOCAL AI" / "LAI APPv4 - Version 0.1.9", "local_ai.launcher",
                 "a private AI that runs on this PC", None),
    "memoir-archive": (ROOT / "memoir-archive" / "MemoirArchive", "MemoirArchive.exe", "search the memoir papers and note memories", None),
    "mileage-log": (None, "https://moonj74-glitch.github.io/mileage-log/", "miles driven, on the phone", None),
}
SPEECH_TOOLS = {"lyric-timer", "transcribe", "recordings"}  # draft-stills and bridges only borrow from it
RHUBARB = ROOT / "offline-music-animator-v2" / "third-party" / "rhubarb-1.14.0" / "rhubarb.exe"  # the mouth-shape helper


def spends(name: str, args: list) -> bool:
    free = TOOLS[name][3]
    if free is None or {"-h", "--help", "--version"} & set(args):
        return False
    if isinstance(free, str):  # shortened forms count too: the tools accept them
        return any(len(a) > 3 and free.startswith(a) for a in args)
    return not (args and args[0] in free or any(a in free for a in args if a.startswith("--")))


def command(name: str, args: list) -> tuple:
    folder, entry, _does, _free = TOOLS[name]
    env = dict(os.environ)
    if entry.endswith(".js"):
        return ["node", str(folder / entry), *args], env
    if entry.endswith(".exe"):
        return [str(folder / entry), *args], env
    if entry.endswith(".py"):  # only the studio's own Python has its connector library
        return [str(CREATIVE_PYTHON), str(folder / entry), *args], env
    # pythonw is the window's Python and has nowhere to print
    python, paths = sys.executable.replace("pythonw.exe", "python.exe"), [str(folder)]
    if name in SPEECH_TOOLS or name in ("draft-stills", "bridges"):
        paths.append(str(SPEECH))
    own = SPEECH / ".venv" / "Scripts" / "python.exe"  # has the speech library, but not the Word one that export needs
    speech = name in SPEECH_TOOLS and args[:1] != ["export"] or name == "bridges" and "lyric-timer" in args
    if speech and own.is_file():
        python = str(own)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    if name == "song-package":  # it starts Lyric Timer itself, on the Python that has the speech library
        env["LYRIC_TIMER_PATH"] = os.pathsep.join((str(ROOT / "lyric-timer"), str(SPEECH)))
        env.setdefault("SONG_CATCHER", str(TOOLS["song-catcher"][0]))
        if own.is_file():
            env["LYRIC_TIMER_PYTHON"] = str(own)
    if name.startswith("lipsync") and RHUBARB.is_file():
        env.setdefault("LSS_RHUBARB", str(RHUBARB))
    if name in ("plaud", "archive-index") and not any(a.startswith("--conf") for a in args):
        args = ["--config", str(folder / "config.toml"), *args]  # they look for it in the working folder
    return [python, "-m", entry, *args], env


def checks() -> dict:
    """The small checking programs, newest version of each: P12 -> (its script, its name)."""
    found = {}
    for folder in SURGE.glob("PROGRAM P*") if SURGE.is_dir() else ():
        number = re.match(r"PROGRAM (P\d+|PACKAGER-01) - ", folder.name)
        scripts = [p for p in folder.glob("*.py") if not re.match(r"(test|make|mutation|sample|crosscheck|synthetic)_", p.name)]
        if number and folder.is_dir():
            version = re.search(r"\bv(\d+(?:\.\d+)*)", folder.name)
            rank = [int(n) for n in version[1].split(".")] if version else [1]
            if number[1] not in found or rank > found[number[1]][0]:
                found[number[1]] = (rank, scripts[0] if len(scripts) == 1 else None, folder.name.split(" - ")[1])
    return {n: found[n][1:] for n in sorted(found) if found[n][1] is not None}


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    name, args = argv[0], argv[1:]
    if name == "list":
        rows = [{"tool": n, "does": t[2], "can_spend": t[3] is not None, "folder": str(t[0]),
                 "found": t[0] is None or (t[0] / t[1]).exists() or (t[0] / (t[1].replace(".", "/") + ".py")).exists()}
                for n, t in TOOLS.items()]
        print(json.dumps(rows, indent=2) if "--json" in args else "\n".join(
            f"{r['tool']:21}{r['does']}{' (some commands cost money)' if r['can_spend'] else ''}"
            f"{'' if r['found'] else ' NOT FOUND: ' + r['folder']}" for r in rows))
        return 0
    if name == "window":
        from .suite_window import run
        return run()
    if name == "check":
        known = checks()
        if not args:
            print("\n".join(f"{n:13}{row[1]}" for n, row in known.items()) or f"None found in {SURGE}")
            return 0
        number = args[0].split(" ")[0].upper()  # the window sends "P12 Listening ZIP Check"
        if number not in known:
            print(f"No check is called {args[0]}. See: py -m pipeline_bridges.suite check", file=sys.stderr)
            return 2
        return subprocess.run([sys.executable, "-B", str(known[number][0]), *args[1:]], env=dict(os.environ)).returncode
    if name not in TOOLS:
        print(f"No tool is called {name}. See: py -m pipeline_bridges.suite list", file=sys.stderr)
        return 2
    approved = args[:1] == [YES]
    if approved:
        args = args[1:]
    if spends(name, args) and not approved:
        print(f"STOPPED: this {name} command can spend money. Nothing was started. Look at its --help or preview, "
              f"and use {YES} only when Jason has approved this exact run.", file=sys.stderr)
        return 3
    if TOOLS[name][1].startswith("https:"):
        print(TOOLS[name][1])
        return 0 if args == ["--address"] or webbrowser.open(TOOLS[name][1]) else 1
    argv, env = command(name, args)
    return subprocess.run(argv, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
