"""The one launcher: money needs Jason's yes, and each tool gets its own setup. Nothing real is started."""
import os
import json
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline_bridges import suite


@pytest.fixture
def started(monkeypatch):
    calls = []
    monkeypatch.setattr(suite.subprocess, "run", lambda argv, env: calls.append((argv, env)) or type("R", (), {"returncode": 7}))
    return calls


@pytest.mark.parametrize("line", [
    "shotlist make song.txt", "shotlist make check", "shotlist", "draft-stills --shotlist a --output b --run",
    "draft-stills --shotlist a --output b --ru", "animator direction --brief a --output b --run", "plaud",
    "bridges run --tool shotlist --job a --run --approve-spend",
    "plaud --retry-failed", "pitch-kit build", "archive-index", "manuscript-review smoke", "manuscript-review watch"])
def test_a_paid_command_waits_for_jason(started, line):
    assert suite.main(line.split()) == 3 and not started
    name, *rest = line.split()
    assert suite.main([name, suite.YES, *rest]) == 7
    assert suite.YES not in started[0][0]


@pytest.mark.parametrize("line", [
    "shotlist make song.txt --dry-run", "shotlist check a.json", "shotlist make --help", "draft-stills --shotlist a --output b",
    "plaud --dry-run", "pitch-kit render", "manuscript-review status", "qc scan --folder a", "recordings add --db a --audio b --run"])
def test_free_commands_start_and_pass_the_exit_code_back(started, line):
    assert suite.main(line.split()) == 7
    assert started[0][0][-len(line.split()) + 1:] == line.split()[1:]


def test_speech_tools_get_the_shared_transcriber(started):
    suite.main(["recordings", "stats"])
    suite.main(["draft-stills"])
    suite.main(["qc", "scan"])
    assert [str(suite.SPEECH) in env["PYTHONPATH"] for _argv, env in started] == [True, True, False]


def test_a_word_export_uses_the_python_that_can_write_word_files(started):
    suite.main(["recordings", "export", "--fmt", "docx"])
    assert started[0][0][0] == suite.sys.executable


def test_the_list_is_readable_by_a_program(capsys):
    assert suite.main(["list", "--json"]) == 0
    assert {r["tool"] for r in json.loads(capsys.readouterr().out)} == set(suite.TOOLS)
    assert suite.main(["nothing"]) == 2


def test_the_chain_runs_its_lyric_step_with_the_speech_python(started):
    if not (suite.SPEECH / ".venv" / "Scripts" / "python.exe").is_file():
        pytest.skip("the transcriber's own Python is not on this computer")
    suite.main(["bridges", "run", "--tool", "lyric-timer", "--job", "a"])
    suite.main(["bridges", "run", "--tool", "shotlist", "--job", "a"])
    assert ".venv" in started[0][0][0] and started[1][0][0] == suite.sys.executable


def test_the_song_chain_and_the_launcher_use_the_same_folders():
    from pipeline_bridges.job import DEFAULT_TOOL_PATHS

    for key, tool in (("shotlist_maker", "shotlist"), ("lyric_timer", "lyric-timer"), ("draft_stills", "draft-stills"),
                      ("offline_music_animator", "animator"), ("lip_sync_studio", "lipsync")):
        assert Path(DEFAULT_TOOL_PATHS[key]).name == suite.TOOLS[tool][0].name


def test_it_starts_from_any_folder(tmp_path):
    start = Path(suite.__file__).resolve().parents[1] / "tools.py"
    r = subprocess.run([sys.executable, str(start), "list", "--json"], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert {row["tool"] for row in json.loads(r.stdout)} == set(suite.TOOLS)


def test_song_catcher_is_free_and_runs_its_own_file(started):
    assert suite.main(["song-catcher", "song.wav", "out", "--band"]) == 7
    assert started[-1][0][0] == "node" and Path(started[-1][0][1]).name == "listen.js"


def test_the_song_package_finds_lyric_timer_on_its_own_python():
    """It starts Lyric Timer itself, which needs the speech program's folder. Claude (claude-opus-5-6), 2027-01-01."""
    argv, env = suite.command("song-package", ["make"])
    assert argv[1:] == ["-m", "song_package", "make"]
    assert env["LYRIC_TIMER_PATH"].split(os.pathsep) == [str(suite.TOOLS["lyric-timer"][0]), str(suite.SPEECH)]
    assert env["SONG_CATCHER"]
