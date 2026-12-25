"""LRC/vocal-stem clip cutter and Lip Sync Studio queue writer.

Signed: Vibe Computer Code. Local only; no render, API, deletion, or overwrite.
The queue contract is documented in devtools/item4d-queue-schema.md and README item 4(d).
"""
from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from . import SIGNED_BY
from .job import JobStore, read_shotlist, shot_face_reference, shot_mouth, shot_mouths_folder, utc_now
from .paths import approved_path, exclusive_mkdir, exclusive_write_text, sha256
from .preflight import preflight_job, probe_duration
from .timeutils import parse_lrc, parse_time

QUEUE_SCHEMA = "aaa-lipsync-queue-v1"
MOUTH_SHAPES = ("A", "B", "C", "D", "E", "F", "G", "H", "X")
SAMPLE_RATE = 48000
# resolved, because "current" is a link to the installed version and links are refused
DEFAULT_FFMPEG = Path(r"C:\Users\jason\scoop\apps\ffmpeg-shared\current\bin\ffmpeg.exe").resolve()


def _input(job: dict, key: str) -> tuple[Path, dict]:
    entry = job.get("inputs", {}).get(key)
    if not isinstance(entry, dict) or not entry.get("path") or not entry.get("sha256"):
        raise ValueError(f"Input {key} needs a pinned path and SHA-256")
    path = approved_path(entry["path"], exists=True)
    digest = sha256(path)
    if digest != entry["sha256"]:
        raise ValueError(f"Input {key} changed since its job hash was pinned: {path}")
    return path, {"path": str(path), "sha256": digest}


def _metadata(job: dict, raw: dict) -> dict:
    matches = [shot for shot in job.get("shots", []) if shot.get("shot") == raw.get("shot")]
    embedded = matches[0] if len(matches) == 1 else {}
    merged = {**embedded, **{key: value for key, value in raw.items() if value is not None}}
    face = shot_face_reference(job, merged)
    mouth = shot_mouth(job, merged)
    mouths = shot_mouths_folder(job, merged)
    if not face or not mouth or not mouths:
        raise ValueError(f"Shot {raw.get('shot')}: face reference, mouth x/y, and mouths_folder are required")
    return {"face_reference": face, "mouth": mouth, "mouths_folder": mouths}


