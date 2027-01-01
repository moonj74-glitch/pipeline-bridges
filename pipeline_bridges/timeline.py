"""Merge shotlist, lyric-timer, and draft-stills state into a review timeline.

Signed: Vibe Computer Code. Read-only plan by default; exclusive local write on
an explicit run. No render, API, watcher, creative approval, or settings guesses.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from . import SCHEMA_VERSION, SIGNED_BY
from .job import JobStore, assert_no_secrets, utc_now
from .paths import approved_path, exclusive_write_text, path_entry, sha256
from .preflight import preflight_job
from .timeutils import parse_lrc, parse_time

TIMELINE_TYPE = "aaa-animation-timeline"
TOOL_RECORD = "animation-timeline"


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _entry_path(entry: dict) -> Path:
    if not isinstance(entry, dict) or not entry.get("path"):
        raise ValueError("A current input path is required")
    return approved_path(entry["path"], exists=True)


def _read_hashed_bytes(entry: dict) -> tuple[bytes, Path, str]:
    path = _entry_path(entry)
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    if not entry.get("sha256"):
        raise ValueError(f"Input hash is missing; freshness is DO NOT KNOW: {path}")
    if digest != entry["sha256"]:
        raise ValueError(f"Input changed since its job hash was pinned: {path}")
    return content, path, digest


def _read_hashed_json(entry: dict) -> tuple[dict, Path, str]:
    content, path, digest = _read_hashed_bytes(entry)
    value = json.loads(content.decode("utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value, path, digest


def _safe_filename(shot: object, index: int) -> str:
    """Match draft-stills core.py: enumeration index plus normalized shot id."""
    number = re.sub(r"[^\w-]+", "_", unicodedata.normalize("NFC", str(shot))).strip("_") or "shot"
    return f"{index:03d}_{number}.png"


def expected_animation_handoff(payload: dict) -> list[dict]:
    """All-shot end/motion inventory, including shots draft-stills skips."""
    rows = []
    for raw in _raw_shots(payload):
        end_prompt = raw.get("end_frame_prompt") or ""
        rows.append({"shot": raw.get("shot"), "kind": raw.get("kind", "still"),
                     "end_frame_prompt": end_prompt,
                     "motion_prompt": raw.get("motion_prompt") or "",
                     "end_frame_status": (
                         "NOT_GENERATED__ANIMATION_HANDOFF_REQUIRED"
                         if str(end_prompt).strip() else "NOT_APPLICABLE__NO_END_FRAME_PROMPT")})
    return rows


def expected_still_plan(payload: dict, only: list[int] | None = None) -> list[dict]:
    """Reproduce draft-stills' filtered prompt enumeration without calling it."""
    if only is not None and (
        not isinstance(only, list) or not only
        or any(not isinstance(value, int) or isinstance(value, bool) for value in only)
    ):
        raise ValueError("Draft-stills only filter must be null or a non-empty array of integer shot numbers")
    data = payload.get("shot_list", payload)
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list):
        raise ValueError("Not a Shot List Maker JSON (no sections)")
    rows: list[dict] = []
    for section in data["sections"]:
        if not isinstance(section, dict) or not isinstance(section.get("shots", []), list):
            raise ValueError("Invalid shotlist section")
        for shot in section.get("shots", []):
            if not isinstance(shot, dict):
                raise ValueError("Invalid shotlist shot")
            kind = shot.get("kind", "still")
            raw_prompt = shot.get("image_prompt")
            if raw_prompt is not None and not isinstance(raw_prompt, str):
                raise ValueError("image_prompt must be a string or null")
            prompt = (raw_prompt or "").strip()
            if not prompt:
                continue
            if kind == "hero_motion":
                prompt = f"Start frame for a motion shot. {prompt}"
            if kind == "lip_sync":
                continue
            end_prompt = shot.get("end_frame_prompt") or ""
            rows.append({"shot": shot.get("shot"), "kind": kind, "prompt": prompt,
                         "end_frame_prompt": end_prompt,
                         "motion_prompt": shot.get("motion_prompt") or "",
                         "end_frame_status": (
                             "NOT_GENERATED__ANIMATION_HANDOFF_REQUIRED"
                             if str(end_prompt).strip() else "NOT_APPLICABLE__NO_END_FRAME_PROMPT")})
    # Match draft-stills: source indices are assigned before --only filtering.
    for index, row in enumerate(rows, 1):
        row["source_index"] = index
    if only is not None:
        wanted = {str(value) for value in only}
        rows = [row for row in rows if str(row["shot"]) in wanted]
    for row in rows:
        row["file"] = _safe_filename(row["shot"], row["source_index"])
        del row["source_index"]
    return rows


