"""Synthetic item 4(d) cutter tests. Signed: Vibe Computer Code; no real song/API/render."""

from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from conftest import _tool_paths, shotlist_payload
from pipeline_bridges.job import JobStore, create_job, path_entry
from pipeline_bridges.lipsync import DEFAULT_FFMPEG, _shot_config, execute_cut, plan_cut
from pipeline_bridges.paths import sha256


def write_wav(path: Path, seconds: float, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\0\0" * int(rate * seconds))


@pytest.fixture
def cut_song(tmp_path: Path) -> dict:
    folder = tmp_path / "Synthetic Cut Song"
    folder.mkdir()
    audio = folder / "song.wav"
    vocal = folder / "vocal.wav"
    write_wav(audio, 20)
    write_wav(vocal, 20)
    lyrics = folder / "lyrics.txt"
    lyrics.write_text("First line\nSecond line\nThird line\nOutro music\n", encoding="utf-8")
    shotlist = folder / "shotlist.json"
    shotlist.write_text(json.dumps(shotlist_payload()), encoding="utf-8")
    lrc = folder / "song.lrc"
    lrc.write_text(
        "[00:00.00]First line\n[00:10.00]Second line\n"
        "[00:15.00]Third line\n[00:19.00]Outro music\n",
        encoding="utf-8",
    )
    job = folder / "job.json"
    create_job(
        job_path=job, song_folder=folder, song_title="Synthetic Cut Song",
        audio=audio, vocal_stem=vocal, lyrics=lyrics, shotlist=shotlist, lrc=lrc,
        duration_seconds=20, tool_paths=_tool_paths(tmp_path),
    )
    store = JobStore(job)
    store.set_timing(duration_seconds=20, last_line_end_seconds=20, jason_review_note="Synthetic full-song timing review")
    face = folder / "face.png"
    face.write_bytes(b"synthetic png; native image decode is not claimed")
    store.set_face(2, face, character="Singer")
    mouths = folder / "mouths"
    mouths.mkdir()
    for shape in "ABCDEFGHX":
        (mouths / f"{shape}.png").write_bytes(f"synthetic mouth {shape}".encode())
    store.set_mouth(2, 100, 120, mouths, character="Singer")
    store.set_lipsync_dir(folder / "lipsync")
    ffprobe = DEFAULT_FFMPEG.with_name("ffprobe.exe")
    store.update("fixture", "runtimes", lambda data: data["runtimes"].update({
        "ffmpeg": str(DEFAULT_FFMPEG), "ffprobe": str(ffprobe),
    }))
    return {
        "folder": folder, "audio": audio, "vocal": vocal, "lyrics": lyrics,
        "shotlist": shotlist, "lrc": lrc, "job": job, "store": store,
        "root": folder / "lipsync", "queue": folder / "lipsync" / "queue.json",
        "result": folder / "lipsync" / "result-manifest.json",
    }


def test_plan_cut_is_read_only_and_labels_derived_ends(cut_song):
    store = cut_song["store"]
    before = store.load()["revision"]
    plan = plan_cut(store.load())
    assert plan["mode"] == "plan" and plan["writes"] is False
    assert [entry["local_end"] for entry in plan["entries"]] == [5.0, 4.0, 1.0]
    assert [entry["end_basis"] for entry in plan["entries"]] == [
        "NEXT_LRC_START", "NEXT_LRC_START", "EXPLICIT_FINAL_END",
    ]
    assert len(plan["unassigned"]) == 1
    assert plan["unassigned"][0]["reason"] == "NO_LIP_SYNC_SHOT_CONTAINS_START"
    assert plan["source_durations"] == {"audio": 20.0, "vocal_stem": 20.0}
    assert store.load()["revision"] == before
    assert not cut_song["root"].exists()


def test_short_vocal_source_is_refused_instead_of_padding(cut_song):
    write_wav(cut_song["vocal"], 10)
    entry = path_entry(cut_song["vocal"])
    cut_song["store"].update("fixture", "short-vocal", lambda data: data["inputs"].update({"vocal_stem": entry}))
    with pytest.raises(ValueError, match="exceeds source duration"):
        plan_cut(cut_song["store"].load())
    assert not cut_song["root"].exists()


def test_subframe_line_is_refused(cut_song):
    cut_song["lrc"].write_text(
        "[00:00.00]First line\n[00:10.00]Second line\n[00:19.999]Tiny final line\n",
        encoding="utf-8",
    )
    entry = {**path_entry(cut_song["lrc"]), "report": None, "doubtful_lines": []}
    cut_song["store"].update("fixture", "subframe-lrc", lambda data: data["inputs"].update({"lrc": entry}))
    cut_song["store"].set_timing(
        duration_seconds=20, last_line_end_seconds=20,
        jason_review_note="Synthetic subframe regression review",
    )
    with pytest.raises(ValueError, match="zero native video frames"):
        plan_cut(cut_song["store"].load())
    assert not cut_song["root"].exists()


@pytest.mark.skipif(not DEFAULT_FFMPEG.is_file(), reason="approved local FFmpeg is unavailable")
def test_execute_cut_writes_exact_wavs_queue_and_job_state_then_refuses_overwrite(cut_song):
    store = cut_song["store"]
    result = execute_cut(store)
    assert result["status"] == "queued" and result["local_only"] is True and result["api_calls"] == 0
    assert cut_song["queue"].is_file() and not cut_song["result"].exists()
    queue = json.loads(cut_song["queue"].read_text(encoding="utf-8"))
    assert queue["schema"] == "aaa-lipsync-queue-v1"
    assert queue["signed_by"] == "Vibe Computer Code"
    assert len(queue["entries"]) == 3
    for entry in queue["entries"]:
        folder = cut_song["root"] / entry["folder"]
        assert len(entry["files"]) == 14
        assert (folder / "lyrics.txt").read_text(encoding="utf-8") == entry["text"] + "\n"
        config = json.loads((folder / "shot.json").read_text(encoding="utf-8"))
        assert config == _shot_config({**entry, "mouth": {"x": 100, "y": 120, "scale": 1.0, "anchor": "center"}})
        for role in ("song.wav", "vocal.wav"):
            with wave.open(str(folder / role), "rb") as handle:
                assert handle.getnchannels() == 2
                assert handle.getsampwidth() == 2
                assert handle.getframerate() == 48000
                assert handle.getnframes() == round(entry["local_end"] * 48000)
        for row in entry["files"]:
            assert sha256(cut_song["root"] / row["path"]) == row["sha256"]
    data = store.load()
    assert data["tools"]["lip-sync-cutter"]["status"] == "queued"
    assert data["shots"][1]["status"] == "lipsync_queued"
    assert len(data["shots"][1]["clips"]) == 3
    before_bytes = cut_song["queue"].read_bytes()
    before_revision = data["revision"]
    with pytest.raises(ValueError, match="preflight failed"):
        execute_cut(store)
    assert cut_song["queue"].read_bytes() == before_bytes
    assert store.load()["revision"] == before_revision


def test_cut_failure_is_recorded_and_partial_output_is_preserved(cut_song, monkeypatch):
    def fail_cut(*args, **kwargs):
        raise RuntimeError("synthetic cutter interruption")

    monkeypatch.setattr("pipeline_bridges.lipsync._cut_wav", fail_cut)
    with pytest.raises(RuntimeError, match="synthetic cutter interruption"):
        execute_cut(cut_song["store"])
    assert cut_song["root"].is_dir()
    assert not cut_song["queue"].exists()
    data = cut_song["store"].load()
    state = data["tools"]["lip-sync-cutter"]
    assert state["status"] == "failed"
    assert state["details"]["partial_output_preserved"] is True
    assert state["details"]["output_may_exist"] is True
    assert not any(
        isinstance(tool, dict) and tool.get("status") == "running"
        for tool in data["tools"].values()
    )


def test_invalid_wav_readback_is_recorded_not_left_running(cut_song, monkeypatch):
    def invalid_output(job, destination, arguments, suffix, validate=None):
        temp = destination.parent / ".invalid-readback.wav"
        temp.write_bytes(b"not a WAV")
        validate(temp)

    monkeypatch.setattr("pipeline_bridges.lipsync._run_ffmpeg", invalid_output)
    with pytest.raises(ValueError, match="read-back failed"):
        execute_cut(cut_song["store"])
    data = cut_song["store"].load()
    state = data["tools"]["lip-sync-cutter"]
    assert state["status"] == "failed"
    assert "read-back failed" in state["details"]["error"]
    assert not cut_song["queue"].exists()


# Signed: Vibe Computer Code.