def plan_cut(job: dict) -> dict:
    """Read-only cutter plan; preflight and all ambiguous timing fail before writes."""
    preflight = preflight_job(job, "lipsync")
    if not preflight.get("ok"):
        raise ValueError(f"Lip-sync preflight failed: {preflight.get('errors')}")
    shotlist_path, shotlist_entry = _input(job, "shotlist")
    current = read_shotlist(shotlist_path)
    if current["entry"]["sha256"] != shotlist_entry["sha256"]:
        raise ValueError("Current shotlist hash differs from the pinned input")
    lrc_path, lrc_entry = _input(job, "lrc")
    lines = parse_lrc(lrc_path.read_text(encoding="utf-8-sig"))
    if not lines:
        raise ValueError("LRC has no timestamped lines to cut")
    for previous, current_line in zip(lines, lines[1:]):
        if current_line["start"] <= previous["start"]:
            raise ValueError("LRC starts must be strictly increasing; duplicate/ambiguous starts are refused")
    audio_path, audio_entry = _input(job, "audio")
    vocal_path, vocal_entry = _input(job, "vocal_stem")
    audio_duration = probe_duration(audio_path, job)
    vocal_duration = probe_duration(vocal_path, job)
    shots = current["shots"]
    lip_shots = [shot for shot in shots if shot.get("kind") == "lip_sync"]
    if not lip_shots:
        raise ValueError("No lip_sync shots are available for cutting")
    already = [shot.get("shot") for shot in job.get("shots", [])
               if shot.get("kind") == "lip_sync"
               and (shot.get("clips") or shot.get("status") == "lipsync_queued")]
    if already:
        raise ValueError(f"Lip-sync shots already have queue clips; refusing duplicate queue state: {already}")

    entries = []
    unassigned = []
    assigned_by_shot = {shot["shot"]: 0 for shot in lip_shots}
    for line_index, line in enumerate(lines):
        start = float(line["start"])
        containing = [shot for shot in lip_shots
                      if float(shot["start_seconds"]) <= start < float(shot["end_seconds"])]
        if len(containing) != 1:
            unassigned.append({"line_index": line_index, "text": line["text"], "start": start,
                               "reason": "NO_LIP_SYNC_SHOT_CONTAINS_START" if not containing
                               else "AMBIGUOUS_LIP_SYNC_SHOT_OVERLAP"})
            continue
        shot = containing[0]
        shot_end = float(shot["end_seconds"])
        next_start = float(lines[line_index + 1]["start"]) if line_index + 1 < len(lines) else None
        if next_start is not None and next_start <= shot_end:
            end, basis = next_start, "NEXT_LRC_START"
        elif next_start is not None:
            end, basis = shot_end, "CONTAINING_SHOT_END__NEXT_START_OUTSIDE_SHOT"
        else:
            explicit = job.get("timing", {}).get("last_line_end_seconds")
            if explicit is not None:
                end = parse_time(explicit)
                basis = "EXPLICIT_FINAL_END"
                if end is None or end <= start or end > shot_end:
                    raise ValueError(f"Line {line_index}: explicit final end is outside its containing shot")
            else:
                end, basis = shot_end, "CONTAINING_SHOT_END__DERIVED_REVIEW_REQUIRED"
        if not math.isfinite(end) or end <= start or end > shot_end:
            raise ValueError(f"Line {line_index}: no valid derived end inside its containing shot")
        if end > audio_duration or end > vocal_duration:
            raise ValueError(
                f"Line {line_index}: derived end {end:.6f}s exceeds source duration "
                f"(audio {audio_duration:.6f}s, vocal {vocal_duration:.6f}s); refusing a padded or truncated cut"
            )
        local_end = end - start
        if round(local_end * 24) <= 0:
            raise ValueError(f"Line {line_index}: duration rounds to zero native video frames; refusing the cut")
        number = int(shot["shot"])
        assigned_by_shot[number] += 1
        entries.append({
            "id": f"S{number}_L{line_index}", "shot": number, "line_index": line_index,
            "text": line["text"], "song_start": start, "song_end": end, "end_basis": basis,
            "folder": f"S{number}_L{line_index}", "local_start": 0.0, "local_end": local_end,
            "route": "LIP_SYNC_STUDIO", "approval": "TEST_ONLY__NOT_APPROVED",
            **_metadata(job, shot),
        })
    empty = [number for number, count in assigned_by_shot.items() if count == 0]
    if empty:
        raise ValueError(f"Lip-sync shots have no assignable LRC lines: {empty}")
    if not entries:
        raise ValueError("No LRC lines can be assigned to lip-sync shots")
    return {
        "mode": "plan", "writes": False, "schema": QUEUE_SCHEMA, "signed_by": SIGNED_BY,
        "sources": {"shotlist": shotlist_entry, "lrc": lrc_entry,
                    "audio": audio_entry, "vocal_stem": vocal_entry},
        "source_paths": {"shotlist": str(shotlist_path), "lrc": str(lrc_path),
                         "audio": str(audio_path), "vocal_stem": str(vocal_path)},
        "source_durations": {"audio": audio_duration, "vocal_stem": vocal_duration},
        "entries": entries, "unassigned": unassigned,
        "warnings": ["Derived line ends are review labels, not measured lyric ends",
                     "Cutter creates clips/queue only; it does not render video"],
        "preflight": preflight,
    }


def _ffmpeg(job: dict) -> str:
    configured = str(job.get("runtimes", {}).get("ffmpeg") or "ffmpeg")
    allowed = {"ffmpeg", "ffmpeg.exe"}
    if configured.lower() not in allowed:
        path = approved_path(configured, exists=True)
        if path.name.lower() not in allowed:
            raise ValueError("FFmpeg runtime is not allowlisted")
        return str(path)
    found = shutil.which(configured)
    if found:
        path = approved_path(found, exists=True)
        if path.name.lower() not in allowed:
            raise ValueError("FFmpeg runtime is not allowlisted")
        return str(path)
    if DEFAULT_FFMPEG.is_file():
        return str(approved_path(DEFAULT_FFMPEG, exists=True))
    raise ValueError("FFmpeg is required for local clip cutting but was not found")


