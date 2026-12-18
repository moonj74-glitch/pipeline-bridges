"""Preflight tests with synthetic WAV/art/LRC and fake paid processes.

Signed: Vibe Computer Code. No real song, API, render, or spend.
"""

from __future__ import annotations

import json
import subprocess
import wave
from pathlib import Path

import pytest

from conftest import _tool_paths, shotlist_payload
from pipeline_bridges.adapters import ProcessResult, ToolOptions, execute_tool
from pipeline_bridges.cli import main
from pipeline_bridges.job import JobStore, create_job, path_entry
from pipeline_bridges.preflight import preflight_job, probe_duration


def write_wav(path: Path, seconds: float = 20.0, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\0\0" * int(rate * seconds))


@pytest.fixture
def valid_song(tmp_path: Path) -> dict:
    folder = tmp_path / "Valid Song"
    folder.mkdir()
    audio = folder / "song.wav"
    vocal = folder / "vocal.wav"
    write_wav(audio)
    write_wav(vocal)
    lyrics = folder / "lyrics.txt"
    lyrics.write_text("First line\nSecond line\n", encoding="utf-8")
    shotlist = folder / "shotlist.json"
    shotlist.write_text(json.dumps(shotlist_payload()), encoding="utf-8")
    lrc = folder / "song.lrc"
    lrc.write_text("[00:00.00]First line\n[00:10.00]Second line\n[00:19.00]Outro music\n", encoding="utf-8")
    job = folder / "job.json"
    create_job(
        job_path=job, song_folder=folder, song_title=None,
        audio=audio, vocal_stem=vocal, lyrics=lyrics, shotlist=shotlist, lrc=lrc,
        duration_seconds=20, tool_paths=_tool_paths(tmp_path),
    )
    store = JobStore(job)
    store.set_timing(duration_seconds=20, last_line_end_seconds=20, jason_review_note="Synthetic full-song timing review")
    face = folder / "face.png"
    face.write_bytes(b"synthetic face")
    store.set_face(2, face, character="Singer")
    mouths = folder / "mouths"
    mouths.mkdir()
    for shape in "ABCDEFGHX":
        (mouths / f"{shape}.png").write_bytes(b"synthetic mouth")
    store.set_mouth(2, 100, 120, mouths, character="Singer")
    for key, name in (
        ("stills_dir", "stills"), ("shotlist_dir", "shotlists"),
        ("animation_timeline", "timeline.json"), ("lipsync_dir", "lipsync"),
        ("lipsync_queue", "queue.json"), ("lipsync_result", "queue-result.json"),
        ("animator_manifest", "animator.json"), ("render", "render.mp4"),
    ):
        store.set_output(key, folder / name)
    (folder / "animator.json").write_text("{}", encoding="utf-8")
    return {"folder": folder, "audio": audio, "vocal": vocal, "lyrics": lyrics, "shotlist": shotlist, "lrc": lrc, "job": job, "store": store}


def rewrite_shotlist(song: dict, mutate) -> None:
    payload = json.loads(song["shotlist"].read_text(encoding="utf-8"))
    mutate(payload)
    song["shotlist"].write_text(json.dumps(payload), encoding="utf-8")
    entry = path_entry(song["shotlist"])
    song["store"].update("fixture", "rewrite-shotlist", lambda data: data["inputs"].update({"shotlist": entry}))


def rewrite_lrc(song: dict, text: str) -> None:
    song["lrc"].write_text(text, encoding="utf-8")
    entry = {**path_entry(song["lrc"]), "report": None, "doubtful_lines": []}

    def mutate(data):
        data["inputs"]["lrc"] = entry
        data["timing"].update({
            "reviewed": False, "reviewed_by": None, "reviewed_at": None,
            "review_note": None, "reviewed_lrc_sha256": None,
        })

    song["store"].update("fixture", "rewrite-lrc", mutate)


def test_valid_stills_and_lipsync_preflights_pass(valid_song):
    stills = preflight_job(valid_song["store"].load(), "stills")
    assert stills["ok"], stills["errors"]
    assert stills["checks"]["shot_numbers_unique"]["ok"]
    assert stills["checks"]["shot_content"]["ok"]
    assert stills["checks"]["lrc_coverage"]["ok"]
    assert stills["estimates"]["draft_stills_usd"] is None
    assert stills["estimates"]["draft_stills_image_prompts"] == 1

    lipsync = preflight_job(valid_song["store"].load(), "lipsync")
    assert lipsync["ok"], lipsync["errors"]
    assert lipsync["checks"]["lipsync_assets"]["ok"]


def test_duplicate_shot_numbers_fail(valid_song):
    def duplicate(payload):
        payload["shot_list"]["sections"][0]["shots"][1]["shot"] = 1

    rewrite_shotlist(valid_song, duplicate)
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("Duplicate shot numbers" in error for error in report["errors"])


def test_missing_prompt_and_face_reference_fail(valid_song):
    rewrite_shotlist(valid_song, lambda payload: payload["shot_list"]["sections"][0]["shots"][0].update({"image_prompt": ""}))

    def remove_face(data):
        data["characters"] = {}
        data["shots"][1]["character"] = None
        data["shots"][1]["face_reference"] = None

    valid_song["store"].update("fixture", "remove-face", remove_face)
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("image_prompt" in error for error in report["errors"])
    assert any("face reference" in error for error in report["errors"])


def test_case_variant_kind_is_rejected_before_tool_mismatch(valid_song):
    def variant(payload):
        payload["shot_list"]["sections"][0]["shots"][1].update({
            "kind": "Lip_Sync", "image_prompt": "The actual tool would enumerate this variant",
        })

    rewrite_shotlist(valid_song, variant)
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("unknown kind" in error for error in report["errors"])


def test_lrc_order_and_explicit_review_are_enforced(valid_song):
    rewrite_lrc(valid_song, "[00:10.00]Second line\n[00:00.00]First line\n")
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("backwards" in error for error in report["errors"])
    assert any("explicit timing review" in error for error in report["errors"])


def test_lrc_coverage_start_end_and_duration_mismatch_fail(valid_song):
    rewrite_lrc(valid_song, "[00:01.00]First line\n[00:10.00]Second line\n")
    valid_song["store"].set_timing(duration_seconds=19, last_line_end_seconds=18)
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("does not match audio duration" in error for error in report["errors"])
    assert any("coverage starts" in error for error in report["errors"])
    assert any("coverage ends" in error for error in report["errors"])


def test_existing_output_is_refused_without_touching_it(valid_song):
    stills = valid_song["folder"] / "stills"
    stills.mkdir()
    marker = stills / "original.txt"
    marker.write_text("preserve", encoding="utf-8")
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("already exists" in error for error in report["errors"])
    assert marker.read_text(encoding="utf-8") == "preserve"


def test_initial_shotlist_stage_defers_only_shot_content(valid_song):
    def clear_shots(data):
        data["inputs"]["shotlist"] = None
        data["shots"] = []

    valid_song["store"].update("fixture", "clear-shots", clear_shots)
    report = preflight_job(valid_song["store"].load(), "shotlist")
    assert report["ok"], report["errors"]
    assert report["checks"]["shots_present"]["details"]["deferred"] is True
    assert any("UNVERIFIED until post-generation validation" in item for item in report["unverified"])


def test_timeline_requires_a_stills_merge_input(valid_song):
    report = preflight_job(valid_song["store"].load(), "timeline")
    assert not report["ok"]
    assert any("run-manifest or preview plan" in error for error in report["errors"])


def test_standalone_timeline_preflight_allows_readonly_reinspection(valid_song, capsys):
    valid_song["store"].update(
        "fixture", "preview-input",
        lambda data: data["tools"].update({"draft-stills": {"preview_plan": [{"shot": 1}]}}),
    )
    (valid_song["folder"] / "timeline.json").write_text("{}", encoding="utf-8")
    assert main(["preflight", "--job", str(valid_song["job"]), "--stage", "timeline"]) == 0
    report = json.loads(capsys.readouterr().out)["report"]
    assert report["ok"], report["errors"]
    assert report["checks"]["output_animation_timeline"]["details"]["mode"] == "either"


def test_animator_stage_checks_existing_inputs_and_new_render(valid_song):
    (valid_song["folder"] / "timeline.json").write_text("{}", encoding="utf-8")
    report = preflight_job(valid_song["store"].load(), "animator")
    assert report["ok"], report["errors"]
    assert report["checks"]["output_render"]["details"]["mode"] == "new"
    assert "runtime-unverified" in report["checks"]["output_render"]["details"]["runtime_guarantee"]


def test_preflight_cli_output_is_exclusive_and_record_updates_job(valid_song, capsys):
    output = valid_song["folder"] / "preflight.json"
    arguments = ["preflight", "--job", str(valid_song["job"]), "--stage", "stills", "--output", str(output)]
    assert main(arguments) == 0
    capsys.readouterr()
    original = output.read_bytes()
    assert json.loads(original)["signed_by"] == "Vibe Computer Code"
    assert main(arguments) == 2
    capsys.readouterr()
    assert output.read_bytes() == original

    assert main(["preflight", "--job", str(valid_song["job"]), "--stage", "stills", "--record"]) == 0
    capsys.readouterr()
    data = valid_song["store"].load()
    assert data["tools"]["preflight"]["status"] == "ok"


def test_paid_adapter_runs_preflight_before_fake_process(valid_song, monkeypatch):
    calls = []

    def fake_preflight(job, stage):
        calls.append(stage)
        return {"ok": True, "errors": [], "checks": {}}

    monkeypatch.setattr("pipeline_bridges.preflight.preflight_job", fake_preflight)
    stills = valid_song["folder"] / "stills"

    class Runner:
        def __init__(self):
            self.commands = []

        def run(self, command):
            self.commands.append(command)
            stills.mkdir()
            manifest = {
                "generated": "2026-12-18T00:00:00Z", "model": "gpt-image-2", "mode": "run",
                "saved": [1], "skipped_existing": [], "failed": [], "output": str(stills),
            }
            (stills / "run-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            return ProcessResult(0, json.dumps(manifest), "")

    runner = Runner()
    result = execute_tool(
        "draft-stills", valid_song["job"],
        ToolOptions(run=True, approve_spend=True, spend_ceiling_usd=0.30, only=[1], estimate_per_image_usd=0.25), runner=runner,
    )
    assert result["status"] == "ok"
    assert calls == ["stills"]
    assert len(runner.commands) == 1
    data = valid_song["store"].load()
    assert data["tools"]["draft-stills"]["status"] == "ok"
    assert data["inputs"]["stills_manifest"]["only"] == [1]
    assert data["inputs"]["stills_manifest"]["shotlist_sha256"] == data["inputs"]["shotlist"]["sha256"]
    assert data["shots"][0]["status"] == "candidate"
    started = next(row for row in data["history"] if row["action"] == "run-started")
    assert started["details"]["preflight"]["ok"] is True


def test_spend_stage_combines_only_the_two_paid_gates(valid_song):
    report = preflight_job(valid_song["store"].load(), "spend")
    assert report["ok"], report["errors"]
    assert report["checks"]["input_lyrics"]["ok"]
    assert report["checks"]["output_shotlist_dir"]["details"]["mode"] == "either"
    assert report["checks"]["output_stills_dir"]["details"]["mode"] == "new"
    assert "output_lipsync_queue" not in report["checks"]


def test_lipsync_cut_and_run_have_distinct_output_policies(valid_song):
    folder = valid_song["folder"]
    (folder / "lipsync").mkdir()
    (folder / "queue.json").write_text("{}", encoding="utf-8")
    running = preflight_job(valid_song["store"].load(), "lipsync-run")
    assert running["ok"], running["errors"]
    assert running["checks"]["output_lipsync_queue"]["details"]["mode"] == "existing"
    assert running["checks"]["output_lipsync_result"]["details"]["mode"] == "new"
    cutting = preflight_job(valid_song["store"].load(), "lipsync")
    assert not cutting["ok"]  # the same existing queue is correctly refused as a cutter output


def test_non_frontal_description_is_held_for_local_lipsync(valid_song):
    def profile(payload):
        payload["shot_list"]["sections"][0]["shots"][1]["description"] = "Singer in 3/4 profile view"

    rewrite_shotlist(valid_song, profile)
    stills = preflight_job(valid_song["store"].load(), "stills")
    assert stills["ok"], stills["errors"]  # draft-stills skips lip-sync shots; route remains visible
    assert stills["routes"][0]["route"] == "KLING_REVIEW_REQUIRED"
    lipsync = preflight_job(valid_song["store"].load(), "lipsync")
    assert not lipsync["ok"]
    assert any("NON_FRONTAL_KEYWORD" in error for error in lipsync["errors"])


def test_unknown_framing_defaults_to_hold_and_explicit_route_can_add_hold(valid_song):
    def unknown(payload):
        payload["shot_list"]["sections"][0]["shots"][1]["framing"] = "mystery angle"

    rewrite_shotlist(valid_song, unknown)
    report = preflight_job(valid_song["store"].load(), "lipsync")
    assert not report["ok"]
    assert report["routes"][0]["reason"] == "UNKNOWN_FRAMING_DEFAULT_HOLD"

    def explicit_hold(payload):
        payload["shot_list"]["sections"][0]["shots"][1]["framing"] = "front"
        payload["shot_list"]["sections"][0]["shots"][1]["lip_sync_route"] = "KLING_HOLD"

    rewrite_shotlist(valid_song, explicit_hold)
    report = preflight_job(valid_song["store"].load(), "lipsync-run")
    assert not report["ok"]  # queue is also absent; the explicit hold must independently appear
    assert report["routes"][0]["reason"] == "EXPLICIT_HOLD"
    assert any("EXPLICIT_HOLD" in error for error in report["errors"])


def test_file_change_without_hash_repin_fails_closed(valid_song):
    payload = json.loads(valid_song["shotlist"].read_text(encoding="utf-8"))
    payload["shot_list"]["sections"][0]["shots"][0]["image_prompt"] = "Changed without re-pin"
    valid_song["shotlist"].write_text(json.dumps(payload), encoding="utf-8")
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("Shotlist changed" in error for error in report["errors"])


def test_missing_input_hashes_fail_closed(valid_song):
    def remove_hashes(data):
        data["inputs"]["shotlist"].pop("sha256", None)
        data["inputs"]["lrc"].pop("sha256", None)

    valid_song["store"].update("fixture", "remove-hashes", remove_hashes)
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert sum("hash is missing" in error for error in report["errors"]) == 2


def test_repinned_lrc_with_stale_review_hash_is_not_approved(valid_song):
    valid_song["lrc"].write_text("[00:00.00]Changed line\n[00:10.00]Second line\n[00:19.00]Outro music\n", encoding="utf-8")
    entry = {**path_entry(valid_song["lrc"]), "report": None, "doubtful_lines": []}
    valid_song["store"].update("fixture", "repin-only", lambda data: data["inputs"].update({"lrc": entry}))
    data = valid_song["store"].load()
    assert data["timing"]["reviewed"] is True
    assert data["timing"]["reviewed_lrc_sha256"] != entry["sha256"]
    report = preflight_job(data, "stills")
    assert not report["ok"]
    assert any("explicit timing review" in error for error in report["errors"])


def test_current_shotlist_file_does_not_fall_back_to_embedded_prompt(valid_song):
    def remove_prompt(payload):
        payload["shot_list"]["sections"][0]["shots"][0].pop("image_prompt")

    rewrite_shotlist(valid_song, remove_prompt)
    assert valid_song["store"].load()["shots"][0]["image_prompt"]  # stale embedded value still exists
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert any("no image_prompt" in error for error in report["errors"])


def test_absent_last_line_end_remains_do_not_know(valid_song):
    valid_song["store"].update(
        "fixture", "clear-last-end",
        lambda data: data["timing"].update({"last_line_end_seconds": None}),
    )
    report = preflight_job(valid_song["store"].load(), "stills")
    assert report["ok"], report["errors"]  # hash-bound self-attested review, not instrument proof
    assert report["timing"]["recorded_last_end_seconds"] is None
    assert "NOT_MEASURED" in report["timing"]["end_basis"]
    assert "NOT_PROOF" in report["timing"]["full_coverage"]
    assert any("tail coverage are DO NOT KNOW" in item for item in report["unverified"])


def test_invalid_last_line_end_returns_failed_report_instead_of_crashing(valid_song):
    data = valid_song["store"].load()
    data["timing"]["last_line_end_seconds"] = "not-a-number"
    report = preflight_job(data, "stills")
    assert not report["ok"]
    assert any("last_line_end_seconds is invalid" in error for error in report["errors"])
    assert any("timing.last_line_end_seconds" in error for error in report["errors"])


def test_ffprobe_json_branch_and_start_time_guard(valid_song, monkeypatch):
    audio = valid_song["folder"] / "song.mp3"
    audio.write_bytes(b"synthetic compressed audio")

    def fake_run(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps({
            "format": {"duration": "12.5"},
            "streams": [{"codec_type": "audio", "duration": "12.5", "start_time": "0.0"}],
        }), stderr="")

    monkeypatch.setattr("pipeline_bridges.preflight.subprocess.run", fake_run)
    assert probe_duration(audio, valid_song["store"].load()) == 12.5

    def late_start(*args, **kwargs):
        return subprocess.CompletedProcess(args[0], 0, stdout=json.dumps({
            "format": {"duration": "12.5"},
            "streams": [{"codec_type": "audio", "duration": "12.5", "start_time": "1.0"}],
        }), stderr="")

    monkeypatch.setattr("pipeline_bridges.preflight.subprocess.run", late_start)
    with pytest.raises(ValueError, match="start_time"):
        probe_duration(audio, valid_song["store"].load())


def test_missing_song_folder_returns_failed_report_instead_of_crashing(valid_song):
    data = valid_song["store"].load()
    del data["song_folder"]
    report = preflight_job(data, "stills")
    assert not report["ok"]
    assert not report["checks"]["job_schema"]["ok"]
    assert not report["checks"]["output_stills_dir"]["ok"]
    assert any("song_folder" in error for error in report["errors"])


def test_malformed_lrc_stamp_is_an_error_not_a_silently_dropped_line(valid_song):
    rewrite_lrc(valid_song, "[00:00.00]First line\n[00:123.00]Must not disappear\n")
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert not report["checks"]["lrc_read"]["ok"]
    assert any("malformed timestamp" in error for error in report["errors"])


@pytest.mark.parametrize("kind", ["title_card", "still_with_moves"])
def test_additional_allowed_shot_kinds_are_exercised(valid_song, kind):
    def change_kind(payload):
        payload["shot_list"]["sections"][0]["shots"][0]["kind"] = kind

    rewrite_shotlist(valid_song, change_kind)
    report = preflight_job(valid_song["store"].load(), "stills")
    assert report["ok"], report["errors"]
    assert report["checks"]["shot_content"]["details"]["shots"] == 2


def test_unreadable_current_shotlist_does_not_report_stale_embedded_shots(valid_song):
    valid_song["shotlist"].write_text("{not valid json", encoding="utf-8")
    entry = path_entry(valid_song["shotlist"])
    valid_song["store"].update(
        "fixture", "pin-unreadable-shotlist",
        lambda data: data["inputs"].update({"shotlist": entry}),
    )
    assert len(valid_song["store"].load()["shots"]) == 2
    report = preflight_job(valid_song["store"].load(), "stills")
    assert not report["ok"]
    assert not report["checks"]["shotlist_read"]["ok"]
    assert report["checks"]["shots_present"]["details"]["count"] == 0
    assert "shot_content" not in report["checks"]


# Signed: Vibe Computer Code.
