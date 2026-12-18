# NOTES - Vibe Computer Code - 2026-12-18 - Item 4b preflight validator

1. Date: 2026-12-18.
2. Name: Vibe Computer Code, the coding seat on Jason Moon's PC.
3. What changed:
   - Added `C:\Users\jason\api-programs\pipeline-bridges\pipeline_bridges\preflight.py` and updated `job.py`, `adapters.py`, and `cli.py` in the same package.
   - Updated `C:\Users\jason\api-programs\pipeline-bridges\README.md` and hermetic tests under `C:\Users\jason\api-programs\pipeline-bridges\tests\` (`conftest.py`, `test_job.py`, `test_adapters.py`, `test_preflight.py`).
   - Added `C:\Users\jason\api-programs\pipeline-bridges\devtools\smoke_preflight.py`, `preflight-smoke-2026-12-18.json`, and `preflight-smoke-2026-12-18-final.json`.
   - Filed this note in the package, at `C:\Users\jason\Dropbox\AAA - Music Videos\AI TESTS\01 Submissions\Vibe\NOTES - Vibe Computer Code - 2026-12-18 - Item 4b preflight validator.md`, and in Google Drive `AI TESTS / 01 Submissions / Vibe` (active folder ID `1lI-beFFNDAU6qmd0Z4NPbKEdX9ESyqFO`).
4. Why: item 4(b), a fail-closed preflight before spend or sync: unique shot numbers, image prompts on non-lip-sync shots, face references on lip-sync shots, ordered/hash-fresh LRC with honest coverage limits, and stage-appropriate output overwrite refusal.
5. State left:
   - Stages are explicitly `shotlist`, `stills`, `timeline`, `lipsync`, `lipsync-run`, `animator`, and `spend`; misleading `all` was removed. `spend` combines only the Shot List Maker + draft-stills paid gates. `lipsync` requires new cutter directory/queue/result; `lipsync-run` treats existing queue/shot folders as inputs and requires a new result.
   - Missing or mismatched shotlist/LRC hashes fail closed. A current shotlist file is authoritative for tool-consumed fields; stale embedded prompts/timing cannot mask it. Embedded job metadata may still supply face/mouth settings, with the native-consumer assumption explicitly labeled for 4(d). Draft estimates read the same current file and compare kind case-insensitively; nulls normalize as empty/default, never the string `None`.
   - Jason's timing review stores `reviewed_lrc_sha256` and must match the current LRC bytes. Timing changes, imported duration changes, and new lyric-timer output clear review. Coverage is `SELF_ATTESTED...NOT_PROOF`; start-only LRC cannot prove internal gaps or line ends. Absent `last_line_end_seconds` leaves final end/tail DO NOT KNOW. Invalid timing values produce a failed report rather than crashing.
   - Lip Sync routing is default-hold: only frontal-allowlist framing without non-frontal keywords or an explicit `KLING`/`HOLD` route may enter the local separate-test lane. Unknown framing and three-quarter/profile/3/4/rear/OTS/silhouette indications hold for separate Kling review. This does not replace Jason's visual review.
   - Paid shotlist/draft-stills execution requires an `ok` preflight plus Jason's per-run approval, estimate, and advisory ceiling. A failed preflight writes `preflight-stop` before raising; tests prove no process, no `run-started`, and no `running` record. Initial generated shotlist content is explicitly UNVERIFIED until post-generation validation; a fake invalid generation records `run-failed`.
   - Lip Sync `--preview` and `--run` are both refused before process or job revision until 4(d) supplies the native queue, source-verified no-render preview, `lipsync-run` preflight wiring, and no-overwrite guard. Read-only planning remains available.
   - Verification actually run by Vibe Computer Code: `py -m pytest` → **54 passed in 17.55s**. Actual synthetic subprocess `py -m pipeline_bridges preflight --stage spend` → return 0, signed `ok: true`, no errors; final read-back report is `devtools/preflight-smoke-2026-12-18-final.json`.
   - Three independent read-only review rounds completed. Round-one high/medium findings were fixed; round two found no blocking/high but two medium residuals, which were then fixed; the focused final round confirmed both mediums closed and no new high/blocking regression. Reviewers did not execute the suite; the 54-pass and smoke results above are my executions.
   - Initial fixture failures and the first smoke script import failure were corrected and are not counted as passes. No real song, real tool process, API call, render, paid run, or original media was touched. No original was overwritten or deleted; `offline-music-animator-v2` and pre-existing uncommitted files in other repos were not modified.
6. Open:
   - Items 4(c) `animation_timeline.json` merger and 4(d) clip cutter/native Lip Sync queue plus renderer no-overwrite guard.
   - External-tool runtime and final overwrite exclusivity remain source-evidence-only unless separately tested. Real ffprobe PATH/custom-binary behavior is runtime-unverified; fake JSON/start-time branches are tested. Mouth coordinates are not checked against image pixels/dimensions; manual visual confirmation remains required.
   - Low residual limits: early spend-flag/ceiling refusals before preflight have no `spend-stop` history audit; refused executions can leave an empty `.run.lock` artifact; label-based routing cannot catch every misleading description and remains subject to Jason's visual review. Existing real manifests with nonconforming timing/hash types will be refused fail-closed at load; no real manifest was migrated in this item.
   - `gpt-image-2` exact price remains DO NOT KNOW; no paid run was made. Real Lip Sync Python/.venv and approved mouth coordinates remain DO NOT KNOW.
   - PLAUD export path remains DO NOT KNOW; RCC watch is unrun. Duplicate Drive `Vibe` folder (older ID `1xNWcevXPf302-HyhFuJalaeh6r-ostok`) remains untouched.
   - No commit or push was made; any remote/publication decision remains Jason's.

— Vibe Computer Code
