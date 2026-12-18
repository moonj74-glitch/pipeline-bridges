# NOTES - Vibe Computer Code - 2026-12-18 - Item 4a job manifest

1. Date: 2026-12-18.
2. Name: Vibe Computer Code, the coding seat on Jason Moon's PC.
3. What changed:
   - Created local package/git main at `C:\Users\jason\api-programs\pipeline-bridges` (no remote, no commit, no push).
   - Added `.gitignore`, `README.md`, `pyproject.toml`.
   - Added `pipeline_bridges\__init__.py`, `__main__.py`, `paths.py`, `timeutils.py`, `job.py`, `adapters.py`, and `cli.py` under that root.
   - Added `tests\conftest.py`, `test_job.py`, `test_adapters.py`, and `test_cli.py`.
   - Added `devtools\smoke_real_sources.py` and the read-back report `devtools\real-source-smoke-2026-12-18.json`.
   - Filed this note in the package, at `C:\Users\jason\Dropbox\AAA - Music Videos\AI TESTS\01 Submissions\Vibe\NOTES - Vibe Computer Code - 2026-12-18 - Item 4a job manifest.md`, and in Google Drive `AI TESTS / 01 Submissions / Vibe` (active folder ID `1lI-beFFNDAU6qmd0Z4NPbKEdX9ESyqFO`).
4. Why: item 4(a), one per-song `job.json` read/written through bridge-mediated adapters for Shot List Maker, lyric-timer, draft-stills, offline-music-animator v1, and Lip Sync Studio. `manifest_type: aaa-song-pipeline` prevents collision with local-tape-transcriber's different `job.json`.
5. State left:
   - Signed manifest with input hashes, normalized unique shots and state, per-character face/mouth settings, timing review, outputs, tool paths, and append-only history. Manifest creation is atomic/exclusive; updates are locked and atomic. Tool execution is serialized, starts with `running`, and completes only against the started revision. Crashes/conflicts require explicit recovery; ordinary edits are refused while running.
   - Default `run` command is read-only and creates no lock file or process. Preview records source-hashed no-spend evidence and payload results. Local run is explicit. Paid shotlist/draft-stills execution remains disabled until 4(b), then requires preflight, Jason's per-run yes, estimate, and advisory ceiling. Lip Sync `--run` is explicitly refused until 4(d).
   - Result paths must match planned outputs and remain inside the song folder. New lyric/draft outputs and existing animator/queue inputs are enforced. Secret-like keys and common secret value patterns are refused; raw tool stdout/stderr is not persisted. Money fields are recursively labeled `reported_*_unverified`.
   - Verification actually run: `py -m pytest` → **29 passed**; `py -m pipeline_bridges run --help` → passed. Tests are hermetic with synthetic sources/fake processes. Separate `py devtools/smoke_real_sources.py --output ...` plan-only real-source smoke → passed and report read back as valid JSON with five tools, exact hashes, `PLAN_ONLY_NO_TOOL_PROCESS`, and `api_calls: 0`.
   - Three independent read-only review rounds completed. Their high/medium findings were addressed; the final round's unguarded Lip Sync path was closed with an explicit refusal and regression test, and its smoke-artifact finding was closed with the script/report above. No fourth review has run.
   - Initial fixture and smoke-import failures were corrected and are not counted as passes. No real song, real tool process, API call, render, paid run, or original media was touched. Pre-existing uncommitted files in other repos were preserved. `offline-music-animator-v2` was not modified.
6. Open:
   - Item 4(b) preflight, 4(c) `animation_timeline.json`, and 4(d) clip cutter/native Lip Sync queue plus renderer no-overwrite guard.
   - Real Lip Sync installed Python/.venv and approved mouth coordinates: DO NOT KNOW.
   - Start-only `.lrc` line ends/internal gaps require explicit Jason review before spend/sync.
   - `gpt-image-2` exact price: DO NOT KNOW; no paid run made.
   - PLAUD export path: DO NOT KNOW; RCC watch unrun.
   - Duplicate Google Drive `Vibe` folder (older ID `1xNWcevXPf302-HyhFuJalaeh6r-ostok`) remains unreconciled and untouched.
   - No commit/push was made; any remote/publication decision remains Jason's.

— Vibe Computer Code