def _raw_shots(payload: dict) -> list[dict]:
    data = payload.get("shot_list", payload)
    shots: list[dict] = []
    for section in data.get("sections", []):
        for shot in section.get("shots", []):
            shots.append({**shot, "__section": str(section.get("section") or "")})
    return shots


def _verify_shotlist_pin(record: dict, current: dict, *, preview: bool) -> list[int] | None:
    prefix = "preview_" if preview else ""
    pinned_hash = record.get(f"{prefix}shotlist_sha256")
    pinned_path = record.get(f"{prefix}shotlist_path")
    if not pinned_hash or pinned_hash != current.get("sha256"):
        raise ValueError("Draft-stills shotlist hash is missing or stale; timeline freshness is DO NOT KNOW")
    if not pinned_path or _entry_path({"path": pinned_path}) != _entry_path(current):
        raise ValueError("Draft-stills shotlist path does not match the current job input")
    filter_key = "preview_only" if preview else "only"
    if filter_key not in record:
        raise ValueError("Draft-stills full/partial shot filter is not recorded; merge scope is DO NOT KNOW")
    only = record[filter_key]
    if only is not None and (
        not isinstance(only, list) or not only
        or any(not isinstance(value, int) or isinstance(value, bool) for value in only)
    ):
        raise ValueError("Recorded draft-stills only filter is invalid")
    return only


def _preview_stills(job: dict, current_shotlist: dict, payload: dict) -> tuple[dict, dict]:
    state = job.get("tools", {}).get("draft-stills", {})
    plan = state.get("preview_plan")
    if not isinstance(plan, list):
        raise ValueError("Draft-stills preview plan is missing")
    only = _verify_shotlist_pin(state, current_shotlist, preview=True)
    expected = expected_still_plan(payload, only)
    if _canonical(plan) != _canonical(expected):
        raise ValueError("Draft-stills preview plan does not match the current shotlist prompt order; rerun preview")
    if _canonical(state.get("preview_animation_handoff")) != _canonical(expected_animation_handoff(payload)):
        raise ValueError("Draft-stills preview animation handoff is missing or stale; rerun preview")
    mapping = {
        row["shot"]: {
            "status": "planned_not_generated", "planned_file": row["file"],
            "file": None, "path": None, "sha256": None,
            "approval": "CANDIDATE_ONLY__NOT_APPROVED",
        }
        for row in expected
    }
    source = {
        "mode": "preview_plan", "manifest": None,
        "shotlist_sha256": current_shotlist["sha256"],
        "mapping_basis": "Explicit preview rows verified against current shotlist prompt order",
        "only": only,
        "scope": "FILTERED_SUBSET__OUTSIDE_SHOTS_NOT_EVALUATED" if only is not None else "FULL_CURRENT_PROMPT_SET",
        "generated_claim": False,
        "run_manifest_present": False,
        "provenance": "NO_GENERATED_FILE_CLAIM__PREVIEW_ONLY",
        "candidate_only": True,
    }
    return mapping, source


def _id_list(value: object, name: str) -> list[int]:
    if not isinstance(value, list) or any(not isinstance(item, int) or isinstance(item, bool) for item in value):
        raise ValueError(f"Draft-stills manifest {name} must be an array of integer shot numbers")
    return value