def _exclusive_bytes(path: Path, data: bytes) -> None:
    path = approved_path(path, exists=False)
    descriptor, temp_name = tempfile.mkstemp(prefix=".copy-", suffix=".tmp", dir=path.parent)
    temp = Path(temp_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.link(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def _run_ffmpeg(job: dict, destination: Path, arguments: list[str], suffix: str, validate=None) -> None:
    destination = approved_path(destination, exists=False)
    temp = destination.parent / f".{destination.stem}-{uuid.uuid4().hex}.tmp{suffix}"
    command = [_ffmpeg(job), "-n", "-v", "error", *arguments, str(temp)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=300)
    except subprocess.SubprocessError as exc:
        raise RuntimeError(f"FFmpeg did not complete; partial temp preserved at {temp}: {exc}") from exc
    if result.returncode != 0:
        raise RuntimeError(f"FFmpeg failed; partial temp preserved at {temp}: {result.stderr[-500:]}")
    if validate is not None:
        validate(temp)  # invalid output remains a preserved temp, never a published destination
    try:
        os.link(temp, destination)
    except Exception:
        # Preserve the completed temp for manual recovery; never replace a destination.
        raise
    temp.unlink(missing_ok=True)


def _cut_wav(job: dict, source: Path, destination: Path, start: float, duration: float) -> None:
    samples = round(duration * SAMPLE_RATE)
    if samples <= 0:
        raise ValueError("Clip duration rounds to zero samples")
    def verify(path: Path) -> None:
        import wave
        try:
            with wave.open(str(path), "rb") as handle:
                actual = (handle.getnchannels(), handle.getsampwidth(), handle.getframerate(), handle.getnframes())
        except (wave.Error, EOFError) as exc:
            raise ValueError(f"Cut WAV read-back failed for {path}: {exc}") from exc
        expected = (2, 2, SAMPLE_RATE, samples)
        if actual != expected:
            raise ValueError(f"Cut WAV mismatch for {path}: expected {expected}, got {actual}")

    _run_ffmpeg(job, destination, [
        "-ss", f"{start:.6f}", "-i", str(source), "-t", f"{duration:.6f}", "-vn",
        "-af", f"aresample={SAMPLE_RATE}", "-ac", "2", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
    ], ".wav", validate=verify)


def _copy_face(job: dict, source: Path, destination: Path) -> None:
    source = approved_path(source, exists=True)
    if source.suffix.lower() == ".png":
        _exclusive_bytes(destination, source.read_bytes())
    else:
        _run_ffmpeg(job, destination, ["-i", str(source), "-frames:v", "1"], ".png")


def _copy_mouths(source_folder: Path, destination_folder: Path) -> None:
    source_folder = approved_path(source_folder, exists=True, folder=True)
    destination_folder = approved_path(destination_folder, exists=False, folder=True)
    destination_folder.mkdir(exist_ok=False)
    for shape in MOUTH_SHAPES:
        hits = [path for path in source_folder.iterdir()
                if path.is_file() and path.suffix.lower() == ".png" and path.stem.upper() == shape]
        if len(hits) != 1:
            raise ValueError(f"Expected exactly one {shape}.png in {source_folder}; found {len(hits)}")
        _exclusive_bytes(destination_folder / f"{shape}.png", hits[0].read_bytes())


def _shot_config(entry: dict) -> dict:
    mouth = entry["mouth"]
    return {
        "name": entry["id"], "character": "character.png", "audio": "song.wav",
        "vocal": "vocal.wav", "lyrics": "lyrics.txt", "mouths_folder": "mouths",
        "start": 0.0, "end": entry["local_end"],
        "mouth": {"x": float(mouth["x"]), "y": float(mouth["y"]),
                  "scale": float(mouth.get("scale", 1.0)),
                  "anchor": str(mouth.get("anchor", "center"))},
        "output": {"height": 720, "fps": 24, "fit": "contain", "background": "#000000"},
        "isolate_vocals": "off", "head_bob": {"enabled": False}, "blink": {"enabled": False},
    }


def _file_role(relative: Path) -> str:
    name = relative.name
    if name == "shot.json": return "shot_json"
    if name == "song.wav": return "audio"
    if name == "vocal.wav": return "vocal"
    if name == "lyrics.txt": return "lyrics"
    if name == "character.png": return "character"
    if relative.parent.name == "mouths" and name.endswith(".png"): return "mouth"
    raise ValueError(f"Unexpected cutter file role: {relative}")


def _queue_entry(root: Path, entry: dict) -> dict:
    folder = root / entry["folder"]
    files = []
    for path in sorted(folder.rglob("*")):
        if path.is_file():
            relative = path.relative_to(root)
            files.append({"path": relative.as_posix(), "sha256": sha256(path),
                          "role": _file_role(relative)})
    return {key: entry[key] for key in (
        "id", "shot", "line_index", "text", "song_start", "song_end", "end_basis",
        "folder", "local_start", "local_end", "route", "approval")} | {"files": files}


def _cut_output_paths(job: dict) -> tuple[Path, Path, Path]:
    outputs = job.get("outputs", {})
    try:
        root = approved_path(outputs["lipsync_dir"], exists=False, folder=True)
        queue_path = approved_path(outputs["lipsync_queue"], exists=False)
        result_path = approved_path(outputs["lipsync_result"], exists=False)
    except KeyError as exc:
        raise ValueError(f"Missing lip-sync output plan: {exc}") from exc
    if queue_path.parent != root or result_path.parent != root:
        raise ValueError("queue.json and result-manifest.json must be directly inside lipsync_dir")
    if queue_path.name != "queue.json" or result_path.name != "result-manifest.json":
        raise ValueError("Cutter outputs must be named queue.json and result-manifest.json")
    return root, queue_path, result_path


def execute_cut(store: JobStore) -> dict:
    """Pin a running revision, re-hash inputs, then exclusively cut and record."""
    with store.execution_lock():
        job = store.load()
        running = [name for name, state in job.get("tools", {}).items()
                   if isinstance(state, dict) and state.get("status") == "running"]
        if running:
            raise ValueError(f"Previous tool run is marked running: {', '.join(running)}")
        plan = plan_cut(job)
        root, queue_path, result_path = _cut_output_paths(job)
        started = store.update(
            "lip-sync-cutter", "run-started",
            lambda data: data.setdefault("tools", {}).update({
                "lip-sync-cutter": {
                    "status": "running", "action": "run-started", "updated_at": utc_now(),
                    "details": {"output_dir": str(root), "entry_ids": [entry["id"] for entry in plan["entries"]]},
                },
            }),
            details={"output_dir": str(root), "source_job_revision": job["revision"]},
            expected_revision=job["revision"],
        )
        try:
            # Re-read and re-hash every source after pinning the running revision.
            plan = plan_cut(started)
            root, queue_path, result_path = _cut_output_paths(started)
            exclusive_mkdir(root)
            queue_entries = []
            for entry in plan["entries"]:
                folder = root / entry["folder"]
                approved_path(folder, exists=False, folder=True).mkdir(exist_ok=False)
                _copy_face(started, Path(entry["face_reference"]), folder / "character.png")
                _copy_mouths(Path(entry["mouths_folder"]), folder / "mouths")
                _cut_wav(started, Path(plan["source_paths"]["audio"]), folder / "song.wav",
                         entry["song_start"], entry["local_end"])
                _cut_wav(started, Path(plan["source_paths"]["vocal_stem"]), folder / "vocal.wav",
                         entry["song_start"], entry["local_end"])
                exclusive_write_text(folder / "lyrics.txt", entry["text"] + "\n")
                exclusive_write_text(
                    folder / "shot.json",
                    json.dumps(_shot_config(entry), ensure_ascii=False, indent=2) + "\n",
                )
                queue_entries.append(_queue_entry(root, entry))

            queue = {
                "schema": QUEUE_SCHEMA, "signed_by": SIGNED_BY, "created": utc_now(),
                "output_dir": str(root), "result_manifest": str(result_path),
                "sources": plan["sources"], "entries": queue_entries,
            }
            exclusive_write_text(queue_path, json.dumps(queue, ensure_ascii=False, indent=2) + "\n")
            queue_digest = sha256(queue_path)

            def complete(data: dict) -> None:
                data.setdefault("outputs", {}).update({
                    "lipsync_dir": str(root), "lipsync_queue": str(queue_path),
                    "lipsync_result": str(result_path),
                })
                data.setdefault("tools", {})["lip-sync-cutter"] = {
                    "status": "queued", "action": "cut", "updated_at": utc_now(),
                    "details": {"queue": str(queue_path), "queue_sha256": queue_digest,
                                "result_manifest": str(result_path),
                                "entry_ids": [entry["id"] for entry in queue_entries],
                                "unassigned": plan["unassigned"], "local_only": True, "api_calls": 0},
                }
                for shot in data.get("shots", []):
                    matching = [entry for entry in queue_entries if entry["shot"] == shot.get("shot")]
                    if not matching:
                        continue
                    shot["status"] = "lipsync_queued"
                    clips = shot.setdefault("clips", [])
                    for entry in matching:
                        clips.append({"queue_id": entry["id"], "line_index": entry["line_index"],
                                      "song_start": entry["song_start"], "song_end": entry["song_end"],
                                      "end_basis": entry["end_basis"], "folder": entry["folder"],
                                      "status": "QUEUED__NOT_RENDERED"})

            updated = store.update(
                "lip-sync-cutter", "cut", complete,
                details={"queue": str(queue_path), "queue_sha256": queue_digest},
                expected_revision=started["revision"], allow_running=True,
            )
            return {"mode": "run", "status": "queued", "writes": True, "output_dir": str(root),
                    "queue": str(queue_path), "queue_sha256": queue_digest,
                    "result_manifest": str(result_path), "entries": queue_entries,
                    "unassigned": plan["unassigned"], "job_revision": updated["revision"],
                    "local_only": True, "api_calls": 0}
        except (ValueError, OSError, TypeError, KeyError, RuntimeError) as exc:
            details = {
                "error": str(exc)[:1000], "output_may_exist": root.exists(),
                "queue_may_exist": queue_path.exists(), "partial_output_preserved": True,
            }
            try:
                store.update(
                    "lip-sync-cutter", "run-failed",
                    lambda data: data.setdefault("tools", {}).update({
                        "lip-sync-cutter": {"status": "failed", "action": "run-failed",
                                            "updated_at": utc_now(), "details": details},
                    }),
                    details=details, expected_revision=started["revision"], allow_running=True,
                )
            except (ValueError, OSError, TypeError, KeyError):
                store.record("lip-sync-cutter", "recovery-required", "unknown", details, allow_running=True)
            raise
