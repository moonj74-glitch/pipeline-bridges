"""End-to-end CLI tests with synthetic files and no tool process. Signed: Vibe Computer Code."""

from __future__ import annotations

import json

from conftest import _tool_paths
from pipeline_bridges.cli import main
from pipeline_bridges.job import JobStore


def invoke(capsys, arguments):
    code = main(arguments)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_init_set_output_plan_and_show(tmp_path, capsys):
    folder = tmp_path / "CLI Song"
    folder.mkdir()
    audio = folder / "song.wav"
    audio.write_bytes(b"synthetic")
    lyrics = folder / "lyrics.txt"
    lyrics.write_text("Synthetic line\n", encoding="utf-8")
    job = folder / "job.json"

    code, out, err = invoke(capsys, [
        "job", "init", "--job", str(job), "--song-folder", str(folder),
        "--audio", str(audio), "--lyrics", str(lyrics), "--song-title", "CLI Song",
    ])
    assert code == 0, err
    assert json.loads(out)["manifest_type"] == "aaa-song-pipeline"
    JobStore(job).update(
        "fixture", "synthetic-tool-paths",
        lambda data: data["tool_paths"].update(_tool_paths(tmp_path)),
    )

    code, out, err = invoke(capsys, [
        "job", "set-output", "--job", str(job), "--key", "lrc", "--path", str(folder / "new.lrc"),
    ])
    assert code == 0, err

    code, out, err = invoke(capsys, [
        "job", "set-output", "--job", str(job), "--key", "shotlist_dir",
        "--path", str(folder / "explicit-file-output"), "--no-folder",
    ])
    assert code == 0, err
    assert JobStore(job).load()["outputs"]["shotlist_dir"].endswith("explicit-file-output")

    code, out, err = invoke(capsys, ["run", "--tool", "lyric-timer", "--job", str(job)])
    assert code == 0, err
    plan = json.loads(out)
    assert plan["mode"] == "plan" and plan["writes"] is False
    assert "--run" not in plan["command"]["argv"]

    code, out, err = invoke(capsys, ["job", "show", "--job", str(job)])
    assert code == 0, err
    shown = json.loads(out)
    assert shown["outputs"]["lrc"].endswith("new.lrc")
    assert shown["signed_by"] == "Vibe Computer Code"
