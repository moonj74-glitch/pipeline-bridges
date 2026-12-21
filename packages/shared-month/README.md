# Shared month: one package, not yet approved to install

Shot List Maker, Sync Pitch Kit and Draft Stills write to one usage log. These versions also share one monthly spending limit: each takes the same lock, counts what the others have spent or set aside, and only then makes a paid call.

**Version 2, December 21, 2026.** Shot List Maker and Sync Pitch Kit now also refuse to spend when a line in the usage log can't be read, priced or dated, as Draft Stills already did. In version 1 they gave a warning and carried on, so an uncounted call could let the month pass its limit. Version 1's plan and commits are in `history/` for the record. Don't install that one.

**Status: candidate.** Nothing here has been installed or merged. Paid Draft Stills runs stay on hold: its default model has no listed price, so it refuses them. This package does not change that.

## What goes together

| Program | Commit | Before this package |
|---|---|---|
| shotlist-maker | `9521e1c9e1d642e8a061e427f7dda896b0a61a62` | main `97d25b1` |
| sync-pitch-kit | `c3b6ce3e736f37a966dc2b32fe1c889df80ed891` | main `66b62cf` |
| draft-stills | `d21556e325ebcb3e1708759fe135557073d9b36f` | main `4ead5f3` |
| pipeline-bridges | the commit that holds this file | main `f18cabd` |

The first three must change together. An older copy ignores the lock and the money the others have set aside, so with even one old copy the limit can be passed.

Pipeline Bridges has to change with them. Before it runs a tool, it looks for certain lines in that tool's source, and the older bridge does not find them in this Draft Stills, so it refuses to run it. This one also understands two new Shot List Maker results (`partly_written`, `not_started`) and leaves an unusable picture's leftover file out of the timeline without stopping. It still works with the older tools.

## Checking it

    python packages/shared-month/check.py source FOLDER     # exact commits and program files
    python packages/shared-month/check.py race FOLDER       # the same, then all three at once on a made-up log
    python packages/shared-month/check.py installed         # what this Python would really run

FOLDER holds the three checkouts side by side. Each command ends with 0 only when all three match; two out of three fails. None of them opens the real usage log. `race` needs pytest, `anthropic` and the shared `transcriber` package. It makes no calls.

`tests/test_real_tools.py` runs the bridge against the real source of Shot List Maker and Draft Stills. Set `BRIDGE_TOOLS` to that folder.

## Installing, once Jason has approved it

1. Close all three programs and turn off any scheduled task that starts one. The new lock cannot stop an old copy that is already running.
2. Note which version of each is installed now. The table shows GitHub's main, which may not be what is on the PC. Draft Stills may be installed as a live link to its folder, so changing that folder's branch changes the program at once.
3. Copy `C:\Users\jason\.claude-credit-tools` to a dated folder beside it. Do not edit anything in it.
4. Check out the three commits and run `check.py race`. Stop unless it ends with 0.
5. Install all three for the same Python, then run `check.py installed`. Unless it ends with 0, go to "Going back".
6. If a program says a line of the log can't be read, that is the new rule at work, not a fault. Follow its message. Don't clear or replace the log.
7. Preview once with each (`--dry-run`, or Draft Stills without `--run`). Previews spend nothing. All should count the same month.
8. Turn the scheduled tasks back on.

## Going back

Close the programs and reinstall all three earlier versions, never one or two. Leave the usage log alone: the older versions can read what the new ones wrote. They do not read `usage.jsonl.reserved.json`, so money held there for a call whose cost never came back stops being counted. Look at that file first and keep it.

## Known limits

- Status Board needs its own update to count money that has been set aside. Vibe owns it, and it is not part of this package.
- A line with a cost but no usable date stops Shot List Maker and Sync Pitch Kit. Draft Stills leaves it out of the month without stopping.
- An old Draft Stills line that says only "ESTIMATE $0.25 ..." is valid. The other two count it. Draft Stills itself still stops until a person has reconciled it.
- Archive Indexer, PLAUD Sorter and the Manuscript Review Bot keep their own logs and limits. They are not part of this month.
- A $150 limit is used when `config.toml` sets none.
- Tested on Linux by Claude. The first three have also passed on Windows one at a time where GPT's record says so. The joint test and this bridge have not been run on Windows.
