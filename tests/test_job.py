"""Manifest safety and preservation tests. Signed: Vibe Computer Code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline_bridges.job import JobStore, create_job, shot_face_reference, shot_mouth, shot_mouths_folder
from pipeline_bridges.paths import path_entry, sha256

from conftest import shotlist_payload


def test_create_is_exclusive_and_signed(song):
    original = song["job"].read_bytes()
    data = JobStore(song["job"]).load()
    assert data["manifest_type"] == "aaa-song-pipeline"
    assert data["schema_version"] == 1
    assert data["signed_by"] == "Vibe Computer Code"
    assert data["revision"] == 1
    assert len(data["shots"]) == 2
    with pytest.raises(ValueError, match="already exists"):
        create_job(
            job_path=song["job"], song_folder=song["folder"], song_title="Duplicate",
            audio=song["audio"], lyrics=song["lyrics"],
        )
    assert song["job"].read_bytes() == original


def test_revision_conflict_and_secret_rejection_leave_bytes_unchanged(song):
    store = JobStore(song["job"])
    store.update("fixture", "first", lambda data: data["tools"].update({"one": {"status": "ok"}}), expected_revision=1)
    before = song["job"].read_bytes()
    with pytest.raises(ValueError, match="revision changed"):
        store.update("fixture", "stale", lambda data: None, expected_revision=1)
    assert song["job"].read_bytes() == before
    with pytest.raises(ValueError, match="Credential-like"):
        store.record("fixture", "bad", "failed", {"api_key": "must-not-be-written"})
    assert song["job"].read_bytes() == before
    data = store.load()
    assert data["revision"] == 2
    assert [row["action"] for row in data["history"]] == ["created", "first"]


def test_shotlist_reimport_preserves_job_metadata(song, tmp_path):
    store = JobStore(song["job"])
    face = song["folder"] / "face.png"
    face.write_bytes(b"synthetic png fixture")
    mouths = song["folder"] / "mouths"
    mouths.mkdir()
    store.set_face(2, face, character="Singer")
    store.set_mouth(2, 100, 120, mouths, character="Singer")
    store.update("fixture", "candidate", lambda data: data["shots"][1].update({"status": "candidate"}))

    payload = shotlist_payload()
    payload["shot_list"]["sections"][0]["shots"][0]["image_prompt"] = "Changed prompt"
    new_shotlist = tmp_path / "new-shotlist.json"
    new_shotlist.write_text(json.dumps(payload), encoding="utf-8")
    data = store.import_shotlist(new_shotlist)
    shot = data["shots"][1]
    assert data["shots"][0]["image_prompt"] == "Changed prompt"
    assert shot["status"] == "candidate"
    assert shot_face_reference(data, shot) == str(face.resolve())
    assert shot_mouth(data, shot)["x"] == 100
    assert shot_mouths_folder(data, shot) == str(mouths.resolve())


def test_timing_review_is_explicit_and_bound_to_lrc_bytes(song):
    store = JobStore(song["job"])
    assert store.load()["timing"]["reviewed"] is False
    lrc = song["folder"] / "timing.lrc"
    lrc.write_text("[00:00.00]First line\n[00:10.00]Second line\n", encoding="utf-8")
    store.update("fixture", "add-lrc", lambda data: data["inputs"].update({"lrc": path_entry(lrc)}))
    data = store.set_timing(duration_seconds=20, last_line_end_seconds=19.5, jason_review_note="Heard and approved in synthetic fixture")
    assert data["timing"] == {
        "duration_seconds": 20.0,
        "last_line_end_seconds": 19.5,
        "reviewed": True,
        "reviewed_by": "Jason Moon",
        "reviewed_at": data["timing"]["reviewed_at"],
        "review_note": "Heard and approved in synthetic fixture",
        "reviewed_lrc_sha256": sha256(lrc),
    }
    changed = store.set_timing(last_line_end_seconds=19.0)
    assert changed["timing"]["reviewed"] is False
    assert changed["timing"]["reviewed_lrc_sha256"] is None


def test_imported_duration_also_clears_timing_review(song):
    store = JobStore(song["job"])
    lrc = song["folder"] / "timing.lrc"
    lrc.write_text("[00:00.00]First line\n", encoding="utf-8")
    store.update("fixture", "clear-duration-add-lrc", lambda data: (
        data["timing"].update({"duration_seconds": None}),
        data["inputs"].update({"lrc": path_entry(lrc)}),
    ))
    store.set_timing(jason_review_note="Review before a new duration arrives")
    assert store.load()["timing"]["reviewed"] is True
    imported = store.import_shotlist(song["shotlist"])
    assert imported["timing"]["duration_seconds"] == 20.0
    assert imported["timing"]["reviewed"] is False
    assert imported["timing"]["reviewed_lrc_sha256"] is None


def test_non_song_job_json_is_refused(song):
    other = song["folder"] / "transcriber-job.json"
    other.write_text(json.dumps({"version": 3, "audio": "different manifest"}), encoding="utf-8")
    with pytest.raises(ValueError, match="refusing a different job.json"):
        JobStore(other).load()


def test_one_drive_and_relative_paths_are_refused(song):
    with pytest.raises(ValueError, match="OneDrive"):
        create_job(
            job_path=song["folder"] / "other-job.json", song_folder=song["folder"], song_title="Bad",
            audio=r"C:\Users\jason\OneDrive\song.wav", lyrics=song["lyrics"],
        )
    with pytest.raises(ValueError, match="absolute"):
        create_job(
            job_path=song["folder"] / "other-job.json", song_folder=song["folder"], song_title="Bad",
            audio="relative.wav", lyrics=song["lyrics"],
        )


def test_secret_values_and_normalized_keys_are_refused(song):
    store = JobStore(song["job"])
    before = song["job"].read_bytes()
    with pytest.raises(ValueError, match="Credential-like field"):
        store.record("fixture", "bad-key", "failed", {"api-key": "not-written"})
    with pytest.raises(ValueError, match="Credential-like value"):
        store.record("fixture", "bad-value", "failed", {"note": "sk-ant-abcdefghijklmnop"})
    assert song["job"].read_bytes() == before


def test_duplicate_shot_numbers_are_refused_without_write(song):
    store = JobStore(song["job"])
    before = song["job"].read_bytes()
    with pytest.raises(ValueError, match="unique"):
        store.update("fixture", "duplicate", lambda data: data["shots"][1].update({"shot": 1}))
    assert song["job"].read_bytes() == before


def test_interrupted_create_leaves_no_partial_final_file(song, tmp_path, monkeypatch):
    target = tmp_path / "interrupted-job.json"
    data = JobStore(song["job"]).load()

    def fail_dump(*args, **kwargs):
        raise RuntimeError("synthetic interruption")

    monkeypatch.setattr(json, "dump", fail_dump)
    with pytest.raises(RuntimeError, match="synthetic interruption"):
        JobStore(target).create(data)
    assert not target.exists()
    assert list(tmp_path.glob("interrupted-job.json.*.tmp")) == []
