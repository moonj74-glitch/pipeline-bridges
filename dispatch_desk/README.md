# Dispatch Desk

One prompt out to several AI reviewers, every reply back in one place. It works on the folders Muse set up in Dropbox (`AI TESTS/09 Dispatch Desk`) and keeps their names.

It is free. It never calls an AI service, never spends, never runs on its own, and never deletes or edits a drop, a reply or a box. Each command looks once and stops, so whoever is coordinating runs it when they are already working.

## For Jason

1. Put a prompt in **01 Drop**: a text file, or a folder holding `Prompt.txt` and the files to review. The phone page does this for you and copies the prompt for reviewers that need a paste. A drop starts once its list of files has stood still for the settle time (20 seconds), so a folder still syncing is not sent half done. A loose prompt that has made its job is never sent again with a new loose file. The desk keeps both facts in `09 Dispatch Desk/.drop-watch.json`.
2. Read **DESK STATUS**. It says what needs you, or that nothing does.
3. Say DONE and name the Guide.

## For the coordinator

Python 3.11 or newer, nothing to install. `--by` is your own name.

    python -m dispatch_desk --desk "<AI TESTS>/09 Dispatch Desk" --by Muse check

| Command | What it does |
|---|---|
| `check` | Takes in drops, sends, collects replies, updates the pages. Repeat it freely. |
| `seats` | Each reviewer, how a job reaches them, and the last time a reply truly came back. |
| `retry JOB --seat GPT` | Sends the same prompt again. Refused once a whole reply is in, and after two retries. |
| `verify JOB --seat GPT --note "..."` | Records that a person read the reply and it is really theirs. A later, different reply undoes this. |
| `leave-out JOB --seat Qwen --why "..."` | Stops waiting for a reviewer. |
| `close JOB --guide GPT` | Jason said DONE. Makes `CONSOLIDATION.md` at once from what is in, and lists who is missing. |
| `decide --question --answer --source` | Records what Jason said, so nobody asks him again. |
| `claim`, `release`, `takeover JOB --from Muse --why "..."` | One coordinator owns a job. Silence is not a reason to take one over. |

A drop can start with these lines, all optional, then `--- PROMPT ---`, then the prompt:

    Title: Two verses
    Lane: Programming
    Reviewers: GPT, Claude, Perplexity
    Outside reviewers: yes
    Due: 4 hours

For a code review, add one line for each frozen commit: `Source: owner/repository` and the full 40-letter commit. They become part of the job, so a new commit is a new job.

Without these lines it goes to GPT, Claude and Muse. Reviewers that need a paste are blocked until the drop says `Outside reviewers: yes`.

## What it promises

- **One prompt.** Every reviewer gets the same bytes. A changed prompt is a new job.
- **No doubles.** A job is named from its title, prompt, files, frozen commits, reviewers, master box and whether it may go outside, so dropping it twice, or starting it on two computers, makes one job.
- **Honest status.** "In their box" is not "working on it", and that is not "reply is in". A file in a box does not wake a chat.
- **Safe after a crash.** Everything that happens is its own small file in the job's `log`, never edited. The next check finishes what was interrupted.
- **A reply is not a verdict.** "Reply is in" means a complete file arrived. "Checked" means a coordinator read it. The model name is what the reviewer said, not proof.
- **Replies word for word.** Copies go in the job folder. Cut-off, repeated, late, misdirected and unreadable replies are each marked and kept.
- **A reply that names no job is not guessed at.** If one turns up in a folder only one reviewer uses, while the desk is waiting for that reviewer, DESK STATUS lists it under "Needs a coordinator" until it is sorted out. Nothing is moved, and its words are not shown. Put a copy in 03 Returns with the job's name in its file name to have it counted.

## What it cannot do

It cannot wake GPT, Claude or Muse, paste into a website, or tell whether a reply is right. PDF and Paper replies are kept but not checked for completeness. A reply that names no job in an outbox several reviewers share (Programming, for example) is not noticed, because the desk could not say whose it is. If two computers' clocks are badly wrong, the wrong one may count as first owner; the job still is not doubled.

## Tests

    python -m pytest tests/desk
    NODE_PATH=<global modules> node tests/desk/phone.cjs

The second needs Playwright with Chromium. It has not been run on a real iPhone or on Windows.
