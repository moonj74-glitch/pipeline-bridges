"""Read-only, stage-specific pre-spend validation. Signed: Vibe Computer Code.

Start-only LRC files cannot prove line ends or internal gaps. Spend/sync stages
therefore require explicit Jason timing review instead of silently guessing.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import wave
from pathlib import Path

from . import SCHEMA_VERSION, SIGNED_BY
from .job import (
    assert_no_secrets,
    shot_face_reference,
    shot_mouth,
    shot_mouths_folder,
    utc_now,
    validate_job,
)
from .paths import IMAGE_EXTS, approved_path, path_entry, sha256
from .timeutils import parse_lrc, parse_time

STAGES = ("shotlist", "stills", "timeline", "lipsync", "lipsync-run", "animator", "spend")
KINDS = {"still", "still_with_moves", "hero_motion", "lip_sync", "title_card"}
MOUTH_SHAPES = tuple("ABCDEFGHX")
NON_FRONTAL = re.compile(
    r"three[- _]?quarter|3\s*/\s*4|profile|side[- _]?view|back[- _]?view|rear[- _]?view|"
    r"over[- _]?the[- _]?shoulder|\bOTS\b|silhouette",
    re.IGNORECASE,
)
FRONTAL = re.compile(r"\bfront(?:al)?\b|\bstraight[- _]?on\b", re.IGNORECASE)
REVIEW_STAGES = {"shotlist", "stills", "lipsync", "lipsync-run", "animator", "spend"}


def read_job_raw(path: str | os.PathLike[str]) -> dict:
    job_path = approved_path(path, exists=True)
    try:
        data = json.loads(job_path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid job.json: line {exc.lineno}, column {exc.colno}: {exc.msg}") from exc
    if not isinstance(data, dict):
        raise ValueError("job.json must contain an object")
    data["__preflight_job_path"] = str(job_path)
    return data


def _report(job: dict, stage: str) -> dict:
    return {
        "signed_by": SIGNED_BY,
        "schema_version": SCHEMA_VERSION,
        "generated_at": utc_now(),
        "stage": stage,
        "stage_scope": {
            "spend": "Combined shotlist + draft-stills paid gates only; not a claim that later-stage outputs exist",
            "lipsync": "Clip-cutter planning: new lipsync_dir, queue, and result",
            "lipsync-run": "Existing cutter queue/shot folders as inputs; new result only",
        }.get(stage, "Stage-specific local gate"),
        "job_path": job.get("__preflight_job_path"),
        "job_revision": job.get("revision"),
        "ok": False,
        "errors": [],
        "warnings": [],
        "unverified": [],
        "checks": {},
        "estimates": {},
        "routes": [],
    }


def _check(report: dict, name: str, ok: bool, details: object, *, error: str | None = None, warning: str | None = None) -> None:
    report["checks"][name] = {"ok": bool(ok), "details": details}
    if error:
        report["errors"].append(error)
    if warning:
        report["warnings"].append(warning)


def _input_path(job: dict, key: str, *, folder: bool = False) -> Path:
    value = job.get("inputs", {}).get(key)
    if isinstance(value, dict):
        value = value.get("path")
    if not value:
        raise ValueError(f"inputs.{key} is required")
    return approved_path(value, exists=True, folder=folder)


def _output_raw(job: dict, key: str) -> str:
    value = job.get("outputs", {}).get(key)
    if isinstance(value, dict):
        value = value.get("path")
    if not value:
        raise ValueError(f"outputs.{key} is required")
    return str(value)


def _output_path(job: dict, key: str, report: dict, *, mode: str, folder: bool = False) -> Path | None:
    try:
        raw = _output_raw(job, key)
        exists = {"new": False, "existing": True, "either": None}[mode]
        path = approved_path(raw, exists=exists, folder=folder)
        song_folder = approved_path(job["song_folder"], exists=True, folder=True)
        if not path.is_relative_to(song_folder):
            raise ValueError(f"outputs.{key} escapes the song folder: {path}")
        _check(report, f"output_{key}", True, {"path": str(path), "mode": mode})
        return path
    except (ValueError, OSError, KeyError) as exc:
        _check(report, f"output_{key}", False, {"key": key, "mode": mode}, error=str(exc))
        return None


def _raw_shots(job: dict, report: dict) -> tuple[list[dict], bool]:
    entry = job.get("inputs", {}).get("shotlist")
    if not entry:
        return list(job.get("shots", [])), False
    try:
        path = approved_path(entry.get("path"), exists=True)
        if not entry.get("sha256"):
            _check(report, "shotlist_hash", False, {"path": str(path)}, error="Shotlist hash is missing; freshness is DO NOT KNOW")
        elif sha256(path) != entry["sha256"]:
            _check(report, "shotlist_hash", False, {"path": str(path)}, error="Shotlist changed since job import; reimport and review before spend")
        else:
            _check(report, "shotlist_hash", True, {"path": str(path), "sha256": entry["sha256"]})
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        data = payload.get("shot_list", payload)
        shots = []
        for section in data.get("sections", []):
            for shot in section.get("shots", []):
                if isinstance(shot, dict):
                    shots.append({**shot, "__section": section.get("section", "")})
        return shots, True
    except (ValueError, OSError, json.JSONDecodeError, AttributeError) as exc:
        _check(report, "shotlist_read", False, {"entry": entry}, error=f"Could not read current shotlist: {exc}")
        return [], False


def _embedded(job: dict, number: object) -> dict:
    matches = [shot for shot in job.get("shots", []) if shot.get("shot") == number]
    return matches[0] if len(matches) == 1 else {}


def _face(job: dict, raw: dict, embedded: dict) -> str | None:
    direct = raw.get("face_reference") or embedded.get("face_reference")
    if direct:
        return str(direct)
    character = raw.get("character") or embedded.get("character")
    if character:
        value = job.get("characters", {}).get(str(character), {}).get("face_reference")
        return str(value) if value else None
    return None


def _shot_field(raw: dict, embedded: dict, key: str, current_file: bool):
    """A current shotlist file is authoritative for fields its tools consume."""
    if current_file:
        return raw.get(key)
    return raw.get(key, embedded.get(key))


def _first_shot_field(raw: dict, embedded: dict, keys: tuple[str, ...], current_file: bool):
    for key in keys:
        value = _shot_field(raw, embedded, key, current_file)
        if value is not None:
            return value
    return None


def _check_shots(job: dict, report: dict, *, required: bool, stage: str) -> None:
    shots, current = _raw_shots(job, report)
    if not shots:
        if required:
            _check(report, "shots_present", False, {"count": 0}, error="No shots available for preflight")
        else:
            _check(report, "shots_present", True, {"deferred": True}, warning="Shot-content checks deferred until a shotlist exists; draft-stills preflight will require them")
            report["unverified"].append("Initial generated shotlist content is UNVERIFIED until post-generation validation; any validation failure must be recorded after spend")
        return
    before = len(report["errors"])
    numbers: list[int] = []
    routes: list[dict] = []
    previous_end: float | None = None
    estimate_eligible = 0
    for raw in shots:
        embedded = _embedded(job, raw.get("shot"))
        number = raw.get("shot")
        label = f"Shot {number}"
        if not isinstance(number, int) or isinstance(number, bool):
            report["errors"].append(f"{label}: shot number is not an integer")
            continue
        numbers.append(number)
        # Tool-consumed kind is case-sensitive; reject variants before spend/merge.
        kind = str(_shot_field(raw, embedded, "kind", current) or "still")
        if kind not in KINDS:
            report["errors"].append(f"{label}: unknown kind {kind!r}")
        try:
            start = parse_time(_first_shot_field(raw, embedded, ("start", "start_seconds"), current))
            end = parse_time(_first_shot_field(raw, embedded, ("end", "end_seconds"), current))
            if start is None or end is None or end <= start:
                raise ValueError("end must be later than start")
            if previous_end is not None and abs(start - previous_end) > 0.5:
                report["warnings"].append(f"{label}: timing gap/overlap of {abs(start - previous_end):.3f}s needs review")
            previous_end = end
        except ValueError as exc:
            report["errors"].append(f"{label}: invalid timing: {exc}")
        prompt = str(_shot_field(raw, embedded, "image_prompt", current) or "").strip()
        if kind != "lip_sync" and not prompt:
            report["errors"].append(f"{label}: non-lip-sync shot has no image_prompt")
        elif kind != "lip_sync" and prompt:
            estimate_eligible += 1
        if kind == "hero_motion":
            if not str(_shot_field(raw, embedded, "end_frame_prompt", current) or "").strip():
                report["errors"].append(f"{label}: hero_motion has no end_frame_prompt owner")
            if not str(_shot_field(raw, embedded, "motion_prompt", current) or "").strip():
                report["errors"].append(f"{label}: hero_motion has no motion_prompt")
        if kind == "lip_sync":
            if not str(_shot_field(raw, embedded, "lyric_line", current) or "").strip():
                report["errors"].append(f"{label}: lip-sync shot has no lyric_line")
            face = _face(job, raw, embedded)
            if not face:
                report["errors"].append(f"{label}: lip-sync shot has no face reference")
            else:
                try:
                    face_path = approved_path(face, exists=True)
                    if face_path.suffix.lower() not in IMAGE_EXTS:
                        raise ValueError("face reference must be PNG/JPEG/WebP")
                except (ValueError, OSError) as exc:
                    report["errors"].append(f"{label}: invalid face reference: {exc}")
            framing = str(_shot_field(raw, embedded, "framing", current) or "")
            description = str(_shot_field(raw, embedded, "description", current) or "")
            route_text = framing + " " + description
            explicit_route = str(raw.get("lip_sync_route") or embedded.get("lip_sync_route") or "").strip().upper()
            explicit_hold = "KLING" in explicit_route or "HOLD" in explicit_route
            keyword_hold = bool(NON_FRONTAL.search(route_text))
            frontal = bool(FRONTAL.search(framing))
            local_allowed = frontal and not keyword_hold and not explicit_hold
            route = "LIP_SYNC_STUDIO_SEPARATE_TEST" if local_allowed else "KLING_REVIEW_REQUIRED"
            reason = (
                "EXPLICIT_HOLD" if explicit_hold else
                "NON_FRONTAL_KEYWORD" if keyword_hold else
                "FRONTAL_ALLOWLIST" if frontal else
                "UNKNOWN_FRAMING_DEFAULT_HOLD"
            )
            routes.append({
                "shot": number, "route": route, "reason": reason,
                "framing": framing, "description": description, "explicit_route": explicit_route or None,
            })
            if not local_allowed and stage in ("lipsync", "lipsync-run"):
                report["errors"].append(f"{label}: {reason}; no local Lip Sync queue entry is authorized without separate Kling review")
            elif not local_allowed:
                report["warnings"].append(f"{label}: {reason}; this stage does not authorize the local Lip Sync lane")
    duplicates = sorted({number for number in numbers if numbers.count(number) > 1})
    if duplicates:
        report["errors"].append(f"Duplicate shot numbers: {duplicates}")
    _check(report, "shot_numbers_unique", not duplicates, {"duplicates": duplicates})
    _check(report, "shot_content", len(report["errors"]) == before, {"shots": len(shots), "current_file": current})
    report["routes"].extend(routes)
    report["estimates"]["draft_stills_usd"] = None
    report["estimates"]["draft_stills_image_prompts"] = estimate_eligible
    report["estimates"]["draft_stills_basis"] = (
        "DO NOT KNOW until an explicit numeric --estimate-per-image-usd reserve is supplied; "
        "no $0.25 assumption; reserve is not a provider quote or proven upper bound; end frames excluded"
    )


def _timing_reviewed(job: dict, current_lrc_sha256: str) -> bool:
    timing = job.get("timing", {})
    return bool(
        timing.get("reviewed") is True
        and timing.get("reviewed_by") == "Jason Moon"
        and str(timing.get("review_note", "")).strip()
        and timing.get("reviewed_at")
        and timing.get("reviewed_lrc_sha256") == current_lrc_sha256
    )


def probe_duration(path: Path, job: dict) -> float:
    """Independently measure duration; WAV uses the standard library first."""
    if path.suffix.lower() == ".wav":
        try:
            with wave.open(str(path), "rb") as handle:
                rate = handle.getframerate()
                frames = handle.getnframes()
                if rate <= 0 or frames <= 0:
                    raise ValueError("WAV has no positive duration")
                return frames / rate
        except (wave.Error, EOFError):
            pass  # Compressed/other WAV forms fall through to ffprobe.
    runtime = str(job.get("runtimes", {}).get("ffprobe") or "ffprobe")
    if runtime.lower() not in ("ffprobe", "ffprobe.exe"):
        executable = approved_path(runtime, exists=True)
        if executable.name.lower() not in ("ffprobe", "ffprobe.exe"):
            raise ValueError("ffprobe runtime is not allowlisted")
        runtime = str(executable)
    result = subprocess.run(
        [runtime, "-v", "error", "-protocol_whitelist", "file,pipe", "-show_entries",
         "format=duration:stream=codec_type,duration,start_time", "-of", "json", str(path)],
        capture_output=True, text=True, errors="replace", timeout=30,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        digest = hashlib.sha256(result.stderr.encode("utf-8")).hexdigest()
        raise ValueError(f"ffprobe failed; stderr_sha256={digest}")
    try:
        data = json.loads(result.stdout)
        duration = float(data["format"]["duration"])
        streams = data.get("streams", [])
        if not any(stream.get("codec_type") == "audio" for stream in streams):
            raise ValueError("no audio stream")
        audio = next(stream for stream in streams if stream.get("codec_type") == "audio")
        if audio.get("duration") not in (None, "N/A"):
            duration = float(audio["duration"])
        if abs(float(audio.get("start_time", 0))) > 0.25:
            raise ValueError("audio start_time exceeds 250 ms")
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise ValueError(f"ffprobe returned no usable audio duration: {exc}") from exc
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Audio duration must be positive and finite")
    return duration


def _check_lrc(job: dict, report: dict, stage: str, duration_probe) -> None:
    entry = job.get("inputs", {}).get("lrc")
    if not entry:
        _check(report, "lrc_present", False, {"required": True}, error="inputs.lrc is required before this stage")
        return
    before = len(report["errors"])
    try:
        path = approved_path(entry.get("path"), exists=True)
        current_lrc_sha256 = sha256(path)
        if not entry.get("sha256"):
            report["errors"].append("LRC hash is missing; freshness is DO NOT KNOW")
        elif current_lrc_sha256 != entry["sha256"]:
            report["errors"].append("LRC changed since job record; timing review must be repeated")
        lines = parse_lrc(path.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError) as exc:
        _check(report, "lrc_read", False, {"entry": entry}, error=f"Could not read LRC: {exc}")
        return
    if not lines:
        report["errors"].append("LRC has no timed lines")
    backwards = [(a["source_line"], b["source_line"]) for a, b in zip(lines, lines[1:]) if b["start"] < a["start"]]
    if backwards:
        report["errors"].append(f"LRC timestamps go backwards at source line pairs {backwards}")
    duplicates = [(a["source_line"], b["source_line"]) for a, b in zip(lines, lines[1:]) if b["start"] == a["start"]]
    if duplicates and stage in ("lipsync", "lipsync-run"):
        report["errors"].append(f"LRC duplicate timestamps would create zero-length clips at {duplicates}")
    elif duplicates:
        report["warnings"].append(f"LRC duplicate timestamps need review at {duplicates}")
    _check(report, "lrc_time_order", not backwards, {"backwards": backwards, "duplicates": duplicates})

    duration = job.get("timing", {}).get("duration_seconds")
    try:
        audio = _input_path(job, "audio")
        measured = duration_probe(audio, job) if duration_probe else probe_duration(audio, job)
        if duration is not None and abs(float(duration) - measured) > 0.05:
            report["errors"].append(f"Job duration {duration}s does not match audio duration {measured:.3f}s")
        duration = measured
        _check(report, "audio_duration", True, {"seconds": measured})
    except (ValueError, OSError) as exc:
        report["errors"].append(f"Could not verify audio duration: {exc}")
        _check(report, "audio_duration", False, {"error": str(exc)})
    reviewed = _timing_reviewed(job, current_lrc_sha256)
    review_draft = stage == "timeline"
    if duration is not None and lines:
        first = lines[0]["start"]
        last = lines[-1]["start"]
        if first < 0 or last >= duration:
            report["errors"].append("LRC timestamps fall outside the song duration")
        raw_last_end = job.get("timing", {}).get("last_line_end_seconds")
        try:
            if raw_last_end is None:
                recorded_last_end = None
            elif isinstance(raw_last_end, bool):
                raise ValueError("boolean is not a number")
            else:
                recorded_last_end = float(raw_last_end)
                if not math.isfinite(recorded_last_end) or recorded_last_end <= 0:
                    raise ValueError("must be positive and finite")
        except (TypeError, ValueError) as exc:
            report["errors"].append(f"last_line_end_seconds is invalid: {exc}")
            recorded_last_end = None
        last_end = recorded_last_end if recorded_last_end is not None else duration
        if recorded_last_end is None:
            report["unverified"].append("Final LRC line end and tail coverage are DO NOT KNOW; song duration is only a review boundary, not a measured line end")
            if not reviewed and review_draft:
                report["warnings"].append("Final LRC line end is DO NOT KNOW; this timeline is an unreviewed review draft")
            elif not reviewed:
                report["errors"].append("Final LRC line end is DO NOT KNOW; record last_line_end_seconds or Jason's hash-bound review")
        if last_end < last:
            report["errors"].append("Derived last line end precedes the last LRC start")
        if last_end > duration + 0.05:
            report["errors"].append("Derived last line end exceeds the song duration")
        if first > 0.05:
            message = f"LRC coverage starts at {first:.3f}s, not at song start"
            if reviewed:
                report["warnings"].append(message + "; intro gap is covered by Jason's review note")
            elif review_draft:
                report["warnings"].append(message + "; unreviewed timeline draft only")
            else:
                report["errors"].append(message + "; add a timed intro/[Music] line or Jason's explicit review")
        if recorded_last_end is not None and last_end < duration - 0.05:
            message = f"Derived LRC coverage ends at {last_end:.3f}s before song end {duration:.3f}s"
            if reviewed:
                report["warnings"].append(message + "; outro gap is covered by Jason's review note")
            elif review_draft:
                report["warnings"].append(message + "; unreviewed timeline draft only")
            else:
                report["errors"].append(message + "; add a timed outro/[Music] line or Jason's explicit review")
        report["timing"] = {
            "line_count": len(lines),
            "first_start_seconds": first,
            "last_start_seconds": last,
            "derived_last_end_seconds": last_end,
            "recorded_last_end_seconds": recorded_last_end,
            "reviewed_lrc_sha256": current_lrc_sha256 if reviewed else None,
            "song_duration_seconds": duration,
            "end_basis": "EXPLICIT_LAST_LINE_END" if recorded_last_end is not None else "SONG_DURATION_ASSUMED_FOR_REVIEW_ONLY__NOT_MEASURED",
            "internal_gaps": "DO NOT KNOW from start-only LRC",
            "full_coverage": "SELF_ATTESTED_JASON_REVIEW__HASH_MATCHED__NOT_PROOF" if reviewed else "REVIEW_REQUIRED",
        }
    raw_doubtful = entry.get("doubtful_lines")
    if raw_doubtful is None:
        raw_doubtful = []
    if not isinstance(raw_doubtful, list) or any(not isinstance(text, str) for text in raw_doubtful):
        report["errors"].append("inputs.lrc.doubtful_lines must be an array of strings")
        raw_doubtful = []
    doubtful = list(raw_doubtful)
    report_value = entry.get("report") if isinstance(entry.get("report"), dict) else {}
    report_lines = report_value.get("lines", [])
    if not isinstance(report_lines, list):
        report["errors"].append("Lyric-timer report lines must be an array")
        report_lines = []
    doubtful.extend(row.get("text") for row in report_lines if isinstance(row, dict) and row.get("doubtful"))
    doubtful = [text for text in doubtful if text]
    if doubtful and not reviewed and review_draft:
        report["warnings"].append(f"{len(doubtful)} doubtful LRC lines need Jason's review; this timeline is a review draft only")
    elif doubtful and not reviewed:
        report["errors"].append(f"{len(doubtful)} doubtful LRC lines require Jason's review before spend/sync")
    elif doubtful:
        report["warnings"].append(f"{len(doubtful)} doubtful LRC lines are covered by the recorded Jason review note")
    if stage in REVIEW_STAGES and not reviewed:
        report["errors"].append("Start-only LRC full-song coverage and derived ends require Jason's explicit timing review before spend/sync")
    elif not reviewed:
        report["warnings"].append("Timeline is a review draft only; start-only LRC coverage is not yet approved")
    if not report_lines:
        report["unverified"].append("LRC confidence report is absent; doubtful-line status DO NOT KNOW")
    _check(report, "lrc_coverage", len(report["errors"]) == before, {"reviewed": reviewed, "doubtful_lines": len(doubtful)})


def _check_lipsync_assets(job: dict, report: dict) -> None:
    shots, current = _raw_shots(job, report)
    before = len(report["errors"])
    for raw in shots:
        embedded_for_kind = _embedded(job, raw.get("shot"))
        if str(_shot_field(raw, embedded_for_kind, "kind", current) or "") != "lip_sync":
            continue
        number = raw.get("shot")
        embedded = _embedded(job, number)
        mouth = raw.get("mouth") or shot_mouth(job, embedded)
        folder = raw.get("mouths_folder") or shot_mouths_folder(job, embedded)
        if not mouth or not folder:
            report["errors"].append(f"Shot {number}: manually confirmed mouth x/y and mouths_folder are required")
            continue
        try:
            x, y = float(mouth["x"]), float(mouth["y"])
            if not all(math.isfinite(value) and value >= 0 for value in (x, y)):
                raise ValueError("mouth x/y must be finite and non-negative")
            mouths = approved_path(folder, exists=True, folder=True)
            present = {path.stem.upper() for path in mouths.iterdir() if path.is_file() and path.suffix.lower() == ".png"}
            missing = [shape for shape in MOUTH_SHAPES if shape not in present]
            if missing:
                raise ValueError(f"missing mouth shapes {missing}")
        except (ValueError, OSError, KeyError, TypeError) as exc:
            report["errors"].append(f"Shot {number}: invalid mouth assets: {exc}")
    lip_sync_count = sum(
        1 for raw in shots
        if str(_shot_field(raw, _embedded(job, raw.get("shot")), "kind", current) or "") == "lip_sync"
    )
    if lip_sync_count:
        report["unverified"].append("Mouth coordinates are not validated against source-image dimensions or pixels; manual visual confirmation remains required")
        report["unverified"].append("Face/mouth metadata may come from embedded job.json; item 4(d) must verify the native cutter/queue consumes it or copies it into each shot folder")
    _check(report, "lipsync_assets", len(report["errors"]) == before, {"lip_sync_shots": lip_sync_count})


def _check_outputs(job: dict, report: dict, stage: str, *, timeline_output_mode: str = "new") -> None:
    if stage in ("shotlist", "spend"):
        _output_path(job, "shotlist_dir", report, mode="either", folder=True)
    if stage in ("stills", "spend"):
        _output_path(job, "stills_dir", report, mode="new", folder=True)
    if stage == "timeline":
        _output_path(job, "animation_timeline", report, mode=timeline_output_mode)
        has_manifest = bool(job.get("inputs", {}).get("stills_manifest"))
        has_plan = bool(job.get("tools", {}).get("draft-stills", {}).get("preview_plan"))
        _check(report, "stills_merge_input", has_manifest or has_plan, {"run_manifest": has_manifest, "preview_plan": has_plan}, error=None if has_manifest or has_plan else "timeline needs draft-stills run-manifest or preview plan")
    if stage in ("lipsync", "lipsync-run"):
        cutting = stage == "lipsync"
        _output_path(job, "lipsync_dir", report, mode="new" if cutting else "existing", folder=True)
        _output_path(job, "lipsync_queue", report, mode="new" if cutting else "existing")
        _output_path(job, "lipsync_result", report, mode="new")
        for key in ("audio", "vocal_stem"):
            try:
                _input_path(job, key)
                _check(report, f"input_{key}", True, {"required": True})
            except (ValueError, OSError) as exc:
                _check(report, f"input_{key}", False, {"required": True}, error=str(exc))
    if stage == "animator":
        _output_path(job, "animation_timeline", report, mode="existing")
        _output_path(job, "animator_manifest", report, mode="existing")
        render = _output_path(job, "render", report, mode="new")
        if render is not None:
            report["checks"]["output_render"]["details"]["runtime_guarantee"] = (
                "PLANNED PATH ONLY; tool-side COPYFILE_EXCL is source-verified, runtime-unverified; check-then-act is not exclusivity"
            )


def preflight_job(job: dict, stage: str = "spend", *, duration_probe=None, timeline_output_mode: str = "either") -> dict:
    """Return a read-only report; warnings do not fail, errors do."""
    if timeline_output_mode not in ("new", "either"):
        raise ValueError("timeline_output_mode must be new or either")
    if stage not in STAGES:
        raise ValueError(f"Unknown preflight stage {stage!r}; choose from {', '.join(STAGES)}")
    report = _report(job, stage)
    try:
        validate_job(job)
        _check(report, "job_schema", True, {"manifest_type": job.get("manifest_type")})
    except ValueError as exc:
        _check(report, "job_schema", False, {"error": str(exc)}, error=str(exc))
    try:
        _input_path(job, "audio")
        _check(report, "input_audio", True, {"required": True})
    except (ValueError, OSError) as exc:
        _check(report, "input_audio", False, {"required": True}, error=str(exc))
    if stage in ("shotlist", "spend"):
        try:
            _input_path(job, "lyrics")
            _check(report, "input_lyrics", True, {"required": True})
        except (ValueError, OSError) as exc:
            _check(report, "input_lyrics", False, {"required": True}, error=str(exc))
    _check_lrc(job, report, stage, duration_probe)
    _check_shots(job, report, required=stage != "shotlist", stage=stage)
    if stage in ("lipsync", "lipsync-run"):
        _check_lipsync_assets(job, report)
    _check_outputs(job, report, stage, timeline_output_mode=timeline_output_mode)
    previous = job.get("tools", {}).get("shotlist-maker", {}).get("details", {})
    estimate = previous.get("max_usd_total") if isinstance(previous, dict) else None
    report["estimates"]["shotlist_usd"] = estimate
    report["estimates"]["shotlist_basis"] = "Dry-run max_usd_total required; DO NOT KNOW before that preview" if estimate is None else "Reported dry-run maximum; runtime actual spend unverified"
    report["ok"] = not report["errors"]
    assert_no_secrets(report)
    return report