def _ordered_subset(values: list[int], expected_ids: list[int], name: str) -> None:
    if len(values) != len(set(values)) or any(value not in expected_ids for value in values):
        raise ValueError(f"Draft-stills manifest {name} has duplicate or unknown shot numbers")
    if values != [shot for shot in expected_ids if shot in values]:
        raise ValueError(f"Draft-stills manifest {name} is not in current prompt order")


def _run_stills(job: dict, current_shotlist: dict, payload: dict) -> tuple[dict, dict]:
    entry = job.get("inputs", {}).get("stills_manifest")
    if not isinstance(entry, dict):
        raise ValueError("Draft-stills run manifest input is missing")
    only = _verify_shotlist_pin(entry, current_shotlist, preview=False)
    expected = expected_still_plan(payload, only)
    manifest, manifest_path, digest = _read_hashed_json(entry)
    embedded = entry.get("data")
    if not isinstance(embedded, dict):
        raise ValueError("Bridge copy of the draft-stills result is missing; freshness is DO NOT KNOW")
    for key in ("generated_files", "saved", "skipped_existing", "failed", "shotlist"):
        if key not in manifest or _canonical(manifest.get(key)) != _canonical(embedded.get(key)):
            raise ValueError(f"Draft-stills manifest and bridge result disagree on {key}")
    expected_handoff = expected_animation_handoff(payload)
    if (_canonical(manifest.get("animation_handoff")) != _canonical(expected_handoff)
            or _canonical(embedded.get("animation_handoff")) != _canonical(expected_handoff)):
        raise ValueError("Draft-stills run animation handoff is missing, stale, or disagrees with the bridge")
    if _entry_path({"path": manifest.get("shotlist")}) != _entry_path(current_shotlist):
        raise ValueError("Draft-stills manifest was produced from a different shotlist path")

    configured = job.get("outputs", {}).get("stills_dir")
    if not configured:
        raise ValueError("outputs.stills_dir is required for a run-manifest merge")
    stills_dir = approved_path(configured, exists=True, folder=True)
    if stills_dir != manifest_path.parent:
        raise ValueError("Draft-stills manifest is outside outputs.stills_dir")

    expected_ids = [row["shot"] for row in expected]
    saved = _id_list(manifest.get("saved"), "saved")
    skipped = _id_list(manifest.get("skipped_existing"), "skipped_existing")
    failed_rows = manifest.get("failed")
    if not isinstance(failed_rows, list) or any(not isinstance(row, dict) for row in failed_rows):
        raise ValueError("Draft-stills manifest failed must be an array of objects")
    failed = _id_list([row.get("shot") for row in failed_rows], "failed")
    for name, values in (("saved", saved), ("skipped_existing", skipped), ("failed", failed)):
        _ordered_subset(values, expected_ids, name)
    if set(saved) & set(skipped) or set(saved) & set(failed) or set(skipped) & set(failed):
        raise ValueError("Draft-stills saved/skipped/failed shot sets overlap")
    generated = manifest.get("generated_files")
    expected_generated = [row["file"] for row in expected if row["shot"] in saved]
    if not isinstance(generated, list) or generated != expected_generated:
        raise ValueError("Draft-stills generated_files do not match saved shots in current prompt order")

    mapping: dict[int, dict] = {}
    for row in expected:
        number = row["shot"]
        candidate = stills_dir / row["file"]
        if number in saved or number in skipped:
            try:
                path = approved_path(candidate, exists=True)
            except FileNotFoundError as exc:
                raise ValueError(f"Draft-stills candidate file is missing for shot {number}: {row['file']}") from exc
            if path.parent != stills_dir:
                raise ValueError("Draft-stills result escaped outputs.stills_dir")
            entry = path_entry(path)
            mapping[number] = {
                "status": (
                    "candidate_present__run_saved__provenance_UNVERIFIED" if number in saved
                    else "candidate_preexisting__provenance_UNVERIFIED"
                ),
                "planned_file": row["file"], "file": row["file"],
                "path": entry["path"], "sha256": entry["sha256"],
                "approval": "CANDIDATE_ONLY__NOT_APPROVED",
            }
        else:
            # A failed or unlisted shot must not silently acquire a still claim.
            approved_path(candidate, exists=None)
            if candidate.exists():
                raise ValueError(f"Draft-stills manifest does not list shot {number}, but its planned file exists")
            mapping[number] = {
                "status": "failed__no_still_claimed" if number in failed else "DO_NOT_KNOW__unlisted_in_manifest",
                "planned_file": row["file"], "file": None, "path": None, "sha256": None,
                "approval": "CANDIDATE_ONLY__NOT_APPROVED",
            }
    allowed_names = {"run-manifest.json"} | {
        row["file"] for row in expected if row["shot"] in saved or row["shot"] in skipped
    } | {  # what the provider sent for a failed shot when it was not a usable picture; never claimed as a still
        row["file"] + ".unusable.tmp" for row in expected if row["shot"] in failed
    }
    for candidate in stills_dir.iterdir():
        if candidate.name not in allowed_names:
            raise ValueError(f"Unexpected entry in outputs.stills_dir; merge refuses unverified files: {candidate.name}")
    source = {
        "mode": "run_manifest",
        "manifest": {"path": str(manifest_path), "sha256": digest},
        "shotlist_sha256": current_shotlist["sha256"],
        "mapping_basis": "Saved/skipped/failed sets and generated_files verified against current prompt order",
        "only": only,
        "scope": "FILTERED_SUBSET__OUTSIDE_SHOTS_NOT_EVALUATED" if only is not None else "FULL_CURRENT_PROMPT_SET",
        "generated_claim": bool(saved),
        "run_manifest_present": True,
        "provenance": "CURRENT_BYTES_HASHED__GENERATION_PROVENANCE_UNVERIFIED",
        "candidate_only": True,
    }
    return mapping, source


