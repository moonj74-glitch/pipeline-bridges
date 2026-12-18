# AAA Pipeline Bridges

Signed: **Vibe Computer Code**, the coding seat on Jason Moon's PC.

One-shot, local bridge code for Jason Moon's 2026-12-18 item 4. This package does not start a watcher, timer, background worker, production job, paid API call, or render by itself. `offline-music-animator-v2` is read-only and is not modified.

## Item 4(a): per-song `job.json`

The manifest is explicitly marked `"manifest_type": "aaa-song-pipeline"` so it cannot be confused with local-tape-transcriber's different `job.json`. It records approved input paths and hashes, normalized shots and their state, per-character face references and manually confirmed mouth settings, timing review, tool paths, outputs, and append-only history. Manifest writes are locked and atomic; tool execution is serialized per job, starts with a `running` record, and completes only against the same revision. A crash or concurrent edit leaves a manual-recovery state rather than a silent success. Credential-like keys and common secret value patterns are refused.

The job file is intentionally mutable state. Bridge-created files use exclusive creation; external tools have their own write behavior, which is source-checked and labeled rather than assumed. No original is intentionally overwritten or deleted. Integration is **bridge-mediated**: tools are invoked through this package so they read and update the same song manifest. Legacy direct CLIs are not claimed to have native `job.json` support.

### Create and inspect a synthetic or expressly approved song job

```powershell
py -m pipeline_bridges job init --job "C:\Users\jason\Path\Song\job.json" --song-folder "C:\Users\jason\Path\Song" --audio "C:\Users\jason\Path\Song\02 Audio\Song.wav" --lyrics "C:\Users\jason\Path\Song\04 Cues\Song.txt" --vocal-stem "C:\Users\jason\Path\Song\02 Audio\Song vocal.wav" --shotlist "C:\Users\jason\Path\Song\04 Cues\Song - Shot List.json" --lrc "C:\Users\jason\Path\Song\04 Cues\Song.lrc" --stills-dir "C:\Users\jason\Path\Song\01 Stills\Draft Stills 1" --lipsync-dir "C:\Users\jason\Path\Song\03 Cut\Lip Sync Tests 1"
py -m pipeline_bridges job show --job "C:\Users\jason\Path\Song\job.json"
```

The parent folders must already exist and outputs must be new. Paths must be absolute local `C:\Users\jason` paths outside OneDrive; redirected paths are refused.

### Add shotlist and manually confirmed lip-sync data

```powershell
py -m pipeline_bridges job import-shotlist --job "C:\Users\jason\Path\Song\job.json" --shotlist "C:\Users\jason\Path\Song\04 Cues\Song - Shot List.json"
py -m pipeline_bridges job set-face --job "C:\Users\jason\Path\Song\job.json" --shot 7 --character "Jason" --path "C:\Users\jason\Path\Song\01 Stills\Approved\Jason front.png"
py -m pipeline_bridges job set-mouth --job "C:\Users\jason\Path\Song\job.json" --shot 7 --character "Jason" --x 600 --y 770 --mouths-folder "C:\Users\jason\Path\Song\01 Stills\Approved\Jason mouths"
py -m pipeline_bridges job set-timing --job "C:\Users\jason\Path\Song\job.json" --duration-seconds 212.8 --last-line-end-seconds 205.5
```

Mouth coordinates are never auto-guessed; coordinates are not validated against image dimensions or pixels, so manual visual confirmation remains required. `--character` stores face/mouth settings once for reuse. Only Jason's direct review may be recorded with `--jason-review-note`; it hashes the current `inputs.lrc` into `timing.reviewed_lrc_sha256`. Changing timing boundaries clears the review, and changed LRC bytes fail the hash match even if someone re-pins the input hash without a new review. This is a self-attested review record, not instrument proof of coverage. The bridge never infers creative or timing approval from a successful tool run.

### Record a tool result

```powershell
py -m pipeline_bridges job record --job "C:\Users\jason\Path\Song\job.json" --tool "example" --action "preview" --status "ok" --details "{\"api_calls\":0}"
```

### Set the remaining tool outputs

```powershell
py -m pipeline_bridges job set-output --job "C:\Users\jason\Path\Song\job.json" --key lrc --path "C:\Users\jason\Path\Song\04 Cues\Song v2.lrc"
py -m pipeline_bridges job set-output --job "C:\Users\jason\Path\Song\job.json" --key shotlist_dir --path "C:\Users\jason\Path\Song\04 Cues\Shot Lists 1"
py -m pipeline_bridges job set-output --job "C:\Users\jason\Path\Song\job.json" --key animator_manifest --path "C:\Users\jason\Path\Song\03 Cut\Animator 1.json"
py -m pipeline_bridges job set-output --job "C:\Users\jason\Path\Song\job.json" --key render --path "C:\Users\jason\Path\Song\03 Cut\Review 1.mp4"
py -m pipeline_bridges job set-output --job "C:\Users\jason\Path\Song\job.json" --key lipsync_queue --path "C:\Users\jason\Path\Song\03 Cut\Lip Sync Tests 1\queue.json"
```

