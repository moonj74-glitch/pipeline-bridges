# Shared month: one package, not yet approved to install

Shot List Maker, Sync Pitch Kit and Draft Stills write to one usage log. These versions also share one monthly spending limit: each takes the same lock, counts what the others have spent or set aside, and only then makes a paid call.

**Version 3, December 21, 2026.** All three programs, and Status Board, now read the log by the same rules:

- A line that can't be read, priced or dated stops a paid call in all three. So does a damaged `usage.jsonl.reserved.json`. Huge numbers, very deep nesting and broken text are refused and no longer crash anything.
- If the money files go bad during a paid call, the answer or picture is kept, and so is Draft Stills' `run-manifest.json`. A total that can't be known is shown as unknown.
- The same call number in two programs is two calls, and both count.

Versions 1 and 2 are in `history/` for the record. Don't install either one.

**Status: candidate.** Nothing here has been installed or merged. Paid Draft Stills runs stay on hold: its default model has no listed price, so it refuses them. This package does not change that.

## What goes together

| Program | Commit | Before this package |
|---|---|---|
| shotlist-maker | `e9dc10dc81ede11e0d629a7a1a2df85a1c9cedb2` | main `97d25b1` |
| sync-pitch-kit | `62bfbb61c30f631b537cf11d4b7b03e0183db765` | main `66b62cf` |
| draft-stills | `121e2510c978b33b259be03de3682399e24f1d9b` | main `4ead5f3` |
| pipeline-bridges | the commit that holds this file | main `f18cabd` |

Status Board only reads the log, so it is not one of the three. It was compared with them at `0a752a81fa6fc135da7c324bd7be0fc2b4629f67` (its main is `1ba92a9`). That update is a separate approval. Until it is installed, the board's total can differ from what the programs count.

The first three must change together. An older copy ignores the lock and the money the others have set aside, so with even one old copy the limit can be passed.

Pipeline Bridges has to change with them. Before it runs a tool, it looks for certain lines in that tool's source, and the older bridge does not find them in this Draft Stills, so it refuses to run it. This one also understands two new Shot List Maker results (`partly_written`, `not_started`) and leaves an unusable picture's leftover file out of the timeline without stopping. It still works with the older tools.

## Checking it

    python packages/shared-month/check.py source FOLDER     # exact commits and program files
    python packages/shared-month/check.py race FOLDER       # the same, then all three together on made-up logs
    python packages/shared-month/check.py installed         # what this Python would really run

FOLDER holds the three checkouts side by side. Each command ends with 0 only when all three match; two out of three fails, and so does a checkout with changed files. A race also fails if any of its tests is skipped or missing. Put Status Board's checkout there too and `race` compares its answers as well; it must then be the commit above. None of them opens the real usage log. `race` needs pytest, `anthropic` and the shared `transcriber` package. It makes no calls.

`tests/test_real_tools.py` runs the bridge against the real source of Shot List Maker and Draft Stills. Set `BRIDGE_TOOLS` to that folder.

## Installing, once Jason has approved it

1. Close all three programs and turn off any scheduled task that starts one. The new lock cannot stop an old copy that is already running.
2. Note which version of each is installed now. The table shows GitHub's main, which may not be what is on the PC. Draft Stills may be installed as a live link to its folder, so changing that folder's branch changes the program at once.
3. Copy `C:\Users\jason\.claude-credit-tools` to a dated folder beside it. Do not edit anything in it.
4. Check out the three commits and run `check.py race`. Stop unless it ends with 0.
5. Install all three for the same Python, then run `check.py installed`. Unless it ends with 0, go to "Going back".
6. If a program says a line of the log can't be read, that is the new rule at work, not a fault. Follow its message. Don't clear or replace the log or `usage.jsonl.reserved.json`.
7. Preview once with each (`--dry-run`, or Draft Stills without `--run`). Previews spend nothing. All should count the same month.
8. Turn the scheduled tasks back on.

## Going back

Close the programs and reinstall all three earlier versions, never one or two. Leave the usage log alone: the older versions can read what the new ones wrote. They do not read `usage.jsonl.reserved.json`, so money held there for a call whose cost never came back stops being counted. Look at that file first and keep it.

## Known limits

- **Waiting for Jason:** in `config.toml`, one program's own section can give Shot List Maker or Sync Pitch Kit a different monthly limit or a different log, and `--monthly-cap` can change the limit for one run. That gets around the shared limit without a warning. Nothing here changes that or looks for it.
- An old Draft Stills line that says only "ESTIMATE $0.25 ..." is valid. The other two count it. Draft Stills itself still stops until a person has reconciled it.
- An old Draft Stills line of $0.00 with nothing reserved counts as $0 in the other two. Status Board calls it unknown.
- A report made while another program is finishing a call can count that call twice for a moment. The check before a paid call can't.
- Archive Indexer, PLAUD Sorter and the Manuscript Review Bot keep their own logs and limits. They are not part of this month.
- A $150 limit is used when `config.toml` sets none.
- On December 21, 2026, GPT ran the exact Windows candidates: Shot List Maker 455, Sync Pitch Kit 434, Draft Stills 154 plus 12 subtests, Status Board 84, all passed. The version 3 source checker and official `race` passed (341 / 341 / 82 / 14), and the whole Bridge suite passed 214 with 2 skipped Windows symlink-privilege fixtures. Exclusive Windows file handles genuinely denied reads of both a synthetic usage log and a synthetic set-aside file. All four tools refused or reported null in both cases. No real ledger, paid call, or installation was used.
