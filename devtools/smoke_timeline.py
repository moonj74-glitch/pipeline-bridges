"""Actual-module timeline smoke on synthetic files only. Signed: Vibe Computer Code.

No real song, external tool, API, render, watcher, or spend is used.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]
if str(PACKAGE) not in sys.path:
    sys.path.insert(0, str(PACKAGE))

from pipeline_bridges.job import JobStore, create_job
from pipeline_bridges.paths import path_entry, sha256
from pipeline_bridges.timeline import expected_still_plan

SIGNED_BY = "Vibe Computer Code"


def write_wav(path: Path, seconds: float = 20.0, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\0\0" * int(rate * seconds))


def invoke(package: Path, job: Path, *extra: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pipeline_bridges", "timeline", "--job", str(job), *extra],
        cwd=package, capture_output=True, text=True, timeout=60,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def main() -> dict:
    with tempfile.TemporaryDirectory(prefix="pipeline-bridges-timeline-smoke-") as temporary:
        folder = Path(temporary) / "Synthetic Timeline Song"
        folder.mkdir()
        audio = folder / "song.wav"
        write_wav(audio)
        lyrics = folder / "lyrics.txt"
        lyrics.write_text("First line\nSecond line\nOutro music\n", encoding="utf-8")
        lrc = folder / "song.lrc"
        lrc.write_text(
            "[00:00.12]First line\n[00:10.12]Second line\n[00:19.75]Outro music\n",
            encoding="utf-8",
        )
        payload = {
            "meta": {"title": "Synthetic Timeline Song", "duration_text": "0:20"},
            "warnings": [],
            "shot_list": {
                "song_title": "Synthetic Timeline Song",
                "sections": [{
                    "section": "Verse",
                    "shots": [
                        {
                            "shot": 7, "start": "0:00", "end": "0:10", "kind": "hero_motion",
                            "framing": "wide", "description": "Synthetic first",
                            "image_prompt": "First synthetic prompt", "end_frame_prompt": "Owned end",
                            "motion_prompt": "Owned move", "lyric_line": "First line",
                        },
                        {
                            "shot": 3, "start": "0:10", "end": "0:20", "kind": "still",
                            "framing": "front", "description": "Synthetic second",
                            "image_prompt": "Second synthetic prompt", "end_frame_prompt": "",
                            "motion_prompt": "", "lyric_line": "Second line",
                        },
                    ],
                }],
            },
        }
        shotlist = folder / "shotlist.json"
        shotlist.write_text(json.dumps(payload), encoding="utf-8")
        job = folder / "job.json"
        output = folder / "animation_timeline.json"
        stills = folder / "stills"
        create_job(
            job_path=job, song_folder=folder, song_title=None,
            audio=audio, lyrics=lyrics, shotlist=shotlist, lrc=lrc, duration_seconds=20,
            stills_dir=stills,
        )
        store = JobStore(job)
        store.set_output("animation_timeline", output)
        report = {
            "mode": "run", "word_timestamps": True,
            "lines": [
                {"start": 0.123, "stamp": "00:00.12", "text": "First line", "score": 0.9, "doubtful": False},
                {"start": 10.123, "stamp": "00:10.12", "text": "Second line", "score": 0.4, "doubtful": True},
                {"start": 19.75, "stamp": "00:19.75", "text": "Outro music", "score": 0.8, "doubtful": False},
            ],
            "doubtful_lines": ["Second line"],
        }
        store.update(
            "smoke", "attach-lyric-report",
            lambda data: data["inputs"]["lrc"].update({
                "report": report, "doubtful_lines": ["Second line"],
            }),
        )
        store.set_timing(
            duration_seconds=20, last_line_end_seconds=20,
            jason_review_note="Synthetic timeline smoke only; not real-song approval",
        )

        plan = expected_still_plan(payload)
        stills.mkdir()
        for row in plan:
            (stills / row["file"]).write_bytes(f"synthetic candidate {row['shot']}".encode())
        manifest = {
            "generated": "2026-12-18T00:00:00Z", "model": "gpt-image-2",
            "size": "1536x1024", "quality": "medium",
            "shotlist": str(shotlist.resolve()),
            "generated_files": [row["file"] for row in plan],
            "saved": [7, 3], "skipped_existing": [], "failed": [],
            "note": "Candidates only; nothing is approved or used automatically.",
        }
        manifest_path = stills / "run-manifest.json"
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        store.set_output("stills_dir", stills, exists=True, folder=True)
        current = store.load()["inputs"]["shotlist"]
        entry = path_entry(manifest_path)
        store.update(
            "smoke", "attach-run-manifest",
            lambda data: data["inputs"].update({
                "stills_manifest": {
                    **entry, "data": {**manifest, "output": str(stills)},
                    "shotlist_path": current["path"], "shotlist_sha256": current["sha256"],
                    "only": None,
                },
            }),
        )

        planned = invoke(PACKAGE, job)
        planned_payload = json.loads(planned.stdout) if planned.returncode == 0 else {}
        if planned.returncode != 0 or planned_payload.get("writes") is not False or output.exists():
            raise RuntimeError(f"Plan smoke failed: {planned.returncode} {planned.stderr}")
        written = invoke(PACKAGE, job, "--run")
        written_payload = json.loads(written.stdout) if written.returncode == 0 else {}
        if written.returncode != 0 or not output.exists():
            raise RuntimeError(f"Write smoke failed: {written.returncode} {written.stderr}")
        original = output.read_bytes()
        timeline = json.loads(original)
        reinspected = invoke(PACKAGE, job)
        second = invoke(PACKAGE, job, "--run")
        data = store.load()
        file_map = {str(shot["shot"]): shot["stills"]["file"] for shot in timeline["shots"]}
        summary = {
            "signed_by": SIGNED_BY,
            "date": "2026-12-18",
            "synthetic_only": True,
            "real_tool_or_api_or_spend": False,
            "plan_returncode": planned.returncode,
            "run_returncode": written.returncode,
            "reinspect_returncode": reinspected.returncode,
            "second_run_returncode": second.returncode,
            "second_run_stderr_sha256": hashlib.sha256(second.stderr.encode("utf-8")).hexdigest(),
            "output_sha256": sha256(output),
            "recorded_sha256": written_payload.get("sha256"),
            "timeline_signed_by": timeline.get("signed_by"),
            "shot_file_map": file_map,
            "provenance": timeline["stills_source"].get("provenance"),
            "animator_manifest_status": timeline["animator_manifest"]["status"],
            "doubtful_second_line": timeline["shots"][1]["lyrics"][0]["doubtful"],
            "confidence_match": timeline["shots"][0]["lyrics"][0]["confidence_match"],
            "job_tool_status": data["tools"]["animation-timeline"]["status"],
            "job_revision": data["revision"],
            "original_unchanged_after_refused_second_run": output.read_bytes() == original,
            "errors": [],
        }
        expected_map = {"7": "001_7.png", "3": "002_3.png"}
        if not (
            written_payload.get("sha256") == summary["output_sha256"]
            and timeline.get("signed_by") == SIGNED_BY
            and file_map == expected_map
            and summary["doubtful_second_line"] is True
            and summary["confidence_match"] == "INDEX_AND_TEXT_START"
            and summary["animator_manifest_status"] == "NOT_GENERATED"
            and reinspected.returncode == 0
            and second.returncode == 2
            and summary["original_unchanged_after_refused_second_run"]
            and data["tools"]["animation-timeline"]["status"] == "ok"
        ):
            raise RuntimeError(json.dumps(summary, indent=2))
        return summary


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
