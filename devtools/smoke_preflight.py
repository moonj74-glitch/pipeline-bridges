"""Actual-module preflight smoke on synthetic files only. Signed: Vibe Computer Code.

No real song, tool repository, API, render, watcher, or spend is used.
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

SIGNED_BY = "Vibe Computer Code"


def write_wav(path: Path, seconds: float = 20.0, rate: int = 8000) -> None:
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(b"\0\0" * int(rate * seconds))


def main() -> dict:
    package = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="pipeline-bridges-preflight-smoke-") as temporary:
        folder = Path(temporary) / "Synthetic Song"
        folder.mkdir()
        audio = folder / "song.wav"
        write_wav(audio)
        lyrics = folder / "lyrics.txt"
        lyrics.write_text("First line\nSecond line\nOutro music\n", encoding="utf-8")
        lrc = folder / "song.lrc"
        lrc.write_text(
            "[00:00.00]First line\n[00:10.00]Second line\n[00:19.00]Outro music\n",
            encoding="utf-8",
        )
        shotlist = folder / "shotlist.json"
        shotlist.write_text(json.dumps({
            "meta": {"title": "Synthetic Song", "duration_text": "0:20"},
            "warnings": [],
            "shot_list": {
                "song_title": "Synthetic Song",
                "sections": [{
                    "section": "Verse",
                    "shots": [{
                        "shot": 1, "start": "0:00", "end": "0:20", "kind": "still",
                        "framing": "wide", "description": "Synthetic wide shot",
                        "lyric_line": "First line", "image_prompt": "A synthetic test image",
                        "end_frame_prompt": "", "motion_prompt": "", "notes": "",
                    }],
                }],
            },
        }), encoding="utf-8")
        job = folder / "job.json"
        create_job(
            job_path=job, song_folder=folder, song_title=None,
            audio=audio, lyrics=lyrics, shotlist=shotlist, lrc=lrc, duration_seconds=20,
        )
        store = JobStore(job)
        store.set_timing(
            duration_seconds=20, last_line_end_seconds=20,
            jason_review_note="Synthetic subprocess smoke only; not a real-song approval",
        )
        store.set_output("shotlist_dir", folder / "shotlists")
        store.set_output("stills_dir", folder / "stills")
        report_path = folder / "preflight-report.json"
        command = [
            sys.executable, "-m", "pipeline_bridges", "preflight",
            "--job", str(job), "--stage", "spend", "--output", str(report_path),
        ]
        completed = subprocess.run(
            command, cwd=package, capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        report = json.loads(report_path.read_text(encoding="utf-8")) if report_path.exists() else None
        summary = {
            "signed_by": SIGNED_BY,
            "date": "2026-12-18",
            "synthetic_only": True,
            "real_tool_or_api_or_spend": False,
            "command": "py -m pipeline_bridges preflight --stage spend (synthetic job)",
            "returncode": completed.returncode,
            "stderr_sha256": hashlib.sha256(completed.stderr.encode("utf-8")).hexdigest(),
            "report_created": report is not None,
            "report_ok": bool(report and report.get("ok")),
            "report_signed_by": report.get("signed_by") if report else None,
            "stage": report.get("stage") if report else None,
            "checks": sorted(report.get("checks", {})) if report else [],
            "errors": report.get("errors", []) if report else [completed.stderr],
        }
        if completed.returncode != 0 or not summary["report_ok"] or summary["report_signed_by"] != SIGNED_BY:
            raise RuntimeError(json.dumps(summary, indent=2))
        return summary


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
