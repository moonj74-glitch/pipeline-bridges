# Shared month: one package, not yet approved to install

Shot List Maker, Sync Pitch Kit and Draft Stills write to one usage log. These versions also share one monthly spending limit: each takes the same lock, counts what the others have spent or set aside, and only then makes a paid call.

**Status: candidate.** Nothing here has been installed or merged. Paid Draft Stills runs stay on hold: its default model has no listed price, so it refuses them. This package does not change that.

## What goes together

| Program | Commit | Before this package |
|---|---|---|
| shotlist-maker | `b42be5ea5c3878f7549afebe40878d4c33ee5414` | main `97d25b1` |
| sync-pitch-kit | `6dc1f787c554568ad8691072a2733415a348269c` | main `66b62cf` |
| draft-stills | `d21556e325ebcb3e1708759fe135557073d9b36f` | main `4ead5f3` |
| pipeline-bridges | the commit that holds this file | main `f18cabd` |

The first three must change together. An older copy ignores the lock and the money the others have set aside, so with even one old copy the limit can be passed.

Pipeline Bridges has to change with them. Before it runs a tool, it looks for certain lines in that tool's source, and the older bridge does not find them in this Draft Stills, so it refuses to run it. This one also understands two new Shot List Maker results (`partly_written`, `not_started`) and leaves an unusable picture's leftover file out of the timeline without stopping. It still works with the older tools.

## Checking it

    python packages/shared-month/check.py source FOLDER     # exact commits and program files
    python packages/shared-month/check.py race FOLDER       # the same, then all three at once on a made-up log
    python packages/shared-month/check.py installed         # what this Python would really run

FOLDER holds the three checkouts side by side. Each command ends with 0 only when all three match; two out of three fails. None of them opens the real usage log. `race` needs pytest and the shared `transcriber` package.

`tests/test_real_tools.py` runs the bridge against the real source of Shot List Maker and Draft Stills. Set `BRIDGE_TOOLS` to that folder.

## Installing, once Jason has approved it

1. Close all three programs and turn off any scheduled task that starts one. The new lock cannot stop an old copy that is already running.
2. Note which version of each is installed now. The table shows GitHub's main, which may not be what is on the PC. Draft Stills may be installed as a live link to its folder, so changing that folder's branch changes the program at once.
3. Copy `C:\Users\jason\.claude-credit-tools` to a dated folder beside it. Do not edit anything in it.
4. Check out the three commits and run `check.py race`. Stop unless it ends with 0.
5. Install all three for the same Python, then run `check.py installed`. Unless it ends with 0, go to "Going back".
6. Preview once with each (`--dry-run`, or Draft Stills without `--run`). Previews spend nothing. All should count the same month.
7. Turn the scheduled tasks back on.

## Going back

Close the programs and reinstall all three earlier versions, never one or two. Leave the usage log alone: the older versions can read what the new ones wrote. They do not read `usage.jsonl.reserved.json`, so money held there for a call whose cost never came back stops being counted. Look at that file first and keep it.

## Known limits

- Status Board does not read money that has been set aside, so it can show less than the tools count (in a made-up case, $0.70 against $1.40). Vibe owns Status Board.
- Archive Indexer, PLAUD Sorter and the Manuscript Review Bot keep their own logs and limits. They are not part of this month.
- A $150 limit is used when `config.toml` sets none.
- Tested on Linux by Claude. The first three have also passed on Windows one at a time where GPT's record says so. The joint test and this bridge have not been run on Windows.
