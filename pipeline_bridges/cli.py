"""Copy-paste command line for the local bridges. Signed: Vibe Computer Code."""

from __future__ import annotations

import argparse
import json
import sys

from .adapters import TOOL_NAMES, ToolError, ToolOptions, execute_tool
from .job import JobStore, create_job, utc_now
from .lipsync import execute_cut, plan_cut
from .motion import check_plan
from .paths import exclusive_write_text
from .preflight import STAGES, preflight_job, read_job_raw
from .timeline import execute_timeline, plan_timeline


def _print(value: object) -> None:
    try:
        print(json.dumps(value, indent=2, ensure_ascii=False))
    except UnicodeEncodeError:  # output sent to a file or another program on Windows; the work itself is done
        print(json.dumps(value, indent=2))


def _job_init(args: argparse.Namespace) -> dict:
    return create_job(
        job_path=args.job,
        song_folder=args.song_folder,
        song_title=args.song_title,
        audio=args.audio,
        lyrics=args.lyrics,
        vocal_stem=args.vocal_stem,
        shotlist=args.shotlist,
        lrc=args.lrc,
        reference_dir=args.reference_dir,
        duration_seconds=args.duration_seconds,
        stills_dir=args.stills_dir,
        lipsync_dir=args.lipsync_dir,
    )


def _job_show(args: argparse.Namespace) -> dict:
    return JobStore(args.job).load()


def _job_import(args: argparse.Namespace) -> dict:
    return JobStore(args.job).import_shotlist(args.shotlist)


def _job_input(args: argparse.Namespace) -> dict:
    return JobStore(args.job).set_input(args.key, args.path)


def _job_face(args: argparse.Namespace) -> dict:
    return JobStore(args.job).set_face(args.shot, args.path, args.character)


def _job_mouth(args: argparse.Namespace) -> dict:
    return JobStore(args.job).set_mouth(
        args.shot, args.x, args.y, args.mouths_folder,
        character=args.character, scale=args.scale, anchor=args.anchor,
    )


def _job_timing(args: argparse.Namespace) -> dict:
    return JobStore(args.job).set_timing(
        duration_seconds=args.duration_seconds,
        last_line_end_seconds=args.last_line_end_seconds,
        jason_review_note=args.jason_review_note,
    )


def _job_record(args: argparse.Namespace) -> dict:
    try:
        details = json.loads(args.details)
    except json.JSONDecodeError as exc:
        raise ValueError(f"--details must be a JSON object: {exc.msg}") from exc
    if not isinstance(details, dict):
        raise ValueError("--details must be a JSON object")
    return JobStore(args.job).record(
        args.tool, args.action, args.status, details, allow_running=args.allow_running,
    )


def _job_output(args: argparse.Namespace) -> dict:
    return JobStore(args.job).set_output(
        args.key, args.path, exists=args.exists, folder=args.folder,
    )


def _job_lipsync_dir(args: argparse.Namespace) -> dict:
    return JobStore(args.job).set_lipsync_dir(args.path)


def _lipsync_cut(args: argparse.Namespace) -> dict:
    store = JobStore(args.job)
    if args.run:
        return execute_cut(store)
    result = plan_cut(store.load())
    result["job_revision"] = store.load()["revision"]
    return result


def _run_tool(args: argparse.Namespace) -> dict:
    options = ToolOptions(
        preview=args.preview,
        run=args.run,
        approve_spend=args.approve_spend,
        approve_lipsync_test=args.approve_lipsync_test,
        spend_ceiling_usd=args.spend_ceiling_usd,
        only=args.only,
        reference=args.reference,
        words=args.words,
        window=args.window,
        threads=args.threads,
        model=args.model,
        quality=args.quality,
        monthly_cap=args.monthly_cap,
        estimate_per_image_usd=args.estimate_per_image_usd,
        style=args.style,
        notes=args.notes,
        effort=args.effort,
        max_usd=args.max_usd,
        isolate=args.isolate,
        hd=args.hd,
    )
    return execute_tool(args.tool, args.job, options)


