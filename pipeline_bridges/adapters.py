"""One-shot tool adapters sharing one job.json. Signed: Vibe Computer Code.

No watcher or background worker lives here. Execution is serialized per job,
pre-run state is recorded, and completion is revision-pinned. Paid execution is
fail-closed until preflight, explicit per-run approval, estimate, and ceiling.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from .job import JobStore, merge_shotlist, read_shotlist, utc_now
from .paths import approved_path, path_entry, sha256

TOOL_NAMES = ("shotlist", "lyric-timer", "draft-stills", "animator", "lipsync")
MIN_DRAFT_RESERVE_USD = 1e-9  # matches draft-stills' float-underflow guard; not a price
RECORD_NAMES = {
    "shotlist": "shotlist-maker",
    "lyric-timer": "lyric-timer",
    "draft-stills": "draft-stills",
    "animator": "offline-music-animator",
    "lipsync": "lip-sync-studio",
}
TOOL_PATH_KEYS = {
    "shotlist": "shotlist_maker",
    "lyric-timer": "lyric_timer",
    "draft-stills": "draft_stills",
    "animator": "offline_music_animator",
    "lipsync": "lip_sync_studio",
}


@dataclass
class ToolOptions:
    preview: bool = False
    run: bool = False
    approve_spend: bool = False
    spend_ceiling_usd: float | None = None
    only: list[int] | None = None
    reference: str | None = None
    words: bool = False
    window: int = 8
    threads: int = 2
    model: str | None = None
    quality: str | None = None
    monthly_cap: float | None = None
    estimate_per_image_usd: float | None = None
    style: str | None = None
    notes: str | None = None
    effort: str | None = None
    max_usd: float | None = None
    isolate: str | None = None
    hd: bool = False


@dataclass
class Command:
    tool: str
    record_name: str
    argv: list[str]
    cwd: Path
    paid: bool
    estimate_usd: float | None
    estimate_basis: str
    no_spend_evidence: dict

    def to_dict(self) -> dict:
        return {
            "tool": self.tool,
            "record_name": self.record_name,
            "argv": self.argv,
            "cwd": str(self.cwd),
            "paid": self.paid,
            "estimate_usd": self.estimate_usd,
            "estimate_basis": self.estimate_basis,
            "ceiling_comparison": "ADVISORY ONLY; underlying tool caps still apply",
            "no_spend_evidence": self.no_spend_evidence,
        }


@dataclass
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str


class ToolError(RuntimeError):
    """A tool failed; the job records the failure without raw output or credentials."""


class SubprocessRunner:
    """Headless local process runner; no shell and no environment recording."""

    def run(self, command: Command, timeout_seconds: int = 3600) -> ProcessResult:
        result = subprocess.run(
            command.argv,
            cwd=command.cwd,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return ProcessResult(result.returncode, result.stdout, result.stderr)


def _path(job: dict, section: str, key: str) -> str:
    value = job.get(section, {}).get(key)
    if isinstance(value, dict):
        value = value.get("path")
    if not value:
        raise ValueError(f"job.json.{section}.{key} is required for this tool")
    is_folder = key.endswith("_dir")
    # Inputs must exist now. Outputs are safety/type checked but may be new or
    # existing (for example a shotlist dry-run log directory).
    exists = True if section == "inputs" else None
    return str(approved_path(value, exists=exists, folder=is_folder))


def _output_path(
    job: dict,
    key: str,
    *,
    execution: bool,
    new: bool = False,
    folder: bool = False,
    must_exist: bool = False,
) -> str:
    value = job.get("outputs", {}).get(key)
    if isinstance(value, dict):
        value = value.get("path")
    if not value:
        raise ValueError(f"job.json.outputs.{key} is required for this tool")
    exists = True if must_exist and execution else (False if new and execution else None)
    return str(approved_path(value, exists=exists, folder=folder))


def _cwd(job: dict, tool: str) -> Path:
    key = TOOL_PATH_KEYS[tool]
    value = job.get("tool_paths", {}).get(key)
    if not value:
        raise ValueError(f"job.json.tool_paths.{key} is required")
    return approved_path(value, exists=True, folder=True)


def _executable(value: object, default: str, allowed_names: set[str]) -> str:
    text = str(value or default)
    if text.lower() in allowed_names:
        return text
    path = approved_path(text, exists=True)
    if path.name.lower() not in allowed_names:
        raise ValueError(f"Executable name is not allowlisted: {path.name}")
    return str(path)


def _python(job: dict) -> str:
    value = job.get("runtimes", {}).get("python")
    if value is None:
        return sys.executable  # Trusted interpreter already running this bridge.
    return _executable(value, sys.executable, {"python", "python.exe"})


def _node(job: dict) -> str:
    return _executable(job.get("runtimes", {}).get("node"), "node", {"node", "node.exe"})


def _source_evidence(cwd: Path, relative: str, needles: list[str], ordered: list[str] | None = None) -> dict:
    """Hash the exact local source supporting a no-spend/local-only claim."""
    path = approved_path(cwd / relative, exists=True)
    text = path.read_text(encoding="utf-8-sig")
    missing = [needle for needle in needles if needle not in text]
    if missing:
        raise ValueError(f"No-spend source verification failed for {path}: missing {missing}")
    if ordered:
        positions = [text.find(needle) for needle in ordered]
        if any(position < 0 for position in positions) or positions != sorted(positions):
            raise ValueError(f"No-spend source branch order changed in {path}; refusing to assume safety")
    return {
        "status": "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED",
        "path": str(path),
        "sha256": sha256(path),
        "checked_at": utc_now(),
        "note": "Source evidence only; no claim that the external tool was executed during this build",
    }


def _evidence(tool: str, cwd: Path) -> dict:
    if tool == "lyric-timer":
        evidence = _source_evidence(
            cwd, "lyric_timer/cli.py",
            ["local_files_only=True", "if not a.run:", "def transcribe", "t.approved(a.output, exists=False)", "t.exclusive(output, to_lrc(pairs))"],
        )
        evidence["overwrite_behavior"] = "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED: new exclusive LRC output"
        evidence["overwrite_evidence"] = dict(evidence)
        return evidence
    if tool == "draft-stills":
        evidence = _source_evidence(
            cwd, "draft_stills/cli.py",
            ['p.add_argument("--run"', "if not a.run:", "png, usage = call_image_api(prompt", "if dest.exists():", "manifest_path.write_text"],
            ["if not a.run:", "png, usage = call_image_api(prompt"],
        )
        evidence["preview_contract"] = "--run omitted; verified source returns before the image API call"
        evidence["overwrite_behavior"] = "BRIDGE_REQUIRES_NEW_FOLDER; current resume run-manifest rewrite is a labeled hazard"
        evidence["overwrite_evidence"] = {
            "status": "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED",
            "note": "Existing images are skipped, but manifest_path.write_text can rewrite run-manifest.json on resume; bridge refuses existing stills_dir for execution",
        }
        return evidence
    if tool == "shotlist":
        evidence = _source_evidence(
            cwd, "shotlist_maker/cli.py", ["if args.dry_run:", "client = cc.make_client()", "cc.next_version_path"],
            ["if args.dry_run:", "client = cc.make_client()"],
        )
        evidence["preview_contract"] = "--dry-run present; verified source returns before client creation"
        evidence["overwrite_behavior"] = "VERSIONED_OUTPUTS__DRY_RUN_LOG_APPEND_VERIFIED_FROM_SOURCE"
        evidence["overwrite_evidence"] = _source_evidence(
            cwd, "shotlist_maker/creditcore.py",
            ["def next_version_path", 'logging.FileHandler(log_file, encoding="utf-8")'],
        )
        return evidence
    if tool == "animator":
        evidence = _source_evidence(cwd, "animator.js", ["spawnSync(ffmpeg", "COPYFILE_EXCL", "function publish"])
        evidence["overwrite_behavior"] = "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED: COPYFILE_EXCL publish"
        evidence["overwrite_evidence"] = dict(evidence)
        return evidence
    evidence = _source_evidence(cwd, "lipsync/audio.py", ["def run_rhubarb", "def cut_segment", "def isolate_vocals"])
    evidence["overwrite_behavior"] = "DO NOT KNOW until item 4(d) native queue/no-overwrite guard lands"
    evidence["overwrite_evidence"] = {
        "status": "DO NOT KNOW",
        "note": "LSS v0.1 render.py currently uses ffmpeg -y; queue execution is not authorized by this adapter yet",
    }
    return evidence


def _draft_estimate(job: dict, options: ToolOptions) -> float | None:
    """Numeric total only from an explicit reserve; never invent $0.25/image."""
    reserve = options.estimate_per_image_usd
    if reserve is None:
        return None
    if isinstance(reserve, bool) or not isinstance(reserve, (int, float)) or not math.isfinite(reserve) or reserve < MIN_DRAFT_RESERVE_USD:
        raise ValueError(f"--estimate-per-image-usd must be finite and at least {MIN_DRAFT_RESERVE_USD}")
    wanted = {int(number) for number in options.only} if options.only else None
    # Use the same current shotlist file that preflight and the tool will read;
    # embedded job shots are only a fallback when no shotlist input exists yet.
    shots = read_shotlist(_path(job, "inputs", "shotlist"))["shots"] if job.get("inputs", {}).get("shotlist") else job.get("shots", [])
    count = sum(
        1 for shot in shots
        if str(shot.get("kind", "still")) != "lip_sync"
        and str(shot.get("image_prompt", "")).strip()
        and (wanted is None or int(shot["shot"]) in wanted)
    )
    return count * float(reserve)


def build_command(tool: str, job: dict, options: ToolOptions, *, for_run: bool) -> Command:
    if tool not in TOOL_NAMES:
        raise ValueError(f"Unknown tool {tool!r}; choose from {', '.join(TOOL_NAMES)}")
    record_name = RECORD_NAMES[tool]
    cwd = _cwd(job, tool)
    python = _python(job)
    evidence = _evidence(tool, cwd)
    paid = tool in ("shotlist", "draft-stills") and for_run

    if tool == "lyric-timer":
        argv = [
            python, "-m", "lyric_timer",
            "--audio", _path(job, "inputs", "audio"),
            "--lyrics", _path(job, "inputs", "lyrics"),
            "--output", _output_path(job, "lrc", execution=for_run or options.preview, new=True),
            "--json", "--window", str(options.window), "--threads", str(options.threads),
        ]
        if job.get("inputs", {}).get("vocal_stem"):
            argv += ["--stem", _path(job, "inputs", "vocal_stem")]
        if options.words:
            argv.append("--words")
        if for_run:
            argv.append("--run")
        return Command(tool, record_name, argv, cwd, False, 0.0, "Source-verified local Whisper; runtime not retested; API estimate $0", evidence)

    if tool == "draft-stills":
        argv = [
            python, "-m", "draft_stills",
            "--shotlist", _path(job, "inputs", "shotlist"),
            "--output", _output_path(job, "stills_dir", execution=for_run or options.preview, new=True, folder=True),
            "--json",
        ]
        if options.only:
            argv += ["--only", *[str(number) for number in options.only]]
        if options.reference:
            reference = str(approved_path(options.reference, exists=True, folder=True))
        elif job.get("inputs", {}).get("reference_dir"):
            reference = _path(job, "inputs", "reference_dir")
        else:
            reference = None
        if reference:
            argv += ["--reference", reference]
        if options.model:
            argv += ["--model", options.model]
        if options.quality:
            argv += ["--quality", options.quality]
        if options.monthly_cap is not None:
            argv += ["--monthly-cap", str(options.monthly_cap)]
        estimate = _draft_estimate(job, options)
        if options.estimate_per_image_usd is not None:
            argv += ["--estimate-per-image-usd", str(options.estimate_per_image_usd)]
        if for_run:
            argv.append("--run")
        basis = (
            "EXPLICIT USER CAP RESERVE x current image_prompt count; NOT a provider quote or proven upper bound; end frames excluded"
            if estimate is not None else
            "DO NOT KNOW: --estimate-per-image-usd is required; no $0.25 assumption is used; verified model price and ledger gates also apply"
        )
        return Command(
            tool, record_name, argv, cwd, paid, estimate, basis, evidence,
        )

    if tool == "shotlist":
        argv = [
            python, "-m", "shotlist_maker", "make",
            _path(job, "inputs", "lyrics"),
            "--out", _output_path(job, "shotlist_dir", execution=for_run or options.preview, folder=True),
            "--json",
        ]
        if job.get("inputs", {}).get("audio"):
            argv += ["--audio", _path(job, "inputs", "audio")]
        for flag, value in (
            ("--style", options.style), ("--notes", options.notes),
            ("--model", options.model), ("--effort", options.effort),
            ("--max-usd", options.max_usd), ("--monthly-cap", options.monthly_cap),
        ):
            if value is not None:
                argv += [flag, str(value)]
        if not for_run:
            argv.append("--dry-run")
        previous = job.get("tools", {}).get("shotlist-maker", {}).get("details", {})
        estimate = previous.get("max_usd_total") if isinstance(previous, dict) else None
        return Command(
            tool, record_name, argv, cwd, paid,
            float(estimate) if estimate is not None else None,
            "Use shotlist dry-run max_usd_total; no estimate is guessed before that preview",
            evidence,
        )

    if tool == "animator":
        argv = [_node(job), str(cwd / "animator.js"), _output_path(job, "animator_manifest", execution=for_run or options.preview, must_exist=True)]
        if not for_run:
            argv.append("--dry-run")
        return Command(tool, record_name, argv, cwd, False, 0.0, "Source-verified local FFmpeg/exclusive publish; runtime not retested; API estimate $0", evidence)

    argv = [python, "-m", "lipsync.queue", _output_path(job, "lipsync_queue", execution=for_run or options.preview, must_exist=True)]
    if for_run:
        raise ValueError("Lip Sync run execution is not authorized until the item 4(d) queue consumer and no-overwrite guard land")
    if options.isolate:
        argv += ["--isolate", options.isolate]
    if options.hd:
        argv.append("--1080")
    return Command(
        tool, record_name, argv, cwd, False, 0.0,
        "Source-verified local Rhubarb/FFmpeg; runtime not retested; separate test only, Jason review required",
        evidence,
    )


def _payload(result: ProcessResult, *, allow_text: bool = False) -> dict:
    text = result.stdout.strip()
    if not text:
        if allow_text:
            return {}
        raise ValueError("Tool returned no machine-readable JSON on stdout")
    try:
        value, end = json.JSONDecoder().raw_decode(text)
        if text[end:].strip():
            raise ValueError("unexpected text after JSON")
    except json.JSONDecodeError:
        if allow_text:
            return {
                "message_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "message_bytes": len(text),
                "note": "Raw stdout deliberately not recorded",
            }
        raise ValueError("Tool stdout was not a single JSON object")
    if not isinstance(value, dict):
        raise ValueError("Tool JSON result must be an object")
    return value


def _marked_payload(payload: dict) -> dict:
    """Recursively label tool-reported money fields as unverified."""
    names = {
        "spent_usd": "reported_spent_usd_unverified",
        "cost_usd": "reported_cost_usd_unverified",
        "month_usd": "reported_month_usd_unverified",
        "month_spent_usd": "reported_month_spent_usd_unverified",
    }

    def mark(value):
        if isinstance(value, dict):
            return {names.get(str(key), str(key)): mark(item) for key, item in value.items()}
        if isinstance(value, list):
            return [mark(item) for item in value]
        return value

    return mark(payload)


def _validate_payload(command: Command, payload: dict, for_run: bool) -> None:
    tool = command.tool
    if not for_run:
        if tool == "draft-stills" and (payload.get("mode") != "preview" or payload.get("api_calls") != 0):
            raise ValueError("Draft-stills preview did not prove zero API calls; treating it as failed")
        if tool == "shotlist" and payload.get("dry_run") is not True:
            raise ValueError("Shotlist preview did not report dry_run=true")
        if tool == "lyric-timer" and (payload.get("mode") != "preview" or payload.get("api_calls") != 0):
            raise ValueError("Lyric-timer preview did not prove zero API calls")
        if tool == "animator" and payload.get("mode") != "dry-run":
            raise ValueError("Animator preview did not report dry-run mode")
        if tool == "lipsync" and payload.get("mode") not in ("plan", "dry-run", "preview"):
            raise ValueError("Lip Sync preview did not report a no-render mode")
        return
    if tool == "lyric-timer" and (
        payload.get("mode") != "run" or payload.get("api_calls") != 0 or payload.get("local_only") is not True
    ):
        raise ValueError("Lyric-timer run did not prove local-only/zero-API execution")
    if tool == "draft-stills" and payload.get("mode") not in (None, "run"):
        raise ValueError("Draft-stills run returned an unexpected mode")
    if tool == "shotlist" and payload.get("dry_run") is True:
        raise ValueError("Shotlist paid run unexpectedly returned a dry-run report")


def _payload_status(command: Command, payload: dict, for_run: bool) -> str:
    if command.tool == "draft-stills" and for_run:
        failed = payload.get("failed", [])
        if failed:
            return "partial" if payload.get("saved") or payload.get("skipped_existing") else "failed"
    if command.tool == "shotlist" and for_run:
        songs = payload.get("songs", [])
        statuses = [song.get("status") for song in songs if isinstance(song, dict)]
        if any(status in ("failed", "held") for status in statuses):
            return "partial" if "written" in statuses else "failed"
    return "ok"


def _shotlist_import(command: Command, job: dict, payload: dict) -> dict:
    names = [
        name for song in payload.get("songs", []) if isinstance(song, dict)
        for name in song.get("files", []) if str(name).lower().endswith(".json")
    ]
    out_dir = approved_path(_path(job, "outputs", "shotlist_dir"), exists=None, folder=True)
    song_folder = approved_path(job["song_folder"], exists=True, folder=True)
    if not out_dir.is_relative_to(song_folder):
        raise ValueError(f"outputs.shotlist_dir escaped the song folder: {out_dir}")
    paths = []
    for name in names:
        candidate = Path(name)
        if not candidate.is_absolute():
            candidate = out_dir / candidate
        path = approved_path(candidate, exists=True)
        if not path.is_relative_to(out_dir):
            raise ValueError(f"Shotlist result escaped outputs.shotlist_dir: {path}")
        paths.append(path)
    if len(paths) != 1:
        raise ValueError(f"Expected exactly one new shotlist JSON under {out_dir}; found {len(paths)}")
    return read_shotlist(paths[0])


def _result_entry(
    data: dict,
    raw_path: str | os.PathLike[str],
    *,
    planned_key: str | None = None,
    folder: bool = False,
    planned_folder: bool | None = None,
    inside_planned: bool = False,
) -> dict:
    entry = path_entry(raw_path, folder=folder)
    path = Path(entry["path"])
    song_folder = approved_path(data["song_folder"], exists=True, folder=True)
    if not path.is_relative_to(song_folder):
        raise ValueError(f"Tool result escaped the song folder: {path}")
    if planned_key:
        planned = approved_path(
            _path(data, "outputs", planned_key),
            exists=None,
            folder=folder if planned_folder is None else planned_folder,
        )
        if inside_planned and not path.is_relative_to(planned):
            raise ValueError(f"Tool result escaped planned output {planned}: {path}")
        if not inside_planned and path != planned:
            raise ValueError(f"Tool result {path} does not match planned output {planned}")
    return entry


def _only_filter(command: Command) -> list[int] | None:
    """Read the exact --only filter from the bridge-built argv, if present."""
    if "--only" not in command.argv:
        return None
    start = command.argv.index("--only") + 1
    values: list[int] = []
    for value in command.argv[start:]:
        if value.startswith("--"):
            break
        values.append(int(value))
    return values or None


def _apply_success(
    data: dict,
    command: Command,
    payload: dict,
    for_run: bool,
    shotlist_import: dict | None = None,
) -> None:
    tool = command.tool
    if tool == "shotlist" and for_run:
        if shotlist_import is None:
            raise ValueError("Shotlist result was not verified before success recording")
        merge_shotlist(data, shotlist_import)
        data["outputs"]["shotlist"] = shotlist_import["entry"]["path"]
    elif tool == "lyric-timer" and for_run:
        output = payload.get("output") or _path(data, "outputs", "lrc")
        entry = _result_entry(data, output, planned_key="lrc")
        data["outputs"]["lrc"] = entry["path"]
        data["inputs"]["lrc"] = {
            **entry,
            "report": payload,
            "doubtful_lines": payload.get("doubtful_lines", []),
        }
        data["timing"].update({
            "reviewed": False, "reviewed_by": None, "reviewed_at": None,
            "review_note": None, "reviewed_lrc_sha256": None,
        })
    elif tool == "draft-stills":
        shotlist_entry = data.get("inputs", {}).get("shotlist") or {}
        shotlist_pin = {
            "shotlist_path": shotlist_entry.get("path"),
            "shotlist_sha256": shotlist_entry.get("sha256"),
        }
        if not for_run:
            data["tools"][command.record_name]["preview_plan"] = payload.get("plan", [])
            data["tools"][command.record_name]["preview_animation_handoff"] = payload.get("animation_handoff", [])
            data["tools"][command.record_name]["preview_shotlist_sha256"] = shotlist_pin["shotlist_sha256"]
            data["tools"][command.record_name]["preview_shotlist_path"] = shotlist_pin["shotlist_path"]
            data["tools"][command.record_name]["preview_only"] = _only_filter(command)
            return
        output = payload.get("output") or _path(data, "outputs", "stills_dir")
        output_entry = _result_entry(data, output, planned_key="stills_dir", folder=True)
        output_path = Path(output_entry["path"])
        manifest = output_path / "run-manifest.json"
        entry = _result_entry(
            data, manifest, planned_key="stills_dir", planned_folder=True, inside_planned=True,
        )
        data["outputs"]["stills_dir"] = output_entry["path"]
        data["inputs"]["stills_manifest"] = {
            **entry, "data": payload, **shotlist_pin, "only": _only_filter(command),
        }
        saved = set(payload.get("saved", []))
        skipped = set(payload.get("skipped_existing", []))
        failed = {row.get("shot") for row in payload.get("failed", []) if isinstance(row, dict)}
        for shot in data.get("shots", []):
            number = shot.get("shot")
            if number in saved:
                shot["status"] = "candidate"
            elif number in skipped:
                shot["status"] = "candidate_preexisting"
            elif number in failed:
                shot["status"] = "failed"
    elif tool == "animator" and for_run:
        render = _path(data, "outputs", "render")
        entry = _result_entry(data, render, planned_key="render")
        data["outputs"]["render"] = entry["path"]
        data["tools"][command.record_name]["render_sha256"] = entry["sha256"]
    elif tool == "lipsync" and for_run:
        result_path = payload.get("result_manifest") or data.get("outputs", {}).get("lipsync_result")
        if result_path:
            planned = "lipsync_result" if data.get("outputs", {}).get("lipsync_result") else None
            entry = _result_entry(data, result_path, planned_key=planned)
            data["outputs"]["lipsync_result"] = entry["path"]
            data["inputs"]["lipsync_result"] = {**entry, "data": payload}


def _record_failure(
    store: JobStore,
    command: Command,
    action: str,
    result: ProcessResult | None,
    started_revision: int,
    error: str,
) -> None:
    details = {
        "returncode": result.returncode if result else None,
        "command": command.argv,
        "error": error[:1000],
        "raw_stdout_stderr_recorded": False,
        "no_spend_evidence": command.no_spend_evidence,
    }

    def mutate(data: dict) -> None:
        data.setdefault("tools", {})[command.record_name] = {
            "status": "failed", "action": action + "-failed", "updated_at": utc_now(), "details": details,
        }

    try:
        store.update(
            command.record_name, action + "-failed", mutate,
            details=details, expected_revision=started_revision, allow_running=True,
        )
    except (ValueError, OSError):
        # A concurrent edit or credential-like error must not be overwritten or
        # copied into another record. Leave an explicit manual-recovery state.
        store.record(
            command.record_name, "recovery-required", "unknown",
            {"error": "Job changed or recording was refused during the run; verify outputs and logs manually"},
            allow_running=True,
        )


def _execute_locked(
    tool: str,
    store: JobStore,
    options: ToolOptions,
    runner: SubprocessRunner | None,
) -> dict:
    job = store.load()
    for_run = options.run
    if tool == "lipsync" and (for_run or options.preview):
        raise ValueError(
            "Lip Sync preview/run execution is not authorized until item 4(d) supplies the native queue, "
            "source-verified no-render preview, lipsync-run preflight wiring, and no-overwrite guard"
        )
    command = build_command(tool, job, options, for_run=for_run)
    running = [name for name, state in job.get("tools", {}).items() if isinstance(state, dict) and state.get("status") == "running"]
    if running:
        raise ValueError(f"Previous tool run is marked running: {', '.join(running)}; inspect and record recovery manually")

    preflight_report = None
    if command.paid:
        if not options.approve_spend:
            raise ValueError(
                f"SPEND STOP: {command.estimate_basis}. Estimated maximum ${command.estimate_usd}. "
                "Jason's explicit yes for this run is required before --approve-spend."
            )
        ceiling = options.spend_ceiling_usd
        if ceiling is None or not math.isfinite(ceiling) or ceiling <= 0:
            raise ValueError("Paid execution needs a positive --spend-ceiling-usd approved by Jason")
        if command.estimate_usd is None:
            raise ValueError("Paid execution needs a no-spend preview estimate first; DO NOT KNOW the maximum")
        if command.estimate_usd > ceiling:
            raise ValueError(f"Estimate ${command.estimate_usd} exceeds Jason's advisory ceiling ${ceiling}; nothing ran")
        try:
            from .preflight import preflight_job
        except ImportError as exc:
            raise ValueError("Paid execution is disabled until the item 4(b) preflight validator lands") from exc
        stage = "stills" if tool == "draft-stills" else "shotlist"
        report = preflight_job(job, stage=stage)
        if not report.get("ok"):
            def mark_preflight_stop(data: dict) -> None:
                data.setdefault("tools", {})[command.record_name] = {
                    "status": "preflight-stop", "action": "preflight-stop",
                    "updated_at": utc_now(), "details": {"preflight": report},
                }

            try:
                store.update(
                    command.record_name, "preflight-stop", mark_preflight_stop,
                    details={"preflight": report}, expected_revision=job["revision"],
                )
            except (ValueError, OSError) as exc:
                raise ValueError(f"Preflight failed and its stop audit could not be recorded; nothing ran: {exc}") from exc
            raise ValueError("Preflight failed; stop recorded and nothing ran: " + "; ".join(report.get("errors", [])))
        preflight_report = report

    action = "run" if for_run else "preview"
    started_details = {
        "command": command.argv,
        "estimate_usd": command.estimate_usd,
        "estimate_basis": command.estimate_basis,
        "advisory_ceiling_usd": options.spend_ceiling_usd,
        "approval_record": "Self-attested CLI flag only; Jason's direct yes must be verified outside this file" if command.paid else "Not a paid run",
        "no_spend_evidence": command.no_spend_evidence,
        "preflight": preflight_report,
    }

    def mark_running(data: dict) -> None:
        data.setdefault("tools", {})[command.record_name] = {
            "status": "running", "action": action + "-started", "updated_at": utc_now(), "details": started_details,
        }

    started_revision = job["revision"]
    result: ProcessResult | None = None
    try:
        started = store.update(
            command.record_name, action + "-started", mark_running,
            details=started_details, expected_revision=job["revision"],
        )
        started_revision = started["revision"]
        try:
            result = (runner or SubprocessRunner()).run(command)
        except Exception as exc:
            raise ValueError(f"Tool process raised {type(exc).__name__}; raw output not recorded") from exc
        payload = _payload(result, allow_text=(tool == "animator" and for_run))
        _validate_payload(command, payload, for_run)
        status = _payload_status(command, payload, for_run)
        if result.returncode != 0 and status == "ok":
            digest = hashlib.sha256(result.stderr.encode("utf-8")).hexdigest()
            raise ValueError(f"Tool exited {result.returncode}; stderr_sha256={digest}; raw stderr not recorded")
        imported = _shotlist_import(command, job, payload) if tool == "shotlist" and for_run else None
        marked = _marked_payload(payload)

        def mutate(data: dict) -> None:
            data.setdefault("tools", {})[command.record_name] = {
                "status": status, "action": action, "updated_at": utc_now(),
                "command": command.argv, "details": marked,
                "no_spend_evidence": command.no_spend_evidence,
            }
            _apply_success(data, command, marked, for_run, imported)

        updated = store.update(
            command.record_name, action, mutate,
            details={
                "returncode": result.returncode,
                "command": command.argv,
                "estimate_usd": command.estimate_usd,
                "reported_spent_usd_unverified": payload.get("spent_usd"),
                "status": status,
            },
            expected_revision=started_revision,
            allow_running=True,
        )
    except (ValueError, OSError, TypeError, KeyError) as exc:
        _record_failure(store, command, action, result, started_revision, str(exc))
        raise ToolError(f"{exc}; raw tool output was not persisted") from exc

    if status == "failed":
        raise ToolError("Tool reported failure; the failure and any reported outputs are recorded in job.json")
    return {
        "mode": action,
        "status": status,
        "command": command.to_dict(),
        "result": marked,
        "job_revision": updated["revision"],
    }


def execute_tool(
    tool: str,
    job_path: str | os.PathLike[str],
    options: ToolOptions | None = None,
    *,
    runner: SubprocessRunner | None = None,
) -> dict:
    options = options or ToolOptions()
    if options.preview and options.run:
        raise ValueError("Choose --preview or --run, not both")
    store = JobStore(job_path)
    if not options.preview and not options.run:
        job = store.load()
        command = build_command(tool, job, options, for_run=False)
        return {"mode": "plan", "status": "plan", "command": command.to_dict(), "job_revision": job["revision"], "writes": False}
    with store.execution_lock():
        return _execute_locked(tool, store, options, runner)
