"""Plan-only real-source evidence smoke. Signed: Vibe Computer Code.

Builds commands against the real tool sources but never starts a tool process,
render, API call, watcher, timer, or real-song job. Synthetic inputs only.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline_bridges import SIGNED_BY
from pipeline_bridges.adapters import ToolOptions, build_command
from pipeline_bridges.job import JobStore, create_job, utc_now
from pipeline_bridges.paths import approved_path, exclusive_write_text

PAYLOAD = {
    "meta": {"title": "Source Smoke", "duration_text": "0:20"},
    "shot_list": {
        "song_title": "Source Smoke",
        "sections": [{
            "section": "Verse", "start": "0:00", "end": "0:20", "lyrics": "Line",
            "shots": [
                {
                    "shot": 1, "start": "0:00", "end": "0:10", "kind": "still",
                    "framing": "wide", "description": "synthetic", "lyric_line": "Line",
                    "image_prompt": "synthetic", "end_frame_prompt": "", "motion_prompt": "", "notes": "",
                },
                {
                    "shot": 2, "start": "0:10", "end": "0:20", "kind": "lip_sync",
                    "framing": "front", "description": "synthetic", "lyric_line": "Line",
                    "image_prompt": "", "end_frame_prompt": "", "motion_prompt": "", "notes": "",
                },
            ],
        }],
    },
}


def run(scratch: str) -> dict:
    scratch_path = approved_path(scratch, exists=True, folder=True)
    with tempfile.TemporaryDirectory(dir=scratch_path) as temporary:
        folder = Path(temporary) / "Source Smoke"
        folder.mkdir()
        audio = folder / "song.wav"
        audio.write_bytes(b"synthetic")
        lyrics = folder / "lyrics.txt"
        lyrics.write_text("Line\n", encoding="utf-8")
        shotlist = folder / "shotlist.json"
        shotlist.write_text(json.dumps(PAYLOAD), encoding="utf-8")
        job_path = folder / "job.json"
        create_job(
            job_path=job_path, song_folder=folder, song_title=None,
            audio=audio, lyrics=lyrics, shotlist=shotlist,
        )
        store = JobStore(job_path)
        for key, name in (
            ("lrc", "new.lrc"), ("stills_dir", "stills"), ("shotlist_dir", "shotlists"),
            ("animator_manifest", "animator.json"), ("render", "render.mp4"),
        ):
            store.set_output(key, folder / name)
        store.set_lipsync_dir(folder / "lipsync")
        (folder / "animator.json").write_text("{}", encoding="utf-8")
        (folder / "lipsync").mkdir()
        (folder / "lipsync" / "queue.json").write_text("{}", encoding="utf-8")
        job = store.load()
        tools = []
        for tool in ("shotlist", "lyric-timer", "draft-stills", "animator", "lipsync"):
            command = build_command(tool, job, ToolOptions(), for_run=False)
            tools.append({"tool": tool, "plan": command.to_dict()})
    return {
        "signed_by": SIGNED_BY,
        "generated_at": utc_now(),
        "mode": "PLAN_ONLY_NO_TOOL_PROCESS",
        "runtime_retested": False,
        "real_song_inputs": False,
        "api_calls": 0,
        "tools": tools,
        "note": "Source evidence and command planning only; external runtime behavior is not retested",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", default=r"C:\Users\jason\.vibe\scratch")
    parser.add_argument("--output", help="New JSON report path; refused if it exists")
    args = parser.parse_args()
    report = run(args.scratch)
    text = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if args.output:
        path = exclusive_write_text(args.output, text)
        print(json.dumps({"output": str(path), "signed_by": SIGNED_BY}))
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
