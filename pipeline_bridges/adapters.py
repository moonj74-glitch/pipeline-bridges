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

from . import SIGNED_BY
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
    approve_lipsync_test: bool = False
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
            errors="replace",  # a tool that worked must not count as broken over one odd character it printed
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
            ["local_files_only=True", "if not a.run:", "def transcribe", "t.approved(a.output, exists=False)", "t.exclusive(output, lrc_text)"],
        )
        evidence["overwrite_behavior"] = "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED: new exclusive LRC output"
        evidence["overwrite_evidence"] = dict(evidence)
        return evidence
    if tool == "draft-stills":
        evidence = _source_evidence(
            cwd, "draft_stills/cli.py",
            ['p.add_argument("--run"', "if not a.run:", "png, usage = call_image_api(prompt, key, a.size, refs, a.model, a.quality)", "_exclusive_bytes(dest, png"],
            ["if not a.run:", "png, usage = call_image_api(prompt"],
        )
        evidence["preview_contract"] = "--run omitted; verified source returns before the image API call"
        # Two known ways of writing run-manifest.json. Anything else is refused until someone has read it.
        source = approved_path(cwd / "draft_stills/cli.py", exists=True).read_text(encoding="utf-8-sig")
        if "_write_manifest(manifest_path, " in source and "manifest_path.write_text" not in source:
            evidence["overwrite_behavior"] = "BRIDGE_REQUIRES_NEW_FOLDER; a resumed run keeps the earlier manifest as run-manifest-N.json"
            note = "Existing images are skipped and an earlier run-manifest.json is renamed, not rewritten; bridge refuses existing stills_dir for execution"
        elif "manifest_path.write_text" in source:
            evidence["overwrite_behavior"] = "BRIDGE_REQUIRES_NEW_FOLDER; current resume run-manifest rewrite is a labeled hazard"
            note = "Existing images are skipped, but manifest_path.write_text can rewrite run-manifest.json on resume; bridge refuses existing stills_dir for execution"
        else:
            raise ValueError(f"No-spend source verification failed for {cwd / 'draft_stills/cli.py'}: how run-manifest.json is written is not recognized")
        evidence["overwrite_evidence"] = {"status": "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED", "note": note}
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
    evidence = _source_evidence(
        cwd, "lipsync/queue.py",
        ["QUEUE_SCHEMA = \"aaa-lipsync-queue-v1\"", "def runtime_missing", "def run_queue", "def _reverify_entry", "open(result_manifest, \"x\""],
    )
    native_guards = _source_evidence(
        cwd, "lipsync/audio.py",
        ["def run_rhubarb", "def cut_segment", "def isolate_vocals", "_refuse_existing", "\"-n\""],
    )
    evidence["preview_contract"] = "--dry-run validates every hash/native shot and creates nothing; runtime prerequisites are reported separately"
    evidence["overwrite_behavior"] = "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED: strict queue validation, per-entry reverify, exclusive result manifest, native FFmpeg -n guards"
    evidence["overwrite_evidence"] = {
        "status": "VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED",
        "queue": dict(evidence),
        "native_audio_guards": native_guards,
        "note": "Real render and live symlink/junction behavior remain DO NOT KNOW; source evidence is not runtime proof",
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


def _check_new_render(job: dict, manifest: Path) -> None:
    """The cut that will be recorded is the one this manifest makes, and it is not there yet."""
    render = Path(_output_path(job, "render", execution=True, new=True))
    try:
        target = json.loads(manifest.read_text(encoding="utf-8-sig")).get("output")
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"The animator manifest cannot be read: {manifest}") from exc
    if target and os.path.normcase(os.path.abspath(manifest.parent / str(target))) != os.path.normcase(str(render)):
        raise ValueError(f"The animator manifest makes {target}, but the job expects {render}; set outputs.render to the same file")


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
            "--title", str(job["song_title"]),  # or it would be called after the lyrics file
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
        # Only a preview made with these same choices can say what this run may cost.
        saved = job.get("tools", {}).get("shotlist-maker", {})
        same = saved.get("action") == "preview" and saved.get("command") == [*argv, "--dry-run"] \
            and (saved.get("no_spend_evidence") or {}).get("sha256") == evidence.get("sha256")  # and by this same program
        estimate = (saved.get("details") or {}).get("max_usd_total") if same else None
        if not for_run:
            argv.append("--dry-run")
        return Command(
            tool, record_name, argv, cwd, paid,
            float(estimate) if estimate is not None else None,
            "Use shotlist dry-run max_usd_total; no estimate is guessed before that preview",
            evidence,
        )

    if tool == "animator":
        argv = [_node(job), str(cwd / "animator.js"), _output_path(job, "animator_manifest", execution=for_run or options.preview, must_exist=True)]
        if for_run:
            _check_new_render(job, Path(argv[2]))
        else:
            argv.append("--dry-run")
        return Command(tool, record_name, argv, cwd, False, 0.0, "Source-verified local FFmpeg/exclusive publish; runtime not retested; API estimate $0", evidence)

    if options.isolate or options.hd:
        raise ValueError("Queue entries have fixed native shot settings; --isolate/--1080 overrides are not accepted")
    execution = for_run or options.preview
    root = Path(_output_path(job, "lipsync_dir", execution=execution, must_exist=True, folder=True))
    queue = Path(_output_path(job, "lipsync_queue", execution=execution, must_exist=True))
    result = Path(_output_path(job, "lipsync_result", execution=execution, new=True))
    if queue.parent != root or result.parent != root or queue.name != "queue.json" or result.name != "result-manifest.json":
        raise ValueError("Lip Sync outputs must be lipsync_dir/queue.json and lipsync_dir/result-manifest.json")
    argv = [python, "-m", "lipsync.queue", str(queue)]
    if for_run:
        if not options.approve_lipsync_test:
            raise ValueError("LIP SYNC TEST STOP: actual local rendering needs Jason's separate explicit yes and --approve-lipsync-test")
        argv.append("--approve-test")
    else:
        argv.append("--dry-run")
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
        "shared_month_counted_usd": "reported_shared_month_counted_usd_unverified",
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
        if tool == "lipsync":
            if (
                payload.get("mode") != "dry-run" or payload.get("renders") != 0
                or payload.get("local_only") is not True or payload.get("api_calls") != 0
            ):
                raise ValueError("Lip Sync preview did not prove dry-run/zero-render/local-only/zero-API execution")
            entries = payload.get("entries")
            if payload.get("ok") is not True or payload.get("valid") is not True:
                raise ValueError("Lip Sync preview did not report a valid queue")
            if not isinstance(entries, list) or not entries or any(not isinstance(row, dict) or row.get("valid") is not True for row in entries):
                raise ValueError("Lip Sync preview did not validate every queue entry")
            if not isinstance(payload.get("runtime_ready"), bool) or not isinstance(payload.get("missing_prerequisites"), list):
                raise ValueError("Lip Sync preview omitted honest runtime prerequisite reporting")
        return
    if tool == "lyric-timer" and (
        payload.get("mode") != "run" or payload.get("api_calls") != 0 or payload.get("local_only") is not True
    ):
        raise ValueError("Lyric-timer run did not prove local-only/zero-API execution")
    if tool == "draft-stills" and payload.get("mode") != "run":
        raise ValueError("Draft-stills run did not report mode=run")
    if tool == "lipsync" and (
        payload.get("schema") != "aaa-lipsync-result-v1"
        or payload.get("signed_by") != SIGNED_BY
        or payload.get("mode") != "run"
        or payload.get("local_only") is not True
        or payload.get("api_calls") != 0
        or not payload.get("result_manifest")
        or not payload.get("queue_path")
        or not payload.get("queue_sha256")
        or payload.get("result_manifest_created") is not True
        or not isinstance(payload.get("completed"), list)
        or not isinstance(payload.get("failed"), list)
        or not isinstance(payload.get("not_run"), list)
        or not isinstance(payload.get("renders"), int)
    ):
        raise ValueError("Lip Sync run returned an invalid local result contract")
    if tool == "shotlist" and payload.get("dry_run") is True:
        raise ValueError("Shotlist paid run unexpectedly returned a dry-run report")


