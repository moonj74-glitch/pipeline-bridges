"""Synthetic fixtures only. Signed: Vibe Computer Code."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline_bridges.job import create_job


def shotlist_payload() -> dict:
    return {
        "meta": {"title": "Synthetic Song", "duration_text": "0:20", "made": "2026-12-18", "model": "fixture"},
        "warnings": [],
        "shot_list": {
            "song_title": "Synthetic Song",
            "sections": [{
                "section": "Verse", "start": "0:00", "end": "0:20", "lyrics": "First line\nSecond line",
                "shots": [
                    {
                        "shot": 1, "start": "0:00", "end": "0:10", "kind": "still",
                        "framing": "wide", "description": "Synthetic wide shot", "lyric_line": "First line",
                        "image_prompt": "A synthetic test image", "end_frame_prompt": "",
                        "motion_prompt": "", "notes": "",
                    },
                    {
                        "shot": 2, "start": "0:10", "end": "0:20", "kind": "lip_sync",
                        "framing": "front", "description": "Synthetic singer", "lyric_line": "Second line",
                        "image_prompt": "", "end_frame_prompt": "", "motion_prompt": "", "notes": "",
                    },
                ],
            }],
        },
    }


def _tool_paths(tmp_path: Path) -> dict:
    """Synthetic source tripwires; no real repository is read by the tests."""
    root = tmp_path / "synthetic-tools"
    files = {
        "lyric-timer/lyric_timer/cli.py": """# Signed: Vibe Computer Code
local_files_only=True
def transcribe(): pass
if not a.run:
    return 0
output = t.approved(a.output, exists=False)
t.exclusive(output, lrc_text)
""",
        "draft-stills/draft_stills/cli.py": """# Signed: Vibe Computer Code
p.add_argument(\"--run\", action=\"store_true\")
if not a.run:
    return 0
png, usage = call_image_api(prompt, key, a.size, refs, a.model, a.quality)
_exclusive_bytes(dest, png)
manifest_path.write_text(\"{}\")
""",
        "shotlist-maker/shotlist_maker/cli.py": """# Signed: Vibe Computer Code
if args.dry_run:
    return finish(0)
client = cc.make_client()
path = cc.next_version_path(folder, stem, ext)
""",
        "shotlist-maker/shotlist_maker/creditcore.py": """# Signed: Vibe Computer Code
def next_version_path(): pass
logging.FileHandler(log_file, encoding=\"utf-8\")
""",
        "offline-music-animator/animator.js": """// Signed: Vibe Computer Code
spawnSync(ffmpeg
COPYFILE_EXCL
function publish() {}
""",
        "lip-sync-studio/lipsync/audio.py": """# Signed: Vibe Computer Code
def _refuse_existing(): pass
def run_rhubarb(): pass
def cut_segment(): pass
def isolate_vocals(): pass
ffmpeg = \"-n\"
""",
        "lip-sync-studio/lipsync/queue.py": """# Signed: Vibe Computer Code
QUEUE_SCHEMA = \"aaa-lipsync-queue-v1\"
def runtime_missing(): pass
def run_queue(): pass
def _reverify_entry(): pass
manifest = open(result_manifest, \"x\")
""",
    }
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return {
        "lyric_timer": str(root / "lyric-timer"),
        "draft_stills": str(root / "draft-stills"),
        "shotlist_maker": str(root / "shotlist-maker"),
        "offline_music_animator": str(root / "offline-music-animator"),
        "lip_sync_studio": str(root / "lip-sync-studio"),
    }


@pytest.fixture
def song(tmp_path: Path) -> dict:
    folder = tmp_path / "Synthetic Song"
    folder.mkdir()
    audio = folder / "song.wav"
    audio.write_bytes(b"synthetic audio fixture; not probed by job init")
    lyrics = folder / "lyrics.txt"
    lyrics.write_text("First line\nSecond line\n", encoding="utf-8")
    shotlist = folder / "shotlist.json"
    shotlist.write_text(json.dumps(shotlist_payload()), encoding="utf-8")
    job = folder / "job.json"
    data = create_job(
        job_path=job, song_folder=folder, song_title=None,
        audio=audio, lyrics=lyrics, shotlist=shotlist,
        tool_paths=_tool_paths(tmp_path),
    )
    return {"folder": folder, "audio": audio, "lyrics": lyrics, "shotlist": shotlist, "job": job, "data": data}
