"""Synthetic animation-timeline merge tests. No real media, API, or render.

Signed: Vibe Computer Code.
"""

from __future__ import annotations

import json
import wave
from pathlib import Path

import pytest

from conftest import _tool_paths, shotlist_payload
from pipeline_bridges.cli import main
from pipeline_bridges.job import JobStore, create_job
from pipeline_bridges.paths import path_entry, sha256
from pipeline_bridges.timeline import (execute_timeline, expected_animation_handoff,
                                       expected_still_plan, plan_timeline)


def write_wav(path: Path, seconds: float = 20.0, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\0\0" * int(rate * seconds))


@pytest.fixture
def timeline_song(tmp_path: Path) -> dict:
    folder = tmp_path / "Timeline Song"
    folder.mkdir()
    audio = folder / "song.wav"
    vocal = folder / "vocal.wav"
    write_wav(audio)
    write_wav(vocal)
    lyrics = folder / "lyrics.txt"
    lyrics.write_text("First line\nSecond line\nOutro music\n", encoding="utf-8")
    shotlist = folder / "shotlist.json"
    shotlist.write_text(json.dumps(shotlist_payload()), encoding="utf-8")
    lrc = folder / "song.lrc"
    lrc.write_text(
        "[00:00.25]First line\n[00:10.50]Second line\n[00:19.75]Outro music\n",
        encoding="utf-8",
    )
    job = folder / "job.json"
    create_job(
        job_path=job, song_folder=folder, song_title=None,
        audio=audio, vocal_stem=vocal, lyrics=lyrics, shotlist=shotlist, lrc=lrc,
        duration_seconds=20, tool_paths=_tool_paths(tmp_path),
    )
    store = JobStore(job)
    store.set_timing(
        duration_seconds=20, last_line_end_seconds=20,
        jason_review_note="Synthetic timeline fixture review only",
    )
    face = folder / "face.png"
    face.write_bytes(b"synthetic face")
    store.set_face(2, face, character="Singer")
    store.set_output("stills_dir", folder / "stills")
    store.set_output("animation_timeline", folder / "timeline.json")
    report = {
        "mode": "run", "word_timestamps": True,
        "lines": [
            {"start": 0.25, "stamp": "00:00.25", "text": "First line", "score": 0.9, "doubtful": False},
            {"start": 10.5, "stamp": "00:10.50", "text": "Second line", "score": 0.4, "doubtful": True},
            {"start": 19.75, "stamp": "00:19.75", "text": "Outro music", "score": 0.8, "doubtful": False},
        ],
        "doubtful_lines": ["Second line"],
    }

    def add_report(data):
        data["inputs"]["lrc"]["report"] = report
        data["inputs"]["lrc"]["doubtful_lines"] = ["Second line"]

    store.update("fixture", "add-lyric-report", add_report)
    return {
        "folder": folder, "audio": audio, "vocal": vocal, "lyrics": lyrics,
        "shotlist": shotlist, "lrc": lrc, "job": job, "store": store,
    }


def rewrite_shotlist(song: dict, mutate) -> dict:
    payload = json.loads(song["shotlist"].read_text(encoding="utf-8"))
    mutate(payload)
    song["shotlist"].write_text(json.dumps(payload), encoding="utf-8")
    entry = path_entry(song["shotlist"])
    song["store"].update("fixture", "rewrite-shotlist", lambda data: data["inputs"].update({"shotlist": entry}))
    return payload


def attach_preview(song: dict, only: list[int] | None = None) -> list[dict]:
    payload = json.loads(song["shotlist"].read_text(encoding="utf-8"))
    plan = expected_still_plan(payload, only)
    current = song["store"].load()["inputs"]["shotlist"]

    def mutate(data):
        data["tools"]["draft-stills"] = {
            "preview_plan": plan,
            "preview_animation_handoff": expected_animation_handoff(payload),
            "preview_shotlist_path": current["path"],
            "preview_shotlist_sha256": current["sha256"],
            "preview_only": only,
        }

    song["store"].update("fixture", "attach-preview", mutate)
    return plan


def attach_run(song: dict, *, saved=None, skipped=None, failed=None, write_files=True, only: list[int] | None = None) -> dict:
    saved = [1] if saved is None else saved
    skipped = [] if skipped is None else skipped
    failed = [] if failed is None else failed
    payload = json.loads(song["shotlist"].read_text(encoding="utf-8"))
    plan = expected_still_plan(payload, only)
    stills = song["folder"] / "stills"
    stills.mkdir(exist_ok=True)
    if write_files:
        for row in plan:
            if row["shot"] in saved or row["shot"] in skipped:
                (stills / row["file"]).write_bytes(f"synthetic still {row['shot']}".encode())
    manifest = {
        "generated": "2026-12-18T00:00:00Z", "model": "gpt-image-2",
        "size": "1536x1024", "quality": "medium",
        "shotlist": str(song["shotlist"].resolve()),
        "generated_files": [row["file"] for row in plan if row["shot"] in saved],
        "saved": saved, "skipped_existing": skipped, "failed": failed,
        "animation_handoff": expected_animation_handoff(payload),
        "note": "Candidates only; nothing is approved or used automatically.",
    }
    manifest_path = stills / "run-manifest.json"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    song["store"].set_output("stills_dir", stills, exists=True, folder=True)
    current = song["store"].load()["inputs"]["shotlist"]
    entry = path_entry(manifest_path)

    def mutate(data):
        data["inputs"]["stills_manifest"] = {
            **entry, "data": {**manifest, "output": str(stills)},
            "shotlist_path": current["path"], "shotlist_sha256": current["sha256"],
            "only": only,
        }

    song["store"].update("fixture", "attach-run", mutate)
    return manifest


def test_preview_merge_is_read_only_and_claims_no_generated_still(timeline_song):
    attach_preview(timeline_song)
    store = timeline_song["store"]
    before = store.load()["revision"]
    timeline = plan_timeline(store.load())
    assert store.load()["revision"] == before
    assert not (timeline_song["folder"] / "timeline.json").exists()
    first, second = timeline["shots"]
    assert first["stills"]["status"] == "planned_not_generated"
    assert first["stills"]["path"] is None
    assert second["stills"]["status"] == "not_applicable_lip_sync"
    assert first["lyrics"][0]["start_seconds"] == 0.25
    assert first["lyrics"][0]["end_seconds"] == 10.5
    assert second["lyrics"][0]["doubtful"] is True
    assert second["lyrics"][0]["stamp"] == "00:10.50"
    assert second["lyrics"][-1]["end_seconds"] == 20.0
    assert second["lyrics"][-1]["end_basis"] == "EXPLICIT_FINAL_END__NOT_MEASURED"
    assert timeline["stills_source"]["generated_claim"] is False
    assert timeline["animator_manifest"]["status"] == "NOT_GENERATED"
    assert timeline["approval_state"].startswith("REVIEW_DRAFT")


def test_run_manifest_merges_candidate_hashes_and_confidence(timeline_song):
    attach_run(timeline_song)
    timeline = plan_timeline(timeline_song["store"].load())
    still = timeline["shots"][0]["stills"]
    assert still["status"] == "candidate_present__run_saved__provenance_UNVERIFIED"
    assert still["file"] == "001_1.png"
    assert still["sha256"] == sha256(timeline_song["folder"] / "stills" / "001_1.png")
    assert still["approval"] == "CANDIDATE_ONLY__NOT_APPROVED"
    assert timeline["stills_source"]["mode"] == "run_manifest"
    assert timeline["stills_source"]["candidate_only"] is True
    assert timeline["lrc"]["word_timestamp_mode"] is True
    assert "NOT_PRESENT" in timeline["lrc"]["word_level_times"]
    assert timeline["shots"][1]["lyrics"][0]["doubtful_sources"]
    assert timeline["unassigned_lines"] == []


def test_what_a_failed_shot_sent_is_allowed_beside_the_stills_but_never_claimed(timeline_song):
    attach_run(timeline_song, saved=[], failed=[{"shot": 1, "error": "not a picture"}])
    extra = timeline_song["folder"] / "stills" / "001_1.png.unusable.tmp"
    extra.write_bytes(b"not a picture")
    still = plan_timeline(timeline_song["store"].load())["shots"][0]["stills"]
    assert still["status"] == "failed__no_still_claimed" and still["file"] is None


def test_an_unusable_leftover_for_a_saved_shot_is_still_refused(timeline_song):
    attach_run(timeline_song)
    (timeline_song["folder"] / "stills" / "001_1.png.unusable.tmp").write_bytes(b"?")
    with pytest.raises(ValueError, match="Unexpected entry"):
        plan_timeline(timeline_song["store"].load())


def test_prompt_enumeration_order_and_hero_fields_are_preserved(timeline_song):
    def renumber(payload):
        shots = payload["shot_list"]["sections"][0]["shots"]
        shots[0].update({
            "shot": 7, "kind": "hero_motion", "image_prompt": "First prompt",
            "end_frame_prompt": "Owned end frame", "motion_prompt": "Slow approved move",
        })
        shots[1].update({"shot": 3, "kind": "still", "image_prompt": "Second prompt"})

    rewrite_shotlist(timeline_song, renumber)
    attach_run(timeline_song, saved=[7, 3])
    timeline = plan_timeline(timeline_song["store"].load())
    assert [shot["shot"] for shot in timeline["shots"]] == [7, 3]
    assert timeline["shots"][0]["stills"]["file"] == "001_7.png"
    assert timeline["shots"][1]["stills"]["file"] == "002_3.png"
    assert timeline["shots"][0]["end_frame_prompt"] == "Owned end frame"
    assert timeline["shots"][0]["end_frame_status"] == "NOT_GENERATED__ANIMATION_HANDOFF_REQUIRED"
    assert timeline["shots"][0]["motion_prompt"] == "Slow approved move"
    assert timeline["stills_source"]["manifest"]["sha256"]


def test_stale_preview_shotlist_pin_fails(timeline_song):
    attach_preview(timeline_song)
    rewrite_shotlist(
        timeline_song,
        lambda payload: payload["shot_list"]["sections"][0]["shots"][0].update({"image_prompt": "Changed"}),
    )
    with pytest.raises(ValueError, match="hash is missing or stale"):
        plan_timeline(timeline_song["store"].load())


def test_missing_preview_animation_handoff_fails_closed(timeline_song):
    attach_preview(timeline_song)
    timeline_song["store"].update(
        "fixture", "remove-handoff",
        lambda data: data["tools"]["draft-stills"].pop("preview_animation_handoff"),
    )
    with pytest.raises(ValueError, match="animation handoff is missing or stale"):
        plan_timeline(timeline_song["store"].load())


def test_run_manifest_hash_and_bridge_disagreement_fail(timeline_song):
    attach_run(timeline_song)
    manifest_path = timeline_song["folder"] / "stills" / "run-manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="changed since its job hash"):
        plan_timeline(timeline_song["store"].load())


def test_missing_candidate_file_fails_closed(timeline_song):
    attach_run(timeline_song, write_files=False)
    with pytest.raises(ValueError, match="candidate file is missing"):
        plan_timeline(timeline_song["store"].load())


def test_audio_hash_mismatch_fails_even_when_duration_still_matches(timeline_song):
    attach_preview(timeline_song)
    timeline_song["store"].update(
        "fixture", "wrong-audio-hash",
        lambda data: data["inputs"]["audio"].update({"sha256": "0" * 64}),
    )
    with pytest.raises(ValueError, match="Audio changed or has no job hash"):
        plan_timeline(timeline_song["store"].load())


def test_unassigned_lyrics_and_absent_final_end_remain_visible(timeline_song):
    rewrite_shotlist(
        timeline_song,
        lambda payload: payload["shot_list"]["sections"][0]["shots"][1].update({"start": "0:11"}),
    )
    attach_preview(timeline_song)
    timeline_song["store"].update(
        "fixture", "clear-final-end-and-review",
        lambda data: data["timing"].update({
            "last_line_end_seconds": None, "reviewed": False, "reviewed_by": None,
            "reviewed_at": None, "review_note": None, "reviewed_lrc_sha256": None,
        }),
    )
    timeline = plan_timeline(timeline_song["store"].load())
    assert len(timeline["unassigned_lines"]) == 1
    assert timeline["unassigned_lines"][0]["text"] == "Second line"
    final = timeline["shots"][1]["lyrics"][-1]
    assert final["end_seconds"] is None
    assert final["end_basis"] == "DO_NOT_KNOW__FINAL_LINE_END_ABSENT"
    assert final["timing_doubtful"] is True
    assert timeline["timing"]["review_status"] == "REVIEW_REQUIRED"
    assert any("review draft" in warning for warning in timeline["warnings"])


def test_millisecond_report_join_tolerates_centisecond_lrc_quantization(timeline_song):
    timeline_song["lrc"].write_text(
        "[00:00.12]First line\n[00:10.12]Second line\n[00:19.75]Outro music\n",
        encoding="utf-8",
    )
    report = {
        "word_timestamps": True,
        "lines": [
            {"start": 0.123, "stamp": "00:00.12", "text": "First line", "score": 0.9, "doubtful": False},
            {"start": 10.123, "stamp": "00:10.12", "text": "Second line", "score": 0.4, "doubtful": True},
            {"start": 19.75, "stamp": "00:19.75", "text": "Outro music", "score": 0.8, "doubtful": False},
        ],
        "doubtful_lines": ["Second line"],
    }
    entry = {**path_entry(timeline_song["lrc"]), "report": report, "doubtful_lines": ["Second line"]}
    timeline_song["store"].update("fixture", "quantized-lrc", lambda data: data["inputs"].update({"lrc": entry}))
    timeline_song["store"].set_timing(jason_review_note="Re-review quantized synthetic LRC")
    attach_preview(timeline_song)
    timeline = plan_timeline(timeline_song["store"].load())
    first = timeline["shots"][0]["lyrics"][0]
    second = timeline["shots"][1]["lyrics"][0]
    assert first["confidence_match"] == "INDEX_AND_TEXT_START"
    assert first["score"] == 0.9 and first["stamp"] == "00:00.12"
    assert second["confidence_match"] == "INDEX_AND_TEXT_START"
    assert "lyric_timer_report" in second["doubtful_sources"]
    assert not any("not matched" in warning for warning in timeline["warnings"])


def test_only_filter_preserves_source_enumeration_and_marks_outside_shots(timeline_song):
    def renumber(payload):
        shots = payload["shot_list"]["sections"][0]["shots"]
        shots[0].update({
            "shot": 7, "kind": "hero_motion", "image_prompt": "First prompt",
            "end_frame_prompt": "End", "motion_prompt": "Move",
        })
        shots[1].update({"shot": 3, "kind": "still", "image_prompt": "Second prompt"})

    rewrite_shotlist(timeline_song, renumber)
    attach_run(timeline_song, saved=[3], only=[3])
    timeline = plan_timeline(timeline_song["store"].load())
    assert timeline["shots"][0]["stills"]["status"] == "not_evaluated__outside_recorded_only_filter"
    assert timeline["shots"][1]["stills"]["file"] == "002_3.png"
    assert timeline["stills_source"]["only"] == [3]
    assert timeline["stills_source"]["scope"] == "FILTERED_SUBSET__OUTSIDE_SHOTS_NOT_EVALUATED"


def test_filtered_run_keeps_lip_sync_not_applicable(timeline_song):
    attach_run(timeline_song, saved=[1], only=[1])
    timeline = plan_timeline(timeline_song["store"].load())
    assert timeline["shots"][1]["stills"]["status"] == "not_applicable_lip_sync"


def test_unexpected_stills_folder_entry_fails(timeline_song):
    attach_run(timeline_song)
    (timeline_song["folder"] / "stills" / "take2.png").write_bytes(b"unverified")
    with pytest.raises(ValueError, match="Unexpected entry"):
        plan_timeline(timeline_song["store"].load())


def test_explicit_final_end_equal_to_start_has_accurate_label(timeline_song):
    attach_preview(timeline_song)
    timeline_song["store"].update(
        "fixture", "equal-final-end",
        lambda data: data["timing"].update({"last_line_end_seconds": 19.75}),
    )
    timeline = plan_timeline(timeline_song["store"].load())
    final = timeline["shots"][1]["lyrics"][-1]
    assert final["end_seconds"] is None
    assert final["end_basis"] == "DO_NOT_KNOW__EXPLICIT_FINAL_END_NOT_AFTER_START"


def test_doubtful_lines_wrong_type_fails_instead_of_splitting_characters(timeline_song):
    attach_preview(timeline_song)
    timeline_song["store"].update(
        "fixture", "bad-doubtful-type",
        lambda data: data["inputs"]["lrc"].update({"doubtful_lines": "abc"}),
    )
    with pytest.raises(ValueError, match="array of strings"):
        plan_timeline(timeline_song["store"].load())


def test_cli_plan_run_and_overwrite_refusal(timeline_song, capsys):
    attach_run(timeline_song)
    arguments = ["timeline", "--job", str(timeline_song["job"])]
    before = timeline_song["store"].load()["revision"]
    assert main(arguments) == 0
    planned = json.loads(capsys.readouterr().out)
    assert planned["writes"] is False and planned["mode"] == "plan"
    assert timeline_song["store"].load()["revision"] == before
    assert not (timeline_song["folder"] / "timeline.json").exists()

    assert main(arguments + ["--run"]) == 0
    result = json.loads(capsys.readouterr().out)
    output = timeline_song["folder"] / "timeline.json"
    assert result["status"] == "ok" and result["sha256"] == sha256(output)
    original = output.read_bytes()
    data = timeline_song["store"].load()
    assert data["outputs"]["animation_timeline"] == str(output.resolve())
    assert data["tools"]["animation-timeline"]["status"] == "ok"
    assert json.loads(original)["signed_by"] == "Vibe Computer Code"
    revision = data["revision"]
    assert main(arguments) == 0  # read-only re-inspection remains available
    capsys.readouterr()
    assert output.read_bytes() == original
    assert timeline_song["store"].load()["revision"] == revision
    assert main(arguments + ["--run"]) == 2
    capsys.readouterr()
    assert output.read_bytes() == original
    assert timeline_song["store"].load()["revision"] == revision


def test_failure_after_partial_write_is_recorded_and_file_is_not_deleted(timeline_song, monkeypatch):
    attach_preview(timeline_song)
    output = timeline_song["folder"] / "timeline.json"

    def partial_write(path, text):
        path.write_text("partial synthetic timeline", encoding="utf-8")
        raise OSError("synthetic write failure")

    monkeypatch.setattr("pipeline_bridges.timeline.exclusive_write_text", partial_write)
    with pytest.raises(OSError, match="synthetic write failure"):
        execute_timeline(timeline_song["store"])
    assert output.read_text(encoding="utf-8") == "partial synthetic timeline"
    data = timeline_song["store"].load()
    assert data["tools"]["animation-timeline"]["status"] == "failed"
    assert data["tools"]["animation-timeline"]["details"]["output_may_exist"] is True