def _payload_status(command: Command, payload: dict, for_run: bool) -> str:
    if command.tool == "draft-stills" and for_run:
        failed = payload.get("failed", [])
        if failed:
            return "partial" if payload.get("saved") or payload.get("skipped_existing") else "failed"
    if command.tool == "lipsync" and for_run:
        failed = payload.get("failed")
        completed = payload.get("completed")
        not_run = payload.get("not_run")
        if not isinstance(completed, list) or not isinstance(not_run, list):
            raise ValueError("Lip Sync result omitted completed/not_run arrays")
        if failed:
            return "partial" if completed else "failed"
        if not_run:
            return "partial" if completed else "failed"
    if command.tool == "shotlist" and for_run:
        songs = payload.get("songs", [])
        statuses = [song.get("status") for song in songs if isinstance(song, dict)]
        if any(status in ("failed", "held", "partly_written", "not_started") for status in statuses):
            return "partial" if "written" in statuses or "partly_written" in statuses else "failed"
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
        if not result_path:
            raise ValueError("Lip Sync result manifest path is required")
        entry = _result_entry(data, result_path, planned_key="lipsync_result")
        try:
            on_disk = json.loads(Path(entry["path"]).read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError(f"Lip Sync result manifest could not be read back: {exc}") from exc
        if on_disk != payload:
            raise ValueError("Lip Sync stdout result does not exactly match result-manifest.json")
        queue_path = approved_path(_path(data, "outputs", "lipsync_queue"), exists=True)
        if payload.get("queue_sha256") != sha256(queue_path):
            raise ValueError("Lip Sync result queue hash does not match the current queue")
        if Path(str(payload.get("queue_path", ""))).resolve() != queue_path.resolve():
            raise ValueError("Lip Sync result queue path does not match the planned queue")
        data["outputs"]["lipsync_result"] = entry["path"]
        data["inputs"]["lipsync_result"] = {**entry, "data": payload}

        def row_ids(rows: list, label: str) -> list[str]:
            ids = []
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
                    raise ValueError(f"Lip Sync {label} row has no valid id")
                ids.append(row["id"])
            return ids

        completed_rows = payload.get("completed", [])
        failed_rows = payload.get("failed", [])
        not_run_rows = payload.get("not_run", [])
        if len(failed_rows) > 1:
            raise ValueError("Lip Sync result reports more than one failure despite stop-on-first-failure")
        completed_ids = row_ids(completed_rows, "completed")
        failed_ids = row_ids(failed_rows, "failed")
        not_run_ids = row_ids(not_run_rows, "not_run")
        completed = set(completed_ids)
        failed_id = failed_ids[0] if failed_ids else None
        not_run = set(not_run_ids)
        reported = completed | not_run | ({failed_id} if failed_id else set())
        if (
            len(completed) != len(completed_ids) or len(not_run) != len(not_run_ids)
            or completed & not_run or (failed_id and failed_id in completed | not_run)
        ):
            raise ValueError("Lip Sync result entry states are duplicated or overlapping")
        clips = [clip for shot in data.get("shots", []) for clip in shot.get("clips", []) if isinstance(clip, dict)]
        known = {clip.get("queue_id"): clip for clip in clips}
        if len(known) != len(clips) or reported != set(known):
            raise ValueError("Lip Sync result does not account for every queued clip exactly once")

        root = approved_path(_path(data, "outputs", "lipsync_dir"), exists=True, folder=True)
        for row in completed_rows:
            clip = known[row["id"]]
            if row.get("folder") != clip.get("folder"):
                raise ValueError(f"Lip Sync completed row folder mismatch for {row['id']}")
            relative = Path(str(row.get("output", "")))
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Lip Sync completed row has an unsafe output path for {row['id']}")
            output = approved_path(root / relative, exists=True)
            entry_folder = approved_path(root / str(clip["folder"]), exists=True, folder=True)
            if not output.is_relative_to(entry_folder):
                raise ValueError(f"Lip Sync output escaped its entry folder for {row['id']}")
            if row.get("output_sha256") != sha256(output):
                raise ValueError(f"Lip Sync output hash mismatch for {row['id']}")
            frames = row.get("expected_frames")
            seconds = row.get("expected_seconds")
            if isinstance(frames, bool) or not isinstance(frames, int) or frames <= 0:
                raise ValueError(f"Lip Sync completed row has invalid expected_frames for {row['id']}")
            if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(f"Lip Sync completed row has invalid expected_seconds for {row['id']}")
            song_start = clip.get("song_start")
            song_end = clip.get("song_end")
            if (
                isinstance(song_start, bool) or not isinstance(song_start, (int, float)) or not math.isfinite(song_start)
                or isinstance(song_end, bool) or not isinstance(song_end, (int, float)) or not math.isfinite(song_end)
                or song_end <= song_start
            ):
                raise ValueError(f"Stored clip times are missing or invalid for {row['id']}")
            recomputed_frames = round((song_end - song_start) * 24)
            if frames != recomputed_frames or abs(seconds - recomputed_frames / 24) > 1e-6:
                raise ValueError(f"Lip Sync frame expectation does not match stored clip times for {row['id']}")
            clip.update({
                "status": "RENDERED__TEST_ONLY__NOT_APPROVED", "output": str(output),
                "output_sha256": row["output_sha256"], "expected_frames": frames,
                "expected_seconds": seconds,
                "duration_verification": "EXPECTED_WHOLE_FRAME_QUANTIZATION__NOT_MEASURED",
            })
        for shot in data.get("shots", []):
            matching = [clip for clip in shot.get("clips", []) if isinstance(clip, dict)]
            if not matching:
                continue
            for clip in matching:
                queue_id = clip.get("queue_id")
                if queue_id == failed_id:
                    clip["status"] = "RENDER_FAILED__PARTIAL_OUTPUT_PRESERVED"
                elif queue_id in not_run:
                    clip["status"] = "NOT_RUN__STOPPED_AFTER_FAILURE" if failed_id else "NOT_RUN"
            states = {clip["status"] for clip in matching}
            shot["status"] = (
                "lipsync_rendered_test_only_not_approved" if states == {"RENDERED__TEST_ONLY__NOT_APPROVED"}
                else "lipsync_failed" if "RENDER_FAILED__PARTIAL_OUTPUT_PRESERVED" in states
                else "lipsync_partial_or_not_run"
            )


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

    if tool == "lipsync" and (for_run or options.preview):
        from .preflight import preflight_job
        report = preflight_job(job, stage="lipsync-run")
        if not report.get("ok"):
            def mark_lipsync_stop(data: dict) -> None:
                data.setdefault("tools", {})[command.record_name] = {
                    "status": "preflight-stop", "action": "preflight-stop",
                    "updated_at": utc_now(), "details": {"preflight": report},
                }

            try:
                store.update(
                    command.record_name, "preflight-stop", mark_lipsync_stop,
                    details={"preflight": report}, expected_revision=job["revision"],
                )
            except (ValueError, OSError) as exc:
                raise ValueError(f"Lip Sync preflight failed and its stop audit could not be recorded; nothing ran: {exc}") from exc
            raise ValueError("Lip Sync preflight failed; stop recorded and nothing ran: " + "; ".join(report.get("errors", [])))
        preflight_report = report

    action = "run" if for_run else "preview"
    started_details = {
        "command": command.argv,
        "estimate_usd": command.estimate_usd,
        "estimate_basis": command.estimate_basis,
        "advisory_ceiling_usd": options.spend_ceiling_usd,
        "approval_record": "Self-attested CLI flag only; Jason's direct yes must be verified outside this file" if command.paid else "Not a paid run",
        "lipsync_test_approval": "Self-attested --approve-lipsync-test; Jason's separate direct yes must be verified outside this file" if tool == "lipsync" and for_run else "Not requested",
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