Use `--exists` only when recording an already verified result. New outputs refuse existing paths.

### Run one tool through the manifest

Default is a read-only plan: it creates no job revision, lock file, or tool process. `--preview` invokes the underlying tool's source-verified no-spend branch and records a `running` record followed by the result; some tools (notably Shot List Maker) write logs even in dry-run mode. Local `--run` is explicit. No-spend evidence contains the exact source path and SHA-256 and is labeled `VERIFIED_FROM_SOURCE__RUNTIME_NOT_RETESTED`; it is not a claim that the external tool was run during this build. Execution requires new lyric-timer/draft-stills outputs and existing animator/queue input artifacts. Tool-reported result paths must match the planned output and remain inside the song folder. Ordinary `job.*` edits are refused while a tool is `running`; after verifying that no process is active, `job record --allow-running` is the explicit recovery route.

```powershell
py -m pipeline_bridges run --tool lyric-timer --job "C:\Users\jason\Path\Song\job.json"
py -m pipeline_bridges run --tool lyric-timer --job "C:\Users\jason\Path\Song\job.json" --preview
py -m pipeline_bridges run --tool lyric-timer --job "C:\Users\jason\Path\Song\job.json" --run --words
py -m pipeline_bridges run --tool draft-stills --job "C:\Users\jason\Path\Song\job.json"
py -m pipeline_bridges run --tool draft-stills --job "C:\Users\jason\Path\Song\job.json" --preview
py -m pipeline_bridges run --tool shotlist --job "C:\Users\jason\Path\Song\job.json" --preview
py -m pipeline_bridges run --tool animator --job "C:\Users\jason\Path\Song\job.json" --preview
```

**SPEND STOP:** paid `shotlist` or `draft-stills` execution requires an `ok` item 4(b) preflight **and** Jason's explicit yes for the displayed estimate, `--approve-spend`, and a Jason-approved `--spend-ceiling-usd`. A failed preflight records a `preflight-stop` audit and stops before any process or `running` record. Those flags are self-attested local CLI records, not standing approval, and will not be used by Vibe Computer Code without asking Jason first. The ceiling comparison is **ADVISORY ONLY**; underlying tool caps still apply. Actual `gpt-image-2` pricing remains DO NOT KNOW. Draft-stills no longer assumes $0.25/image: its numeric total is `current image_prompt count × --estimate-per-image-usd`, and without that explicit reserve the estimate is `null` and execution is refused. The reserve is not a provider quote or proven upper bound; verified model pricing, durable numeric `estimated_cost_usd`/`cap_charge_usd` ledger fields, unknown-entry reconciliation, and explicit end-frame handoff preservation still apply. Tool-reported spending is stored as `reported_*_unverified`. Raw tool stdout/stderr is never persisted in `job.json`.

Supported tools are `shotlist`, `lyric-timer`, `draft-stills`, `animator` (offline-music-animator v1), and `lipsync`. Lip Sync currently supports read-only planning only: `--preview` and `--run` are explicitly refused before any process or job revision until item 4(d) supplies the native queue consumer, source-verified no-render preview, `lipsync-run` preflight wiring, and no-overwrite guard.

## Item 4(b): preflight validator

```powershell
py -m pipeline_bridges preflight --job "C:\Users\jason\Path\Song\job.json" --stage stills
py -m pipeline_bridges preflight --job "C:\Users\jason\Path\Song\job.json" --stage stills --output "C:\Users\jason\Path\Song\04 Cues\Preflight 1.json"
py -m pipeline_bridges preflight --job "C:\Users\jason\Path\Song\job.json" --stage stills --record
```

Default is read-only. `--output` exclusively creates a new report; `--record` also updates `job.json` and is refused while a tool is running. Exit status is 0 for `ok`, 1 for validation failure, and 2 for usage/I/O errors.

