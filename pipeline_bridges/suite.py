"""One command for every editing and utility tool on Jason's PC, so any AI starts them the same way.

    py -m pipeline_bridges.suite list [--json]
    py -m pipeline_bridges.suite <tool> [the tool's own arguments]

It finds the tool, gives it the right Python and the shared transcriber, and passes back its output and exit code.
A command that can spend money is refused unless --jason-said-yes comes right after the tool's name: only for a run
Jason has approved himself. Your own folder stays the working folder. Claude Code PC seat (claude-opus-5-6).
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HOME = Path(r"C:\Users\jason")
ROOT = Path(os.environ.get("AAA_TOOLS_ROOT") or HOME / "api-programs")
SPEECH = ROOT / "local-tape-transcriber"
YES = "--jason-said-yes"

# name: (folder, module or script, what it does, which arguments keep a paid tool free)
# None = never paid. A set = free only when the first word, or a -- option, is in it. A "--word" = paid only with that option.
TOOLS = {
    "shotlist": (ROOT / "shotlist-maker", "shotlist_maker", "lyrics to a timed shot list",
                 {"check", "export", "usage", "--dry-run"}),
    "lyric-timer": (ROOT / "lyric-timer", "lyric_timer", "song and lyrics to timed lyrics", None),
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
    "plaud": (ROOT / "plaud-sorter", "plaud_sorter", "Plaud recordings into book folders",
              {"--dry-run", "--show-books", "--usage", "--apply-review"}),
    "pitch-kit": (ROOT / "sync-pitch-kit", "pitchkit", "draft licensing one-sheets", {"render", "usage", "--dry-run"}),
    "archive-index": (ROOT / "archive-indexer", "archive_indexer", "catalog of old papers",
                      {"--dry-run", "--usage", "--check"}),
    "manuscript-review": (ROOT / "manuscript-review-bot", "manuscript_review_bot", "whole-manuscript reviews",
                          {"init", "status", "usage", "--dry-run"}),
    "health": (HOME / "CodeTests" / "health-page", "health_page", "an Apple Health export to one page, on this PC only", None),
}
SPEECH_TOOLS = {"lyric-timer", "transcribe", "recordings"}  # draft-stills and bridges only borrow from it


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
    python, paths = sys.executable, [str(folder)]
    if name in SPEECH_TOOLS or name in ("draft-stills", "bridges"):
        paths.append(str(SPEECH))
    own = SPEECH / ".venv" / "Scripts" / "python.exe"  # has the speech library, but not the Word one that export needs
    speech = name in SPEECH_TOOLS and args[:1] != ["export"] or name == "bridges" and "lyric-timer" in args
    if speech and own.is_file():
        python = str(own)
    env["PYTHONPATH"] = os.pathsep.join(paths)
    return [python, "-m", entry, *args], env


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    name, args = argv[0], argv[1:]
    if name == "list":
        rows = [{"tool": n, "does": t[2], "can_spend": t[3] is not None, "folder": str(t[0]),
                 "found": (t[0] / t[1]).exists() or (t[0] / (t[1].replace(".", "/") + ".py")).exists()}
                for n, t in TOOLS.items()]
        print(json.dumps(rows, indent=2) if "--json" in args else "\n".join(
            f"{r['tool']:18}{r['does']}{' (some commands cost money)' if r['can_spend'] else ''}"
            f"{'' if r['found'] else ' NOT FOUND: ' + r['folder']}" for r in rows))
        return 0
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
    argv, env = command(name, args)
    return subprocess.run(argv, env=env).returncode


if __name__ == "__main__":
    raise SystemExit(main())