def _preflight(args: argparse.Namespace) -> dict:
    job = read_job_raw(args.job)
    report = preflight_job(job, args.stage)
    output = None
    if args.output:
        text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        output = str(exclusive_write_text(args.output, text))
    if args.record:
        def mutate(data: dict) -> None:
            data.setdefault("tools", {})["preflight"] = {
                "status": "ok" if report["ok"] else "failed",
                "action": "validate",
                "updated_at": utc_now(),
                "details": {"report": report, "output": output},
            }

        JobStore(args.job).update(
            "preflight", "validate", mutate,
            details={"ok": report["ok"], "stage": args.stage, "output": output},
            expected_revision=job["revision"],
        )
    return {
        "status": "ok" if report["ok"] else "failed",
        "report": report,
        "output": output,
    }


def _timeline(args: argparse.Namespace) -> dict:
    store = JobStore(args.job)
    if args.run:
        return execute_timeline(store)
    job = store.load()
    return {
        "mode": "plan", "status": "ok", "writes": False,
        "job_revision": job["revision"], "timeline": plan_timeline(job),
    }


def _motion_check(args: argparse.Namespace) -> dict:
    with open(args.plan, encoding="utf-8-sig") as f:
        plan = json.load(f)
    report = check_plan(plan, verify_sources=not args.skip_source_hashes)
    report["status"] = "ok" if report["ok"] else "failed"
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pipeline-bridges",
        description="One-shot local song-job bridges. No watcher, timer, or background worker. Signed: Vibe Computer Code.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    job = commands.add_parser("job", help="Create and update the per-song job.json")
    job_commands = job.add_subparsers(dest="job_command", required=True)

    init = job_commands.add_parser("init", help="Exclusively create a new per-song job.json")
    init.add_argument("--job", required=True, help="New job.json path inside the song folder")
    init.add_argument("--song-folder", required=True)
    init.add_argument("--song-title")
    init.add_argument("--audio", required=True)
    init.add_argument("--lyrics", required=True)
    init.add_argument("--vocal-stem")
    init.add_argument("--shotlist")
    init.add_argument("--lrc")
    init.add_argument("--reference-dir", help="Existing approved storyboard reference folder")
    init.add_argument("--duration-seconds", type=float)
    init.add_argument("--stills-dir", help="New candidate-stills output folder")
    init.add_argument("--lipsync-dir", help="New lip-sync output folder")
    init.set_defaults(handler=_job_init)

    show = job_commands.add_parser("show", help="Read and validate job.json")
    show.add_argument("--job", required=True)
    show.set_defaults(handler=_job_show)

    imported = job_commands.add_parser("import-shotlist", help="Import shots while preserving job metadata")
    imported.add_argument("--job", required=True)
    imported.add_argument("--shotlist", required=True)
    imported.set_defaults(handler=_job_import)

    again = job_commands.add_parser("set-input", help="Name the lyrics or sound again after changing them on purpose; the timing needs a new review")
    again.add_argument("--job", required=True)
    again.add_argument("--key", choices=("audio", "vocal_stem", "lyrics"), required=True)
    again.add_argument("--path", required=True)
    again.set_defaults(handler=_job_input)

    face = job_commands.add_parser("set-face", help="Set an approved face reference on a lip-sync shot")
    face.add_argument("--job", required=True)
    face.add_argument("--shot", type=int, required=True)
    face.add_argument("--path", required=True)
    face.add_argument("--character", help="Reuse this reference for the named character")
    face.set_defaults(handler=_job_face)

    mouth = job_commands.add_parser("set-mouth", help="Set manually confirmed mouth pixels and mouth shapes")
    mouth.add_argument("--job", required=True)
    mouth.add_argument("--shot", type=int, required=True)
    mouth.add_argument("--x", type=float, required=True)
    mouth.add_argument("--y", type=float, required=True)
    mouth.add_argument("--mouths-folder", required=True)
    mouth.add_argument("--character", help="Reuse these settings for the named character")
    mouth.add_argument("--scale", type=float, default=1.0)
    mouth.add_argument("--anchor", choices=("center", "top-left"), default="center")
    mouth.set_defaults(handler=_job_mouth)

    timing = job_commands.add_parser("set-timing", help="Set duration/end or record Jason's explicit timing review")
    timing.add_argument("--job", required=True)
    timing.add_argument("--duration-seconds", type=float)
    timing.add_argument("--last-line-end-seconds", type=float)
    timing.add_argument("--jason-review-note", help="Jason's direct review note; never infer this from a tool result")
    timing.set_defaults(handler=_job_timing)

    record = job_commands.add_parser("record", help="Record one tool result in job.json")
    record.add_argument("--job", required=True)
    record.add_argument("--tool", required=True)
    record.add_argument("--action", required=True)
    record.add_argument("--status", required=True)
    record.add_argument("--details", default="{}", help="JSON object; credential fields are refused")
    record.add_argument("--allow-running", action="store_true", help="Recovery only after verifying no tool process is active")
    record.set_defaults(handler=_job_record)

    output = job_commands.add_parser("set-output", help="Set a planned or recorded tool output path")
    output.add_argument("--job", required=True)
    output.add_argument("--key", required=True)
    output.add_argument("--path", required=True)
    output.add_argument("--exists", action="store_true", help="Record an existing result instead of requiring a new path")
    output.add_argument("--folder", action=argparse.BooleanOptionalAction, default=None, help="Force folder/file validation with --folder/--no-folder (directory keys default to folder)")
    output.set_defaults(handler=_job_output)

    lipsync_dir = job_commands.add_parser("set-lipsync-dir", help="Plan a new cutter root and its contained queue/result paths")
    lipsync_dir.add_argument("--job", required=True)
    lipsync_dir.add_argument("--path", required=True, help="New lipsync directory; queue.json and result-manifest.json are derived inside it")
    lipsync_dir.set_defaults(handler=_job_lipsync_dir)

    preflight = commands.add_parser("preflight", help="Read-only stage validation before spend or sync")
    preflight.add_argument("--job", required=True)
    preflight.add_argument("--stage", choices=STAGES, default="spend")
    preflight.add_argument("--output", help="New JSON report path; refused if it exists")
    preflight.add_argument("--record", action="store_true", help="Also record the report in job.json; refused while a tool is running")
    preflight.set_defaults(handler=_preflight)

    timeline = commands.add_parser("timeline", help="Merge lyric-timer and draft-stills into a review timeline")
    timeline.add_argument("--job", required=True)
    timeline.add_argument("--run", action="store_true", help="Exclusively create the new timeline and record its hash")
    timeline.set_defaults(handler=_timeline)

    cut = commands.add_parser("lipsync-cut", help="Plan or exclusively cut LRC/vocal clips and write a Lip Sync Studio queue")
    cut.add_argument("--job", required=True)
    cut.add_argument("--run", action="store_true", help="Create the new cutter directory, clips, and queue after preflight")
    cut.set_defaults(handler=_lipsync_cut)

    motion = commands.add_parser("motion-check", help="Read-only check of a real-motion plan (I2 rules, frame timebase, source hashes)")
    motion.add_argument("--plan", required=True)
    motion.add_argument("--skip-source-hashes", action="store_true",
                        help="Check the plan only; do not read the source files")
    motion.set_defaults(handler=_motion_check)

    run = commands.add_parser("run", help="Plan, preview, or explicitly run one tool through job.json")
    run.add_argument("--tool", choices=TOOL_NAMES, required=True)
    run.add_argument("--job", required=True)
    mode = run.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="Run only the tool's no-spend preview and record it")
    mode.add_argument("--run", action="store_true", help="Explicitly execute; paid tools also need spend approval")
    run.add_argument("--approve-spend", action="store_true", help="Only after Jason's explicit yes for this exact run and estimate")
    run.add_argument("--approve-lipsync-test", action="store_true", help="Only after Jason's separate explicit yes for this local test render; never inferred")
    run.add_argument("--spend-ceiling-usd", type=float)
    run.add_argument("--only", type=int, nargs="*")
    run.add_argument("--reference")
    run.add_argument("--words", action="store_true")
    run.add_argument("--window", type=int, default=8)
    run.add_argument("--threads", type=int, default=2)
    run.add_argument("--model")
    run.add_argument("--quality")
    run.add_argument("--monthly-cap", type=float)
    run.add_argument("--estimate-per-image-usd", type=float,
                     help="Explicit numeric cap reserve per draft image; not a provider quote or proven upper bound")
    run.add_argument("--style")
    run.add_argument("--notes")
    run.add_argument("--effort")
    run.add_argument("--max-usd", type=float)
    run.add_argument("--isolate", choices=("auto", "on", "off"))
    run.add_argument("--hd", action="store_true")
    run.set_defaults(handler=_run_tool)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        result = args.handler(args)
        _print(result)
        if isinstance(result, dict) and result.get("status") in ("partial", "failed"):
            return 1
        return 0
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, ToolError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