| Stage | Purpose and principal checks |
|---|---|
| `shotlist` | Initial Shot List Maker spend gate: audio/lyrics/LRC and versioned output directory. Shot-content checks are explicitly deferred only when no shotlist exists yet. |
| `stills` | Draft-stills spend gate: unique shot numbers, every non-lip-sync `image_prompt`, lip-sync face references, hero end/motion prompts, LRC, and a **new** `stills_dir` because the current resume manifest can be rewritten. |
| `timeline` | Merge inputs for a review draft. Read-only planning allows an existing timeline for re-inspection; `--run` requires a new `animation_timeline`. Unreviewed LRC gaps/doubtful lines are warnings here but errors for spend/sync. |
| `lipsync` | Clip-cutter gate: vocal stem, face references, manually confirmed mouth coordinates and all nine mouth shapes, plus **new** `lipsync_dir`, queue, and result. Routing is default-hold: only framing matching the frontal allowlist may use the local separate-test lane; non-frontal keywords, unknown framing, and explicit `KLING`/`HOLD` routes are errors at local Lip Sync stages. |
| `lipsync-run` | Queue-runner gate: existing cutter queue and shot folders are inputs; only the result must be new. Non-frontal local-queue holds are errors here too. |
| `animator` | Existing timeline/manifest inputs and a new render output. The render check is planned-path-only; tool-side `COPYFILE_EXCL` is source-verified but runtime-unverified. |
| `spend` | Explicit combined `shotlist` + `stills` paid gate; both output locations are required. It does not claim that later-stage timeline/Lip Sync/animator outputs already exist. There is no misleading `all` stage. |

The reviewed-LRC requirement on the `shotlist` stage is intentional fail-closed coupling from Jason's rule that preflight precede any spend, even though the current Shot List Maker consumes lyrics+audio rather than the LRC directly.

**LRC honesty rule:** start-only `.lrc` files do not prove line ends or internal gaps. The validator checks order, duplicates, audio duration, input hashes, and start/end bounds. Missing hashes fail closed. Jason's review must match `reviewed_lrc_sha256` to the current LRC bytes; full coverage is labeled `SELF_ATTESTED_JASON_REVIEW__HASH_MATCHED__NOT_PROOF`, never proven. If `last_line_end_seconds` is absent, final line end/tail coverage remains DO NOT KNOW and song duration is only a review boundary, not a measured end. Intro/outro gaps and doubtful lines must be covered by that review before spend/sync. A timeline-only draft can be produced with those items as warnings and `REVIEW_REQUIRED`, but it is not timing approval. Initial shotlist content is necessarily deferred and explicitly UNVERIFIED until post-generation validation; validation failures are recorded as failed runs.

## Item 4(c): `animation_timeline.json` review merge

```powershell
py -m pipeline_bridges timeline --job "C:\Users\jason\Path\Song\job.json"
py -m pipeline_bridges timeline --job "C:\Users\jason\Path\Song\job.json" --run
```

Default is a read-only plan and works for re-inspection after a timeline exists. `--run` is an explicit local write: it re-hashes inputs after pinning the `running` revision, exclusively creates the new timeline, records its SHA-256 in `job.json`, and refuses a second overwrite. No external process, API, render, or watcher is involved.

The signed `aaa-animation-timeline` merge:

- Re-hashes audio, shotlist, LRC, and run manifest. Draft-stills preview/run records must carry the matching shotlist path/hash and an explicit full/partial `only` filter; missing or stale pins fail closed.
- Reconstructs draft-stills' exact case-sensitive prompt filtering and enumeration. Source indices are assigned before `--only` filtering, so filtered filenames keep their stable source index; outside shots are `not_evaluated__outside_recorded_only_filter`. Preview rows must match exactly. Run `saved`/`skipped_existing`/`failed` must be ordered, disjoint subsets; `generated_files` and the bridge payload must agree. Missing files, unexpected folder entries, and manifest contradictions fail closed.
- Hashes current candidate bytes but labels generation provenance UNVERIFIED. Every image remains `CANDIDATE_ONLY__NOT_APPROVED`; preview rows claim no generated file. This supersedes the item 4(b) note's earlier case-insensitive estimate wording: canonical kind case now matches the actual tool, and variants are rejected before spend.
- Preserves shot times, centisecond LRC starts, hero end/motion prompts, routes, confidence scores/stamps, and doubtful sources. An owned end prompt also carries `end_frame_status: NOT_GENERATED__ANIMATION_HANDOFF_REQUIRED`; draft-stills never silently turns it into a start prompt or claims an end frame exists. Preview and run records carry an all-shot `animation_handoff` inventory (including skipped/lip-sync shots), verified against the current shotlist; missing or stale inventories fail closed. Report-to-LRC joining allows the source's millisecond-versus-centisecond quantization difference. Unmatched report rows and lines without a containing shot remain visible.
- Derives line ends only from the next LRC start or an explicit final end, always labeled not measured. Duplicate/zero/negative final boundaries and absent final ends remain DO NOT KNOW. Word-level times are labeled NOT_PRESENT when absent from saved outputs; internal gaps remain DO NOT KNOW.
- Produces `animator_manifest: NOT_GENERATED`: width, height, fps, output, zoom, and pan require Jason's creative inputs and are never invented.

## Independent baseline review response — 2026-12-18

An independent read-only reviewer examined commit `c2c3069fb9d940406bf81bc0a6d44cae2a984399` and independently ran its 74 tests. It found no critical issue, one high-severity fail-closed defect, three medium-severity findings, and eleven low-severity findings/test gaps. The response in this working tree:

