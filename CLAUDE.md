# evolver — Project-Specific Instructions

Shared rules are in the global `~/.claude/CLAUDE.md`. This file contains only evolver-specific overrides.

## The whole test run

```bash
"<primary checkout>/.venv/Scripts/python.exe" -m pytest -x -q -n 8
```

from the worktree: every test and check in eight worker processes, about half a
minute against a minute and a half in one. A run that names a file goes without
`-n`. A value handed to `subTest` is plain text or a number, since a worker sends
it to the run that started it. A venv without the plugin answers
`unrecognized arguments: -n`: the production updater installs it once Evolver has
closed for the commit naming it, and until then run without `-n`.

## Judging a branch before it lands

Every worktree carries `launch_preview_branch.vbs` (tracked). Double-clicking it
runs THAT worktree's **whole** Evolver — its tray icon, the main window, every
command working, the schedule included — **in place of** the Evolver the user
runs every day, on the live library and that Evolver's own run history, log,
queue lists and settings (`EVOLVER_BRANCH_SESSION=1` points those at
`config.LIVE_DIR`). That shape is the user's choice (2026-09-16): the preview
has the running Evolver step aside and takes over its work, and the usual
Evolver takes it back when the preview is quit, or on its own an hour later
if he forgets (`gui/branch_session.py`, `gui/single_instance.py`). Launching
the preview again replaces the one running, so a relaunch after a new commit
shows the new code. A change to a stage is judged the same way: the preview's
runs are the branch's whole pipeline, and a run's row and its log (click the
run's title) are what he reads. **Never hand him a slice instead** — one window
of the app, a screen filled from a report, buttons greyed out so the preview
cannot do real work: he does not trust those, and said so ("it's better if you
give the whole app each time").

The launcher re-copies the primary's `content.local.json` every time — a stale
copy resolves a library that has moved and the preview comes up empty.

That launcher runs the production venv, which holds the siblings at the
versions `pyproject.toml` pins and nothing newer, so a branch leaning on an
app_support or shared_ui change that has not shipped needs a launcher of its
own in the worktree's git-ignored `state/`: one that puts each such sibling's
own worktree first on `PYTHONPATH` and then runs `launch_preview_branch.vbs`,
whose loading screen and app both inherit it. Never reinstall the shared venv
for a preview: other sessions' suites run out of it.

**The preview is part of delivering a user-facing change, not an extra, and it
comes BEFORE the pull request** — opening one here lands the change hands-off
within about twenty minutes, so a preview handed over beside an open PR is a
notice, not a review. Open it once he says it is good, never as a draft; push
the branch if it should be visible first. **Never launch the preview yourself** — a window over his work gets closed
in irritation and takes whatever else he was running with it. The windowless
pre-handoff check is `python -m pytest tests/test_launch_smoke.py`, which
replays the launch's whole import phase.

## Retuning a Topaz setting owes its settings a new version

Every upscale records the Topaz settings it was made with and their version
(`util/topaz.py`), so a later sweep can find whatever an old version made and
remake it. A version left unbumped after a retune is worse than no record: the
sweep reads the old files as current and skips them. So a change to anything a
set of settings runs Topaz with -- a filter, a videoai tag, the frame it aims at,
an encoder argument in `topaz.command` -- bumps those settings' version in the same
commit.
`tests/test_topaz.py` fails until it does, and until the new version's
fingerprint is added to `SHIPPED`. Never edit a fingerprint already there:
files on disk already name that version.

## One word per thing

`glossary.json` lists the things on this app's screens and their words, and
`tests/test_glossary.py` holds the code to it. A noun for something drawn is a row
there before it is a word in the code, so a new name is a row he rules on. A rename
moves the old word from the row's `code_today` to its `retired`, which the test holds
at zero. What is stored on disk keeps its name (a stage's key in the run history, a field on a
sidecar) unless every reader changes with it.

## Taking a stage out keeps its name on screen

The run history keeps every past run's stages under their keys, and the main
window shows each one, so a stage taken out of `STAGES` goes into
`TAKEN_OUT_STAGE_LABELS` in `evolver.py` with the name it last showed, in the same
commit. Without it his old runs show the code's key ("references") and a dash, which
he called "leaking of bizarre internals" (2026-11-08).

## When "Evolver - Unexpected library changes" comes up

The window says "Enhance AI videos changed files in the library that it did not mean
to change" and lists them under Gone, Moved or Changed. It comes from the `upscale`
stage's `checked_for_changes=True`: app_support's `library_changes.checked()` records
every library file's size and modified time before the stage and after it, and reports
whatever changed that the stage did not mark as its own work. Runs where the stage
skipped report nothing (#613).

The same window also carries what Origenerator's library upkeep, run by the Origenerator
downtime tasks stage, saw change that it did not mean to: Origenerator's downtime command
hands those reports back in its answer (`unexpected_library_changes`), and its message
names "Origenerator's work on the library while closed". The trace below holds for both.

The record cannot say which program changed a file, so another session moving library
files while Enhance AI videos is actually enhancing shows up here as if Enhance AI
videos did it. Those runs came to about 2 hours a week (measured 2026-12-14). Windows
file auditing (Security event 4663 names the program) would tell the two apart, but
turning it on and reading it needs an administrator; he chose to leave that gap open
(2026-12-14). So most of these windows are another session's doing, and the quick path is:

1. Find the run: the newest `runs/*.json` before the window, and its `upscale` stage
   (completed or error, never skipped), with `evolver.log` around that time.
2. Take a file name or folder from the window and grep the transcripts under
   `~/.claude/projects/` written around that minute (`find -newermt`), and any scripts
   or logs those sessions kept in their scratchpads, for it. A session that moved files
   in a loop (an archive script, a library reorganization) is the usual answer.
3. Tell that session what it set off, and check that every listed file is where that
   session meant to put it, so you can say whether any data was lost.
4. Only when no session touched those files is it Enhance AI videos' own bug: then look
   for work the stage did without marking it as meant (`checking.meant`).

The first one, at 01:01 on 2026-12-14, was a session's script moving 19 originals into
`P:\_ARCHIVE\haglio_source_archive\originals`; nothing was lost.

## Test fixtures must be fabricated, never copied from the real library

Every fixture value that stands in for library data — a video title, a filename,
a performer or studio name, prompt text — must be **invented**. Never paste a
real one out of the media library to make a test feel realistic.

This is not a style note. It is the single thing that has actually leaked private
data into these repos: an agent writing a test reached for a real filename or
performer name because it was handy, and it rode into a public commit. Nothing in
the app's *design* pulls library text into source — the library lives outside
every repo, read at runtime through the git-ignored overlays — so this habit is
the only remaining path for a real name to get committed, and the only thing
stopping it is you following this rule.

Do not lean on the sanitize guard to catch it. `app_support.sanitize` fails
the suite when a **known** blocked term appears in the tracked tree, but a brand-
new performer name it has never seen passes every check and lands. The guard is a
backstop for names already known; it cannot see the next one.

So fabricate fully. Use `Jane Doe`, `Example Studio`, `video one`, the
`alpha`/`beta`/`gamma` action placeholders the committed `content.example.json`
already uses. The near miss that still counts: taking a real filename and
changing a character or two — it is still that video, still that performer. Make
it up from scratch, don't lightly edit a real one.

## Landing — GitHub merge queue, not local ff-merge

This repo is public at `github.com/haglio/evolver` with a merge-queue ruleset on
`main`, so the global "ff-merge into the primary checkout under
`.git/agent-merge.lock`" flow does NOT apply here:

- **Land through a pull request.** From your worktree: commit, `git fetch origin
  && git rebase origin/main`, `git push -u origin <branch>`, then
  `gh pr create --fill`. Auto-merge arms itself; the queue rebases your PR onto
  `main`, runs the required check, and merges it when green. Don't ff-merge into
  the primary checkout, don't push `main` directly, and never force-push `main`.
- **The `.git/agent-merge.lock` is retired here** — the GitHub queue serializes.
- **The production updater moves the primary checkout; never pull it or install
  into its venv yourself.** `main` advances only on origin (via the queue), and
  app_support's production updater brings the primary checkout and its venv up
  to it, the libraries it pins first, as soon as nothing of his runs from it.
  Evolver runs in the tray all day, so it restarts itself for an update the
  updater is waiting to make (app_support's `UpdateWatch`, checked every minute)
  at the first minute no run is going and none of its windows is open, the way
  **Restart** in the tray menu or the main window's toolbar does: it ends this
  copy and starts the next through Evolver's launcher, which brings the checkout
  up before Evolver comes back. So say a change reaches Evolver within minutes
  of shipping, or once the run going ends or he closes its window, and
  worktrees update with `git rebase origin/main`.
- **A red required check** (`.github/workflows/merge-gate.yml`) can't land.

Everything else in the global CLAUDE.md — work in a worktree, green tests before
you push, clean handoff — still applies.