def _same_report_line(report: dict, line: dict) -> bool:
    try:
        start = parse_time(report.get("start"))
    except ValueError:
        return False
    return (
        # lyric-timer reports milliseconds but writes centisecond LRC stamps.
        # Maximum quantization difference is 0.005s + 0.0005s; allow float epsilon.
        start is not None and abs(start - line["start"]) <= 0.0056
        and str(report.get("text", "")) == line["text"]
    )


def _text_list(value: object, name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise ValueError(f"{name} must be an array of strings")
    return value


def _confidence_lines(entry: dict, lines: list[dict]) -> tuple[list[dict], list[int]]:
    report = entry.get("report") if isinstance(entry.get("report"), dict) else {}
    report_lines = report.get("lines") if isinstance(report.get("lines"), list) else []
    if "lines" in report and not isinstance(report.get("lines"), list):
        raise ValueError("Lyric-timer report lines must be an array")
    doubtful_text = {
        text for text in _text_list(entry.get("doubtful_lines"), "inputs.lrc.doubtful_lines")
        + _text_list(report.get("doubtful_lines"), "lyric-timer doubtful_lines")
        if text
    }
    used: set[int] = set()
    result: list[dict] = []
    for index, line in enumerate(lines):
        match_index = None
        method = "UNMATCHED__DO_NOT_KNOW"
        if index < len(report_lines) and index not in used and isinstance(report_lines[index], dict) and _same_report_line(report_lines[index], line):
            match_index, method = index, "INDEX_AND_TEXT_START"
        else:
            for candidate, report in enumerate(report_lines):
                if candidate not in used and isinstance(report, dict) and _same_report_line(report, line):
                    match_index, method = candidate, "TEXT_START"
                    break
        report = report_lines[match_index] if match_index is not None else {}
        if match_index is not None:
            used.add(match_index)
        sources = []
        if report.get("doubtful"):
            sources.append("lyric_timer_report")
        if line["text"] in doubtful_text:
            sources.append("job_or_report_doubtful_lines")
        result.append({
            "source_line": line["source_line"], "start_seconds": line["start"],
            "text": line["text"], "stamp": report.get("stamp"),
            "score": report.get("score"), "doubtful": bool(sources),
            "doubtful_sources": sources, "confidence_match": method,
        })
    unmatched = [index for index in range(len(report_lines)) if index not in used]
    return result, unmatched


def _assign_lyrics(job: dict, lyrics: list[dict], lines: list[dict], shots: list[dict]) -> tuple[list[list[dict]], list[dict], list[str]]:
    warnings: list[str] = []
    derived: list[dict] = []
    explicit_final = job.get("timing", {}).get("last_line_end_seconds")
    for index, lyric in enumerate(lyrics):
        start = lines[index]["start"]
        next_start = lines[index + 1]["start"] if index + 1 < len(lines) else None
        end = None
        if next_start is not None and next_start > start:
            end, basis = next_start, "NEXT_LRC_START__DERIVED_NOT_MEASURED"
        elif next_start is not None:
            basis = "DO_NOT_KNOW__DUPLICATE_START"
        elif explicit_final is not None:
            if float(explicit_final) > start:
                end, basis = float(explicit_final), "EXPLICIT_FINAL_END__NOT_MEASURED"
            else:
                basis = "DO_NOT_KNOW__EXPLICIT_FINAL_END_NOT_AFTER_START"
        else:
            basis = "DO_NOT_KNOW__FINAL_LINE_END_ABSENT"
        derived.append({**lyric, "end_seconds": end, "end_basis": basis, "timing_doubtful": end is None})

    assigned: list[list[dict]] = [[] for _ in shots]
    unassigned: list[dict] = []
    for lyric in derived:
        start = lyric["start_seconds"]
        containing = [
            index for index, shot in enumerate(shots)
            if shot["start_seconds"] <= start < shot["end_seconds"]
        ]
        if not containing:
            unassigned.append({**lyric, "reason": "NO_CONTAINING_SHOT__DO_NOT_KNOW"})
            continue
        if len(containing) > 1:
            warnings.append(f"LRC source line {lyric['source_line']} overlaps multiple shots; first containing shot used and flagged")
            lyric["assignment_doubtful"] = True
        assigned[containing[0]].append(lyric)
    return assigned, unassigned, warnings


def _merge(job: dict, report: dict) -> dict:
    shotlist_entry = job.get("inputs", {}).get("shotlist")
    lrc_entry = job.get("inputs", {}).get("lrc")
    audio_entry = job.get("inputs", {}).get("audio")
    audio_path = _entry_path(audio_entry)
    audio_digest = sha256(audio_path)
    if not audio_entry.get("sha256") or audio_digest != audio_entry["sha256"]:
        raise ValueError("Audio changed or has no job hash; timeline freshness is DO NOT KNOW")
    payload, shotlist_path, shotlist_digest = _read_hashed_json(shotlist_entry)
    lrc_bytes, lrc_path, lrc_digest = _read_hashed_bytes(lrc_entry)
    lines = parse_lrc(lrc_bytes.decode("utf-8-sig"))
    if job.get("inputs", {}).get("stills_manifest"):
        still_mapping, stills_source = _run_stills(job, shotlist_entry, payload)
    else:
        still_mapping, stills_source = _preview_stills(job, shotlist_entry, payload)

    embedded = {shot.get("shot"): shot for shot in job.get("shots", [])}
    routes = {row.get("shot"): row for row in report.get("routes", [])}
    shots: list[dict] = []
    for raw in _raw_shots(payload):
        number = raw.get("shot")
        start = parse_time(raw.get("start"))
        end = parse_time(raw.get("end"))
        if start is None or end is None or end <= start:
            raise ValueError(f"Shot {number} has invalid timing")
        kind = raw.get("kind") or "still"
        normalized_kind = str(kind).lower()
        still = still_mapping.get(number, {
            "status": (
                "not_applicable_lip_sync" if normalized_kind == "lip_sync"
                else "not_evaluated__outside_recorded_only_filter" if stills_source.get("only") is not None
                else "no_generated_still"
            ),
            "planned_file": None, "file": None, "path": None, "sha256": None,
            "approval": "CANDIDATE_ONLY__NOT_APPROVED",
        })
        shots.append({
            "shot": number, "section": raw.get("__section", ""),
            "kind": kind, "kind_normalized": normalized_kind,
            "start": raw.get("start"), "end": raw.get("end"),
            "start_seconds": start, "end_seconds": end,
            "framing": raw.get("framing") or "", "description": raw.get("description") or "",
            "image_prompt": raw.get("image_prompt") or "",
            "end_frame_prompt": raw.get("end_frame_prompt") or "",
            "end_frame_status": (
                "NOT_GENERATED__ANIMATION_HANDOFF_REQUIRED"
                if str(raw.get("end_frame_prompt") or "").strip()
                else "NOT_APPLICABLE__NO_END_FRAME_PROMPT"
            ),
            "motion_prompt": raw.get("motion_prompt") or "",
            "job_status": embedded.get(number, {}).get("status", "DO_NOT_KNOW"),
            "lip_sync_route": routes.get(number),
            "stills": still, "lyrics": [],
        })

    lyrics, unmatched_report = _confidence_lines(lrc_entry, lines)
    assigned, unassigned, assignment_warnings = _assign_lyrics(job, lyrics, lines, shots)
    for shot, shot_lyrics in zip(shots, assigned):
        shot["lyrics"] = shot_lyrics
    timing = job.get("timing", {})
    reviewed = bool(
        timing.get("reviewed") is True and timing.get("reviewed_by") == "Jason Moon"
        and timing.get("reviewed_at") and timing.get("reviewed_lrc_sha256") == lrc_digest
    )
    report_lines = lrc_entry.get("report") if isinstance(lrc_entry.get("report"), dict) else {}
    word_mode = report_lines.get("word_timestamps")
    if not isinstance(word_mode, bool):
        word_mode = "DO NOT KNOW"
    warnings = list(report.get("warnings", [])) + assignment_warnings
    if unmatched_report:
        warnings.append(f"Lyric-timer report rows not matched to LRC bytes: {unmatched_report}")
    if unassigned:
        warnings.append(f"{len(unassigned)} LRC lines have no containing shot and remain unassigned")
    measured = report.get("checks", {}).get("audio_duration", {}).get("details", {})
    timeline = {
        "manifest_type": TIMELINE_TYPE, "schema_version": SCHEMA_VERSION,
        "signed_by": SIGNED_BY, "generated_at": utc_now(),
        "source_job_revision": job.get("revision"), "song_title": job.get("song_title"),
        "song_folder": job.get("song_folder"),
        "approval_state": "REVIEW_DRAFT__CANDIDATES_ONLY__NO_RENDER_AUTHORIZED",
        "audio": {"path": str(audio_path), "sha256": audio_digest},
        "shotlist": {"path": str(shotlist_path), "sha256": shotlist_digest},
        "lrc": {
            "path": str(lrc_path), "sha256": lrc_digest,
            "confidence_report_present": bool(report_lines),
            "word_timestamp_mode": word_mode,
            "word_level_times": "NOT_PRESENT_IN_SAVED_LRC_OR_REPORT__DO_NOT_KNOW",
        },
        "stills_source": stills_source,
        "timing": {
            "job_duration_seconds": timing.get("duration_seconds"),
            "measured_audio_duration_seconds": measured.get("seconds") if isinstance(measured, dict) else None,
            "review_status": "SELF_ATTESTED_JASON_REVIEW__HASH_MATCHED__NOT_PROOF" if reviewed else "REVIEW_REQUIRED",
            "reviewed_lrc_sha256": lrc_digest if reviewed else None,
            "line_end_basis": "NEXT_START_OR_EXPLICIT_FINAL_END_ONLY__NOT_MEASURED",
            "internal_gaps": "DO NOT KNOW from start-only LRC",
        },
        "shots": shots, "unassigned_lines": unassigned,
        "warnings": warnings,
        "unverified": list(report.get("unverified", [])) + [
            "Still images are candidates, never creative approval",
            "Line ends are derived boundaries unless explicitly recorded; internal gaps are DO NOT KNOW",
        ],
        "preflight": report,
        "animator_manifest": {
            "status": "NOT_GENERATED",
            "reason": "width, height, fps, output, zoom, and pan require Jason's creative inputs; none are invented here",
        },
    }
    assert_no_secrets(timeline)
    return timeline


def plan_timeline(job: dict, *, for_write: bool = False) -> dict:
    """Read-only merge; only an explicit write requires a new output path."""
    report = preflight_job(
        job, "timeline", timeline_output_mode="new" if for_write else "either",
    )
    if not report.get("ok"):
        raise ValueError("Timeline preflight failed: " + "; ".join(report.get("errors", [])))
    return _merge(job, report)


def execute_timeline(store: JobStore) -> dict:
    """Exclusively create the planned timeline and record its hash in job.json."""
    with store.execution_lock():
        job = store.load()
        running = [name for name, state in job.get("tools", {}).items() if isinstance(state, dict) and state.get("status") == "running"]
        if running:
            raise ValueError(f"Previous tool run is marked running: {', '.join(running)}")
        timeline = plan_timeline(job, for_write=True)
        output_raw = job.get("outputs", {}).get("animation_timeline")
        if not output_raw:
            raise ValueError("outputs.animation_timeline is required")
        output = approved_path(output_raw, exists=False)
        started = store.update(
            TOOL_RECORD, "run-started",
            lambda data: data.setdefault("tools", {}).update({
                TOOL_RECORD: {"status": "running", "action": "run-started", "updated_at": utc_now(), "details": {"output": str(output)}},
            }),
            details={"output": str(output), "source_job_revision": job["revision"]},
            expected_revision=job["revision"],
        )
        try:
            # Re-read and re-hash every input after the running revision is pinned,
            # immediately before the exclusive write; completion remains revision-pinned.
            timeline = plan_timeline(started, for_write=True)
            text = json.dumps(timeline, indent=2, ensure_ascii=False) + "\n"
            path = exclusive_write_text(output, text)
            digest = sha256(path)

            def complete(data: dict) -> None:
                data["outputs"]["animation_timeline"] = str(path)
                data.setdefault("tools", {})[TOOL_RECORD] = {
                    "status": "ok", "action": "run", "updated_at": utc_now(),
                    "details": {"output": str(path), "sha256": digest, "source_job_revision": started["revision"]},
                }

            updated = store.update(
                TOOL_RECORD, "run", complete,
                details={"output": str(path), "sha256": digest},
                expected_revision=started["revision"], allow_running=True,
            )
            return {
                "mode": "run", "status": "ok", "output": str(path),
                "sha256": digest, "job_revision": updated["revision"],
            }
        except (ValueError, OSError, TypeError, KeyError) as exc:
            details = {"error": str(exc)[:1000], "output_may_exist": output.exists()}
            try:
                store.update(
                    TOOL_RECORD, "run-failed",
                    lambda data: data.setdefault("tools", {}).update({
                        TOOL_RECORD: {"status": "failed", "action": "run-failed", "updated_at": utc_now(), "details": details},
                    }),
                    details=details, expected_revision=started["revision"], allow_running=True,
                )
            except (ValueError, OSError):
                store.record(TOOL_RECORD, "recovery-required", "unknown", details, allow_running=True)
            raise