- Requires `song_folder` to be a non-empty approved existing folder during schema validation; validates top-level timestamps and input/output entry shapes; makes existing history explicitly append-only. Preflight also catches a missing `song_folder` as a failed check rather than an uncaught `KeyError`.
- Refuses malformed LRC timestamps, including three-digit seconds and malformed additional stamps, instead of silently dropping possible lyric lines. An unreadable current shotlist no longer supplies stale embedded shots for report details.
- Hardens lock opening with `O_NOFOLLOW` where available and post-open regular-file/identity checks, and adds a real two-process contention test. This is hardening, not a claim of safety against an active attacker who can replace files in the song folder.
- Requires draft-stills run payloads to say `mode="run"` (confirmed in the real tool source), adds `--no-folder` for explicit output-type override, and adds regression coverage for parser edges, path rejections, exclusive mkdir, `title_card`, `still_with_moves`, schema failures, and history preservation.
- Lock files persist intentionally so a lock inode is not replaced between users; do not delete them while any job process may be active.

Final verification after these changes: **108 passed, 2 skipped in 35.14s**. Both skips are synthetic symlink fixtures refused by Windows with `WinError 1314` (privilege not held). Actual symlink/reparse-point behavior is therefore **DO NOT KNOW / runtime-unverified** on this PC; the other path-rejection tests passed. No real song, external tool, API, render, or spend was used.

## Tests

```powershell
py -m pytest
```

Current result: **108 passed, 2 skipped** (the two Windows-privilege symlink fixtures described above). Tests are hermetic: synthetic fixtures, synthetic tool-source tripwires, and fake processes only; they do not read the real tool repos. Coverage includes exclusive/atomic creation, revision conflicts, running-state edit refusal and recovery, secret keys and values, duplicate shots, path/runtime revalidation, result containment, new-output policy, read-only plans, source evidence, paid and Lip Sync refusal, payload status, relative shotlist paths, nested money labels, independent WAV and fake-ffprobe duration measurement, audio start-time guards, every required preflight failure, hash freshness and hash-bound review, current-file authority, default-hold/explicit Lip Sync routing, distinct cut/run output policies, tail-coverage honesty and invalid-timing reports, exclusive report output, preflight-stop without process/running state, Lip Sync preview/run refusal, null normalization, post-generation validation failure recording, and a faked paid-adapter pass proving preflight runs first. Timeline tests cover preview/run merges, filtered and unfiltered prompt order, stale pins, manifest/file contradictions, quantization joins, doubtful and unassigned lyrics, unreviewed drafts, exclusive write/re-inspection, and partial-write recovery. They do not call APIs, read real songs, render media, or spend money. A separate plan-only smoke against the real five tool sources passed on 2026-12-18; its reproducible script is `devtools/smoke_real_sources.py` and its read-back hash report is `devtools/real-source-smoke-2026-12-18.json`. The actual-module synthetic preflight subprocess smoke also returned 0 with a signed `ok: true` report; see `devtools/smoke_preflight.py`, `devtools/preflight-smoke-2026-12-18.json`, and the final-code rerun `devtools/preflight-smoke-2026-12-18-final.json`. The actual timeline CLI smoke also passed plan/write/re-inspection and refused a second write without changing bytes; see `devtools/smoke_timeline.py`, `devtools/timeline-smoke-2026-12-18.json`, and the final-snapshot rerun `devtools/timeline-smoke-2026-12-18-final.json`. External-tool runtime behavior remains unverified unless separately stated.

## Open limits

- Items 4(a) manifest/adapters, 4(b) preflight, and 4(c) timeline merge are built; item 4(d) clip cutter/native queue remains open.
- Real-song manifests/timelines are not created by these build steps; no song was selected for production. Candidate hashes identify current bytes, not unverified generation provenance.
- Start-only `.lrc` files do not prove line ends or internal gaps. Derived/assumed ends are labeled and require explicit hash-bound Jason review before spend/sync; absent final line end remains DO NOT KNOW.
- The installed Lip Sync Studio Python environment and real mouth coordinates are DO NOT KNOW until supplied and verified.
- Secret screening is best-effort and can false-positive on creative text. A refusal needs manual review; do not bypass it by writing credentials or weakening the screen silently.
- Tests target Jason's PC path policy: pytest temporary directories must resolve under `C:\Users\jason` without OneDrive or reparse points. Actual symlink/reparse rejection remains runtime-unverified because Windows refused both synthetic symlink fixtures with `WinError 1314`.
- Persistent `.lock` and `.run.lock` files are intentional; do not remove them while a job may be active.
- RCC watch is not part of this package. The real Plaud inbox and its empty-folder path smoke are recorded in the canonical 2026-12-18 Plaud note; real audio ingest remains DO NOT KNOW because that inbox was empty.

— Vibe Computer Code
