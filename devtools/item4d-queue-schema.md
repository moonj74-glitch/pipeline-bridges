# Item 4(d) queue schema — Vibe Computer Code — 2026-12-18

## Queue file

`queue.json` is UTF-8 JSON, schema `aaa-lipsync-queue-v1`, signed_by `Vibe Computer Code`.

Top-level required fields:
- `schema`, `signed_by`, `created` (ISO time)
- `output_dir`: absolute existing cutter-created root folder
- `result_manifest`: absolute `output_dir/result-manifest.json`; must not exist before render
- `sources`: object containing `shotlist`, `lrc`, `audio`, and `vocal_stem`; each is `{path, sha256}` for current source bytes
- `entries`: nonempty array

Each entry required fields:
- `id`: unique safe folder name such as `S2_L1`
- `shot`: integer shot number; `line_index`: zero-based LRC line index; `text`: exact lyric line
- `song_start`, `song_end`: finite song-relative seconds, end > start
- `end_basis`: explicit string explaining next-start / explicit-final-end / containing-shot-end derivation
- `folder`: safe relative folder name equal to `id`, directly inside output_dir
- `local_start`: `0.0`; `local_end`: finite duration equal to song_end-song_start within 0.000001
- `files`: array of every regular file in that entry folder, each `{path, sha256, role}`. `path` is relative to output_dir and includes the entry folder. Roles include `shot_json`, `audio`, `vocal`, `lyrics`, `character`, `mouth`.
- `route`: `LIP_SYNC_STUDIO`
- `approval`: `TEST_ONLY__NOT_APPROVED`

Each entry folder is a native LSS shot folder containing:
- `shot.json` with `character: character.png`, `audio: song.wav`, `vocal: vocal.wav`, `lyrics: lyrics.txt`, `mouths_folder: mouths`, `start: 0`, `end: local_end`, mouth x/y/scale/anchor, output height 720/fps24/fit contain/background #000000, isolate_vocals off, head_bob.enabled false, blink.enabled false.
- `song.wav` and `vocal.wav`: exact-duration 48kHz stereo s16 cuts from source audio/vocal stem at song_start.
- `lyrics.txt`: exact entry text plus newline.
- `character.png` and `mouths/A.png` through `mouths/H.png` and `mouths/X.png` (MOUTH_SHAPES order from LSS).
- No `work` or `output` directory may exist before queue rendering.

Queue consumer validation:
- Strict schema and safe relative paths; no absolute/.. paths, symlinks/reparse points, duplicate IDs/files, unexpected files, or missing files.
- Verify every source and entry file hash before any render. Verify native `load_shot` for every entry and local start/end/duration.
- Require queue and result inside output_dir. Refuse any pre-existing entry `work`/`output` and any existing result manifest.
- `python -m lipsync.queue QUEUE --dry-run` creates nothing and returns JSON with mode `dry-run`, queue path/hash, `runtime_ready`, `missing_prerequisites`, `renders: 0`, `local_only: true`, `api_calls: 0`, and per-entry validation state.
- Actual run requires explicit `--approve-test` in addition to queue entry approval state. It renders sequentially, stops on first failure, never retries/deletes, and exclusively creates result-manifest.json. Validation failure before rendering creates no result. Actual result schema `aaa-lipsync-result-v1`, mode `run`, queue path/hash, completed/failed/not_run entries, result_manifest path, local_only/api_calls=0. Partial output is preserved for manual recovery.
- Pillow/Rhubarb imports must be lazy enough for dry-run to report missing prerequisites honestly. FFmpeg/ffprobe existence alone does not prove render readiness.

## Final implementation clarifications — Vibe Computer Code, 2026-12-18

- Result JSON uses `queue_path` (not `queue`) plus `queue_sha256`. `completed`, `failed`, and `not_run` are arrays of objects with `id`/`folder`; completed rows also carry `output`, `output_sha256`, `expected_frames`, and `expected_seconds`. The bridge requires stdout and the result manifest to match as parsed JSON and recomputes frame expectations from stored clip times.
- The cutter writes absolute source paths. The consumer also accepts relative source paths resolved against the queue file's folder. Source hashes are always verified.
- Queue rendering is fixed at the validated 720p/24 fps settings; there is no queue `--1080` override. The bridge refuses isolation/HD overrides. Any standalone `--isolate` override is explicit and reported, not inferred.
- Zero-frame clips are refused. Immediately before each render, the consumer re-verifies hashes and the exact entry file set so a newly appeared `cues_override.tsv` or other file is refused.
- `expected_frames`/`expected_seconds` are quantization expectations, not measured durations. Native rounding up can add up to half a frame of tail silence; this is not claimed to be sample-exact video duration.
- Dry-run tree-preservation evidence is scoped to the cutter queue root. Cross-tool smoke sets `PYTHONDONTWRITEBYTECODE=1` to avoid tool-repo bytecode writes.

— Vibe Computer Code
