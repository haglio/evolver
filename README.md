# Evolver

Evolver is a video collection maintenance pipeline that runs as a system tray application and:

### Housekeeping

1. **Clear stuck pCloud changes** — starts pCloud if it is not running, since every stage below needs its drive and runs fail without it, then reads pCloud's own list of changes and finishes or clears each one it gave up on after six tries, since a deletion pCloud never made in the cloud keeps its name taken there and turns the next file saved under it into a conflicted copy. A deletion of something only the cloud still has is carried out through the pCloud drive; a change with nothing left to do comes off the list and an upload whose file is still here is tried again, with pCloud stopped for a few seconds, only while it has nothing else to sync; anything else is left and counted.
2. **Handle stray files** — puts right the files in the video tree that are not videos. Every stage below finds a video by a positive test — the extension is one of `config.VIDEO_EXTENSIONS` — so a file that fails it is skipped as though it were not there. A name whose extension separator is a space, underscore or hyphen instead of a dot (`clip mp4`) is repaired to the extension it meant; a `.funscript` dropped among the videos is moved to its mirror path under `videos/scripts/scripts`; everything else is reported by path and left where it is, a warning rather than an error. It runs before the rest, because anything it repairs or rehomes is invisible to every stage below until it has.
3. **Delete unsent videos** — deletes every copy this library holds of a video unsent in Origenerator (its **Unsend** button). A send is a file copy into `0_inbox/<source>/` and nothing more, so undoing one is a delete here — and by the time it is asked for the video has been sorted, renamed by the upscale and, down the Genau lane, moved into Genau's flicks folder, none of which Origenerator knows about. It withdraws the video on its own gallery row instead, and this stage reads that the same read-only way the metadata scrape reads prompts. The withdrawal is a standing answer rather than a request that drains: nothing here can tell Origenerator the delete has happened, so the row goes on saying the video does not belong and this stage goes on finding nothing. It runs before the scrape and the sort, so a video on its way out is neither scraped nor filed into `1_sorted` from an inbox it is about to leave.
4. **Update weights** — sums what Fun Time and Warm Gun each completed, skipped and locked for every library video, as the counts and playback weight both apps shuffle by: an AI video's go to Origenerator's gallery, every other video's onto its sidecar as a `watch` block, and the phone's favorites and unfavorites go to the same places. See "What both apps watched" below. It then has Origenerator bring its gallery up to what the library holds (see "Origenerator's gallery entries" below); a gallery that could not be told, or that did not take the counts, fails the stage.

### AI videos

5. **Transfer prompts** — scrapes prompt metadata for the AI videos other sites made in `1_sorted` and hands it to Origenerator's gallery, the one record of an AI video. A record is kept in Evolver's own state (`%LOCALAPPDATA%\Evolver\scraped_records.json`) until the video's upscale is filed, then handed over (see "Origenerator's gallery entries" below) and dropped once the gallery has it. The scan is idempotent: a video with a record waiting there, or whose gallery row already has its prompt, is skipped, and one whose scrape fails is marked there so it is not retried every run. A video Origenerator sent is never scraped: the gallery made it, and already holds its record.
6. **Sort inbox** — moves videos from `0_inbox/<source>/` into `1_sorted/<source>/<orientation>/`.
7. **Origenerator downtime tasks** — while Origenerator is closed, runs the command Origenerator publishes for that time, which first puts Origenerator's library right (files that moved, new files, records missing something), as Origenerator itself never does while it opens, and then starts the work it left: the experiments and other runs it used to hand ComfyUI as it closed. Origenerator decides what is due, and never starts training a LoRA by itself; while a LoRA started with its Train button is still training, the Upscale stage holds off with the reason `origenerator_training`, since the training needs the graphics card.
8. **Enhance AI videos** — upscales and interpolates sorted videos with Topaz Video AI ffmpeg, writing each upscale straight into its lane's folder: Kino's (`kino_dir` in the settings all of Haglio shares) under `2D/AI/<orientation>/<source>/`, or `2D/AI/` in Genau's flicks folder for the Genau lane. An upscale already in its lane's folder or that lane's `trash` is not made again. Work is capped per scheduler run and newly sorted inbox files go first. It holds off, with the reason `topaz_sign_in_expired`, while Topaz Video's sign-in has expired (see "Topaz sign-in" below). The moment it files the upscale of a video another site made, it has Origenerator write that video's gallery entry (see "Origenerator's gallery entries" below).
9. **Genau delivery** — finishes each Genau-lane flick the upscale stage wrote into `2D/AI/` in Genau's flicks folder (Origenerator's looping single-cycle videos, which arrive under their own `0_inbox` source folder, named by the content overlay). Genau's flicks folder is the one folder holding a `2D` folder inside Genau's own (`genau_dir` in the settings all of Haglio shares): the place for the flicks Origenerator made (Genaumacher's cuts are in `2D/non_AI` beside it, and the VR ones in `VR`). It leaves a flick with sound as `<its name>.mp3` in Genau's sounds folder (`genau_audio_dir` in the same settings), beside the soundtracks Genaumacher saves, which is what Fun Time plays while that flick is up, and retires the `1_sorted` copy it was made from. A `1_sorted` copy whose upscale is still to be made again stays until it is. A flick Origenerator makes again is upscaled in place of the one Genau plays, which takes its new name, its record, its funscripts and its sound along first.
10. **Correspondence check** — verifies each `1_sorted` video has its upscale, named `<sorted_stem>_topaz<ext>`, in its lane's folder or that lane's `trash`, that every upscale in Kino's folder has its `1_sorted` video, and that Genau's folder holds what Origenerator sent down the Genau lane: a video its gallery records as sent there (and not unsent) whose flick is in neither Genau's `2D/AI` folder nor its `trash` and is not still waiting for its upscale. A Windows error dialog lists what does not match.
11. **Bookmarks sync** — writes the `web_url` of every favorite AI video another site made, whose video is still there, into a `Fun Time Faves` folder on the Chrome bookmarks bar, keeping the folder's order and adding a new favorite at its end. The favorites and their pages come from Origenerator's gallery: a favorite row whose source is another site. No other video has a page to bookmark, so none is written or counted; a gallery that cannot be read leaves the folder as it was.

### Non-AI videos

12. **Enhance non-AI videos** — gradually upscales the `2D/non_AI` library too, with the Topaz settings its already-processed videos carry in their `videoai` tags (see "Non-AI library upscaling" below). Off by default — a one-time opt-in from the tray menu or the main window's toolbar, after which Evolver runs at most one detached encode while you are idle and the AI queue is drained, suspending it the moment you return to the computer.
13. **Group non-AI video versions** — records each `2D/non_AI` video's version family, the original and its processed versions, in a mirrored metadata sidecar. A copy saved under a name of its own joins the family too when it runs the same length and shows the same frames: a video with a same-length neighbor in its bucket has its frame read at 16 evenly spaced moments, once, kept on its sidecar, and two that agree at most of those moments are one video. `version_overrides` in the content overlay is left for the pairs the frames cannot settle, such as a trim saved under a new name.
14. **Title non-AI videos** — records what to call each `2D/non_AI` video: the performer and movie its clip record names, carried across to the full scene that clip was cut out of, so every app reads one name rather than working it out at launch. A video no clip record names keeps none, and its readers fall back to the filename.
15. **Set video kinds** — records what kind each non-AI video is — an excerpt carved from a longer scene, a Genau flick Genaumacher cut, a full video — and how long it runs, on its mirrored metadata sidecar, so the apps that ask can read both rather than measure them. An AI video's kind is the gallery's to say.
16. **Set video sources** — records on each non-AI video's metadata sidecar what made it: which app, at which version of its code, with which Topaz settings. The stages that make something stamp it as they do — the non-AI upscale, the two script stages (inside the funscript itself) — so this one fills in only what they could not: a video made before any of that was recorded, or one that arrived by a path that stamps nothing, such as an upscale exported by hand from the Topaz GUI. An upscale's Topaz settings are read from the note Topaz wrote into the file — a few hundred files a run, until the whole library has been read once. Whatever the note cannot say, the version of the settings above all, is recorded as unknown rather than guessed, so a later sweep that remakes old work never skips a file believing it current. What made an AI video, and its upscale, is in Origenerator's gallery: the Upscale stage hands it there as it files each upscale.
17. **Fit videos to Funestras** — measures any black margins drawn into each `2D/non_AI` video and each of Genau's flicks — black bars above and below, or at the sides, that are part of the video image itself — and writes them into the one record the Funestras read, `app_data/funestra/black_margins.json` in the library (`app_support.measured_margins`), so Fun Time zooms past them the first time a video plays instead of measuring it while it plays. A video already measured, and not changed since, is left alone; a VR video is never measured, since no Funestra plays one flat. A run measures at most `MEASUREMENTS_PER_RUN` (30, in `tasks/fit_videos.py`) videos and leaves the rest for the next.
18. **Duplicate check** — scans the `non_AI` folder for likely accidental duplicates: video files with the same exact filesize but different filenames, with a Windows error dialog if any are found.

### Funscripts

19. **Make funscripts** — has GoblinScript draft a funscript for each video that has none, or only one that no person wrote and GoblinScript did not make: every Kino video, every `1_sorted` video whose Kino video is not made yet, every `2D/non_AI` video and every video in Origenerator's own folder (`origenerator_videos_dir` in the settings all of Haglio shares, its funscripts kept in `origenerator_scripts_dir` under each video's whole filename), newest first, at most `DRAFTS_PER_RUN` (60, in `tasks/funscript_drafts.py`) a run, one batch at a time; a video still in `0_inbox` waits until it is sorted. A VR video (`vr_videos` in the content overlay) waits until no other video does and goes alone: `tasks/vr_draft.py`, run by GoblinScript's own Python, first has ffmpeg turn its left eye into an ordinary flat view looking a little down (kept in `funscript_drafts_copies` until the batch is taken in), and GoblinScript drafts that; the funscript goes where the scripts stage matches it, under `VR` in `videos/scripts/scripts`. Every other video is copied into `funscript_drafts_copies` first and GoblinScript drafts the copy, so the video itself can be deleted or moved while GoblinScript works (a video that cannot be copied waits for the next run). GoblinScript runs on its own, below normal priority and with no window, and a later run takes in what it wrote: each draft becomes the video's funscript in `videos/scripts/scripts`, its `metadata.creator` saying which GoblinScript release made it, with the empty `.generated` mark under `videos/scripts/generated` that says no person wrote it. A Kino video and the `1_sorted` video it was made from are one video and get one draft between them: a Kino video whose `1_sorted` video already has a funscript is left for Scripts sync to copy that one across, and the Kino video's draft reaches its `1_sorted` video the same way. A video whose actions are set in Origenerator's gallery and are all among `video_actions_given_no_funscript` in the content overlay gets no draft; a video with no action set is drafted like any other. A funscript no person wrote is one in Origenerator's own scripts folder, or one with the `.generated` mark, that GoblinScript did not make; such a funscript is replaced, a copy of it kept in `funscript_drafts_replaced` beside the stage's record, and a funscript a person wrote is never replaced, nor one that arrived while GoblinScript drafted. A video GoblinScript drafts nothing usable for (fewer than two actions, or so little movement that the OSR2 would barely move: under 20 positions of travel a second, or under 15 between the 10th and 90th percentile of its positions) gets no funscript, is remembered in the stage's record and not sent again, and the stage's row counts them. A flat funscript GoblinScript left from before that (every action at one position) is deleted, a copy kept in `funscript_drafts_replaced`, and its video remembered the same way. Where GoblinScript lives is `goblinscript_dir` in the content overlay, and the stage holds off with the reason `goblinscript_not_installed` while that folder holds no GoblinScript, `goblinscript_still_drafting` while its batch is still going, `goblinscript_failed` for an hour after a batch GoblinScript wrote nothing for (that batch is sent again afterwards), and `origenerator_training` while Origenerator trains a LoRA on the graphics card. Its own record, GoblinScript's errors and the batch's drafts are kept in `%LOCALAPPDATA%\Evolver` (`funscript_drafts.json`, `funscript_drafts.log`, `funscript_drafts\`).
20. **Transfer scene funscripts to clips** — cuts each carved clip's funscript out of its full scene's, using the offset the clip was matched at.
21. **Transfer clip funscripts to scenes** — gives an unscripted source scene a mostly-blank funscript holding its carved clip's, placed where the clip sits in it.
22. **Scripts sync** — rehomes `.funscript` files under `videos/scripts/scripts` so they mirror the matched video path under `videos/videos`. A script only moves when there is exactly one basename match: scripts under `2D/AI` only consider `2D/AI` videos, and scripts under `2D/non_AI` only consider `2D/non_AI` videos. Where several `2D/AI` videos share its name, the one filed under the same source folder as the script is its match (`0_inbox/<source>`, `1_sorted/<source>`, or the outbox's `<orientation>/<source>`): Origenerator can send one video down both of its lanes, so it arrives under two source folders, and only the Kino lane's copy comes with a funscript. A script whose video is gone from the library but present in the `retired_root` archive (see "Non-AI library upscaling" below) follows it out and comes to sit beside it; a stranded duplicate of a script the archive already holds is discarded once the two compare byte-identical. A script that matches no video at all moves to `videos/scripts/unmatched_scripts`, and the popup names it with a link to that folder; renamed there to match its video, it moves into place on the next run, and while it waits there it brings no popup back. A script that matches more than one video is left where it is and named in the popup. VR videos kept off the library's drive (`vr_videos` in the content overlay) are matched as though they sat in `videos/videos/VR`. While the drive that folder or the `retired_root` archive is on is not there (the cloud drive is down, say), a script that could belong to a video kept there stays where it is, unchecked: the log says so in a warning, the stage's row says how many went unchecked and which folder could not be reached, and no popup comes up. It also copies missing funscripts across matching processed/original video versions.

The order above is the order they run in, and it is not maintained here: `STAGES` in `evolver.py` declares it, and a test reads this list back out of the README and holds it against that declaration.

12. Records what kind every video in the library is — `genau_flick`, `excerpt` or `full_length` — on its metadata sidecar, as `video.type`. A video that runs ten seconds or less is an `excerpt` too: the apps offer clips and full videos, and nothing else. One field, written here and read by Fun Time, the Main Funestra and Warm Gun in place of the several tests each of them used to run (a running time against a threshold each picked separately, the folder the Genau flicks are delivered to, the presence of a `clip` record, and "everything else"). The stage walks the whole library every run, so it backfills a library that has never been asked and keeps up with the ones arriving, out of the same code and with no one-off script to remember. What it asks depends on what the answer costs: where a video sits and whether its sidecar says something carved it out of a longer video are free to read, so those two kinds are re-derived every run and the record corrects itself — declare a folder of excerpts in the overlay, or split a video and write it a `clip` record, and the next run fixes what it wrote before it knew. A running time costs an ffprobe, so that answer is remembered once — written down beside the kind as `video.duration_seconds`, for this stage and for anything else that wants it — and a run measures at most `VIDEO_KIND_PROBES_PER_RUN` videos, so the first passes over a big library spread over a few runs instead of holding one up, and a video ffprobe cannot read, or gives no answer about within a minute (`ANSWER_WITHIN_S` in `util/ffprobe.py`), is left for the next run rather than guessed at. Every video is measured, including the ones whose kind was free: an excerpt is an excerpt however long it runs, but its length is what the non-AI upscale stage weighs its queue by, and two thirds of the videos that stage accounts for are excerpts. A free kind still lands when the measurement fails — the kind never waits on a running time. Excerpts — clips carved out of longer videos — are known by the `clip` record on their sidecar; for the batches split before anything wrote one, by the company they keep, since a batch whose librarian filed its cuts into a folder of their own put nothing else in there; and failing both, by the folders `excerpt_folders` names in the content overlay. Beside the kind it records `video.orientation`, `portrait` or `landscape`, the words `shared_ui.orientation` gives the family: each video's is measured once with ffprobe, counted against the same `VIDEO_KIND_PROBES_PER_RUN`. The VR videos the content overlay keeps on the cloud drive (`vr_videos`) are asked too, since the headset's Main Funestra plays them and Fun Time's F-mode judges a video by how much of its running time its funscript covers: each gets its kind and running time on the sidecar where the library files it (`videos/metadata/VR/...`, as Scripts Sync files its script), and never a shape, a VR video being neither portrait nor landscape. Measuring one fetches part of a file that is not on this computer, so a run spends at most `CLOUD_DRIVE_PROBES_PER_RUN` of its measurements on them, the first one the drive gives no answer about ends the asking there until the next run, and while the drive is not there nothing is asked of it.

`<source>` is discovered dynamically from directory names. Any new subdirectory under `0_inbox` is treated as a source automatically, and matching output directories are created on demand.

The video library, `videos/videos`, also holds two folders that are not Evolver's library: Genau's (`genau_dir` in the settings all of Haglio shares) and the one Origenerator keeps its videos in (`origenerator_videos_dir`). Every stage walks the library as though neither were there. Only the stages that work with Genau's flicks — delivery, video kinds and the trash folders — go into Genau's folder, and no stage touches Origenerator's.

## Current architecture

- **Tray app**: `pythonw.exe tray_app.py` — system tray icon with GUI, configurable timer (default 10 min), manual run trigger, run history, and live progress bars
- **CLI mode**: `python evolver.py` — headless single run, returns exit code
- Pipeline entry point: `evolver.py`, which also holds `STAGES`, the one list of the stages: each one's key, shown name, description, chart color and the work it runs, in the order they run
- Modules:
  - `config.py` - paths and settings
  - `tasks/stray_files.py` - non-videos in the video tree: malformed extensions repaired, funscripts rehomed, the rest reported
  - `tasks/sort.py` - inbox sorting
  - `tasks/scripts_sync.py` - funscript/video tree alignment and processed/original version copying
  - `tasks/clip_scripts.py` - carving a clip's funscript out of its scene's
  - `tasks/scene_scripts.py` - giving an unscripted scene a funscript holding its clip's
  - `tasks/nonai_group.py` - recording a non-AI video's version family in its sidecar
  - `tasks/clip_match.py` - the batch that finds which scene each carved clip came out of, and where in it
  - `tasks/bookmarks_sync.py` - favorites -> Chrome bookmarks sync
  - `tasks/prompt_scrape.py` - prompt scraping, kept in Evolver's state until Origenerator's gallery takes it
  - `tasks/upscale.py` - Topaz processing
  - `tasks/genau_deliver.py` - the Genau lane's last step: an upscaled flick leaves for Genau's flicks folder
  - `tasks/nonai_upscale.py` - the non-AI library's detached Topaz encodes, one at a time
  - `tasks/nonai_queue.py` - which non-AI video is encoded next, and why it beat the others
  - `tasks/nonai_files.py` - the seven files that stage touches, resolved once, and the lock over them
  - `tasks/nonai_request.py` - the video asked for now from the queue window: asked for, put first, withdrawn, started
  - `tasks/nonai_progress.py` - how far through the non-AI upscale project the library is, by running time
  - `tasks/nonai_encode.py` - the detached encode itself: start, adopt, freeze, measure, kill
  - `tasks/nonai_queue.py` - that queue as the queue window shows it: one list, with the video in flight on top
  - `util/upscale_queue.py` - the shape that window is handed, and the five words for what the video in flight is doing
  - `util/nonai_job.py` - the four JSON files that encode keeps its state in
  - `util/nonai_retire.py` - moving a superseded original out of the library, record and all
  - `tasks/watch_weights.py` - both apps' viewing summed for every video, handed to Origenerator's gallery for an AI video and onto the sidecar of any other, and the phone's favorites carried to the same places
  - `tasks/origenerator_commands.py` - the two things Evolver has Origenerator's own code do: its work while it is closed, and its gallery's entries for the videos other sites made
  - `util/watch.py` - the `watch` block and the weight formula, in one place
  - `util/warm_gun.py` - the phone's journal, and which library video each line means
  - `util/lanes.py` - every video the library holds, lane by lane
  - `util/frame_hashes.py` - a video read down to comparable frames, and one run of them found inside another
  - `util/trash_folders.py` - the two folders a video sent to Trash waits in, where each one goes back to, and restoring it or deleting it permanently
  - `check_duplicate_sizes.py` - duplicate-size scan for likely source duplicates
  - `check_correspondence.py` - integrity verification and one-time manual check
  - `util/ffprobe.py` - what ffprobe can say about a video, one process per question at most
  - `util/media_files.py` - what counts as a video here, how the tree is walked, and how a name collision is uniquified
  - `util/orientation.py` - the two shapes the library files a video under, and the third answer
  - `util/sidecar.py` - where a video's metadata JSON lives, and what the upscale stage names its output
  - `util/video_type.py` - the four kinds a video can be, which one a video is, and how long it runs
  - `tasks/video_types.py` - recording both on every non-AI video's sidecar
  - `tasks/fit_videos.py` - measuring the black margins drawn into the videos the Funestras play flat, ahead of their first play
  - `util/topaz.py` - the Topaz ffmpeg invocation both upscale stages share
  - `util/versions.py` - the `_topaz` and `_apo8`/`_iris2`-style suffixes that pair originals with processed versions
  - `util/html_query.py` - a small HTML parse-and-query library
  - `util/headless_browser.py` - driving an installed Chrome or Edge to dump a page's rendered DOM
  - `util/relative_dates.py` - turning "2d ago" into a date
  - `review_trash_app.py` - the tool that reviews what is sent to Trash (see below), launched from the tray
  - `review_trash/window.py` - every video sent to Trash, the one picked playing, and Restore and Delete Permanently
  - `util/player_readout.py` - keeping what the two tools' players read out of a video, its tags among it, out of every log
  - `util/selection_highlight.py` - the family's blue for a picked row, in the lists that would otherwise wear Windows 11's faint gray
  - `gui/app.py` - tray application wiring: builds the parts, then starts them
  - `gui/process_identity.py` - what this process tells Windows it is, so a pinned button says Evolver
  - `gui/presence_throttle.py` - the fast poll that parks the in-flight non-AI encode when the user returns
  - `gui/single_instance.py` - who owns the one instance, and where a second launch goes
  - `gui/branch_session.py` - a worktree's whole Evolver run in place of the usual one, and how it hands the work back
  - `util/run_lock.py` - one pipeline run on the computer at a time, whichever Evolver starts it
  - `gui/peer_watch.py` - the check that starts the broker when it is gone, and the mark a deliberate quit leaves
  - `util/crash_log.py` - what the tray app records about the way it died
  - `gui/tray.py` - system tray icon and context menu
  - `gui/commands.py` - what each command is called and drawn with, on the tray menu and the toolbar alike
  - `gui/switches.py` - the switch Enhance non-AI when idle wears at the end of its menu row and on its toolbar button
  - `gui/main_window.py` - run history list and detail/progress panel
  - `gui/progress_popup.py` - the floating per-stage progress window
  - `gui/stats_window.py` - the stacked-area chart of stage durations across runs
  - `gui/run_history.py` - every run's start and how long each stage took in it, which is all the chart reads
  - `gui/queue_window.py` - the Enhance queue: drag to reorder it, and the first video's arrow to upscale it now
  - `gui/queue_controller.py` - that window's keeper: opens it, keeps it drawn, and answers its verbs through the pipeline module
  - `gui/one_window.py` - one stats or queue window at a time: the one up is raised, one closed is built again
  - `gui/background.py` - what the queue and stats windows read or change, done off the window's thread
  - `gui/worker.py` - background QThread pipeline runner
  - `gui/scheduler.py` - timer-based scheduling with run-guard
  - `gui/run_record.py` - JSON run record persistence
  - `gui/settings.py` - settings dataclass and persistence
  - `gui/startup.py` - Windows Startup folder shortcut management

## Requirements

- Windows
- Python 3.14+
- `ffprobe` available in `PATH`
- Topaz ffmpeg at `C:\Program Files\Topaz Labs LLC\Topaz Video\ffmpeg.exe`
- Topaz model directory at `C:\ProgramData\Topaz Labs LLC\Topaz Video\models`
- PySide6 (`pip install PySide6`)

## Run as tray app (recommended)

```bash
pythonw.exe tray_app.py
```

This starts a system tray icon. Right-click for the context menu (Open, Run now, Pause/resume scheduling, Enhance non-AI when idle, Settings, Stats, Enhance queue, Review non-AI trash, Restart, Quit) or double-click to open the main window with run history and live progress. The window's toolbar offers the same commands under the same names, Open aside, and on both Enhance non-AI when idle wears a switch that shows whether it is on. The menu's first line is the schedule's status: Scheduled with the time of the next run, Running, or Paused. Configure the run interval and Windows startup registration from Settings.

Run history is stored as JSON files in `runs/` (gitignored). Settings are persisted to `gui_settings.json` (gitignored).

### Judging a branch

`launch_preview_branch.vbs` in a worktree runs that branch's whole Evolver in place of the one you run every day: its tray icon and window, named for the branch, on the same library, run history, queue and settings, with every command working and the ten-minute schedule running. Your usual Evolver steps aside for it — quitting the way it would at a restart, with no mark telling the broker to leave it down — and the preview hands the work back when you quit it, or on its own after an hour; the window's title says when. Handing back is the preview quitting and starting your usual Evolver, hidden in the tray as ever; starting your usual Evolver yourself takes the work back too. A preview that dies instead leaves Evolver down only until the broker's next check, a quarter of an hour at most. Launching the preview again replaces the one already running, so it always shows the branch as it now stands.

### Launching it again

Only one Evolver ever runs — two schedulers would mean two pipelines and stacked Topaz encodes. But its window lives in the tray, so *launching* Evolver while it is already running is how you ask to see it: the shortcut, the Start menu entry, and the taskbar pin (whose relaunch command Windows re-runs verbatim) all start a second process whose real job is to open the first one's window. That process says over a named pipe what kind of launch it is and exits once the running Evolver answers. The answer is to open the window — except for a branch preview's launch, which the running Evolver makes way for, and a launch of your usual Evolver while a preview is running, which the preview makes way for. A preview ends an Evolver that does not answer at all, whether it has stopped responding or simply predates the answers.

What starts Evolver without anyone clicking it — Windows at sign-in, the broker finding it gone, a preview handing the work back — runs `launch_evolver_if_not_running.vbs`, which says nothing to an Evolver already running and leaves its window where it is. At sign-in two of them can land at once: the broker's scheduled task starts its tray, which starts Evolver, while Windows works through the Startup folder. The taskbar pin runs `launch_evolver_from_its_shortcut.vbs`, which, like a preview's launcher, puts the family's loading screen up from the click; Evolver starting itself again for an update runs `launch_evolver.vbs`, which shows none.

A launch never ends without telling you why. If the running instance holds the mutex but does not answer the pipe, or if startup fails before there is any window to report into — a missing dependency, say, which under `pythonw.exe` has neither a console nor stderr — you get a Windows dialog naming the cause and pointing at `tray_crash.log`, instead of a launcher that appeared to do nothing.

### Staying up: Evolver and the broker watch each other

Evolver used to have no supervisor at all. It started from a Startup-folder shortcut and that was the whole arrangement, so any death — a crash, a kill from the task list, the quit Evolver performs on itself when Windows announces a session end it then cancels — left it down until the next sign-in. Its own log records what that cost: seven outages of six hours or more in one month, one of eight days, one of thirteen, none of them announced.

The OSR2 broker next door already had one: a scheduled task relaunching its tray every couple of minutes, and a tray keeping the broker process alive. So the two are now paired. Every fifteen minutes each looks for the other's single-instance mutex, and starts it if it is gone — which hands Evolver that scheduled task by way of the broker's tray, and covers the broker for the case where the task itself has been switched off. Neither ever kills anything, and each relies on the other's mutex to make a launch over a live peer a no-op. A checkout with no broker beside it watches nothing.

**Quit means quit.** Quitting Evolver from its tray or its toolbar leaves a stand-down marker under `LOCALAPPDATA` and the broker leaves it down; starting Evolver again clears it. Every other way Evolver goes down leaves no marker and it comes back inside the quarter hour. `launch_evolver_if_not_running.vbs` is what the broker runs — the launcher exists for callers that have a path and no way to work out which interpreter to use.

## Reviewing what is sent to Trash

An AI video sent to Trash, from a Satellite, from Genau or from Origenerator's gallery, goes into Origenerator's Trash with its gallery item, and is restored or deleted there. **Delete Permanently** there runs the command Evolver publishes as `delete_from_trash_command` in `evolver_contract.json` (`delete_from_trash.py`), which deletes each video, the `1_sorted` copy it was upscaled from, its funscripts and a Genau video's sound, and never a video outside the Trash folders.

A non-AI video sent to Trash in Genau waits in the `trash` folder beside Genau's flicks folder, outside its `2D\AI` folder, and nothing Evolver runs deletes it. **Review non-AI trash...**, in the tray menu or on the main window's toolbar, opens a window that lists every one of them with the folder it restores to, and plays the one you pick, looping and muted. A video sent to Trash while the window is open joins the list within a couple of seconds.

- **Restore** puts the picked videos back in the folders they were sent to Trash in, under the names they had there, each with the funscript that followed it into Trash. An upscale goes back where the upscale stage filed it, a Genau flick to its own place in Genau's flicks folder, and any other video to the folder its metadata is still filed under. A video nothing says the place of reads "can't tell", and can only be deleted.
- **Delete Permanently** deletes the picked videos at once, without asking, and what is theirs: the `1_sorted` copy each was upscaled from, its own metadata — never the metadata of another video that shares its name — its funscripts, and a Genau flick's sound, unless another flick of that name still plays it. The `Delete` key does the same.

Both say in `evolver.log` what they moved or deleted. The window runs as its own process, so it can never take the tray down with it.

## Topaz sign-in

Topaz Video's ffmpeg runs on the sign-in the Topaz Video app saves, and that sign-in lasts 30 days. Once it has expired, Topaz renews it over the internet at the start of every encode instead, and when a renewal fails it puts a flickering watermark on everything that encode makes, while the encode otherwise succeeds. So both upscale stages ask Topaz first: a fraction-of-a-second test video run at Topaz's detailed log level, which is the only place Topaz says whether the saved sign-in has expired. The question is asked only when an upscale could otherwise start, never with nothing to upscale and never beside a Topaz encode that is already running.

While the sign-in has expired, the AI upscale is skipped with the reason `topaz_sign_in_expired`, no non-AI encode starts (`deferred=topaz_sign_in_expired`), and the tray pops up a message asking you to open the Topaz Video app and sign in, at most once a day however many runs it holds back. Signing in is the whole fix: the next run finds the sign-in good and upscaling carries on.

## Non-AI library upscaling

The `2D/non_AI` buckets (`other/full`, `other/clips`, …) hold real-footage scenes, full videos and the clips cut out of them, that were being enhanced by hand in the Topaz GUI. Evolver now works through that backlog on its own, using the Topaz settings the already-processed videos record in their `videoai` metadata tags: **apo-8** 60 fps interpolation, then an **iris-2** upscale in auto mode with recover-original-detail at 100, aimed at a 4K frame (Topaz caps small sources at the model's 4x). Real videos keep their soundtrack (re-encoded to AAC), as the AI videos do. The encode runs at half the AI stage's Topaz memory budget (`vram=0.5`, no extra model instance) — slower, but a background job never gets to push the computer toward memory exhaustion.

It follows the bucket conventions already in use:

- Candidates come from the triage folders whose names start with `0` or `1`, plus the sub-stages those split into whose names start with `2` or `3` (`2_originals_good_trimwise_but_need_enhancing`, `3_trimmed_from_originals_but_still_need_enhancing`) — trimming is settled there and only the encode is left. Sub-stage `1_originals_needing_trimming` is skipped: it stages manual pre-work that should happen first.
- The output lands in the bucket's `3*/processed/` folder as `<stem>_apo8_iris2.mp4`, and the original is then retired. By default that means the bucket's `2*` ("do not need work") folder, the convention the user set by hand. Set `retired_root` in the content overlay and the original instead leaves the library altogether for that archive, at its library-relative path — those `2*` folders sit on the drive the encodes write to, and every finished encode parked roughly another gigabyte of source nobody watches on it. An archived original takes its metadata sidecar and its funscript with it and they sit *beside* it, since the mirrored trees cover only the library and a video outside it has to describe itself. The scripts stage sends a funscript after a video that left the library without it, so hand-archiving a folder does not strand its scripts.
- **The upscale is handed the original's sidecar before the original is retired.** An upscale is the same footage, so what the sidecar says about the footage — the `clip` object naming which compilation the video was carved out of, and the recorded `video.action` — describes it just as well. Those lived only on the original, and retirement takes its sidecar out of the library, so without this copy promoting an upscale is what loses them: the grouping stage would carry a `clip` across from an in-library original, but it runs later in the same pass and by then there is none. The `version` block is deliberately left in place — it describes the file rather than the footage (the original is not a processed version and the upscale is), and grouping stamps the upscale's own on the same pass. Funscripts are not carried here; the scripts stage already copies an original's script onto its processed versions.
- A video is skipped when any processed version of it already exists in the bucket (`_iris2`, `_apo8_prob4`, and friends — see `util/versions.py`), or when it already carries a `videoai` tag itself. Pinning it (below) overrides the first of those, which is how you ask for a redo under newer settings.

**Order**: pinned videos go first, in the order they are listed in `.nonai-upscale-next.txt` (repo root, gitignored, same `path<TAB>note` format as the skip list — the counterpart to it: "encode this one next" rather than "never encode this"). The queue window below writes that file too, so the pins are either hand-written or dragged into place. A pin outranks every heuristic below it and also re-queues a video the bucket already holds an older processed version of. Then an explicit `1 could use work` flag; then Fun Time watch score, descending — read straight from `fun_time/state/watch_stats.json` with the same `completions + 3×locks − skips` arithmetic its playlist breeding uses, so once Fun Time starts tracking primary (Main Funestra) plays, the most-watched videos move to the front on their own; funscript ownership breaks ties among the unwatched (a fair proxy, since the Main Funestra drives the OSR2 with them); then everything else alphabetically.

**Off by default — a one-time opt-in.** One of these encodes monopolizes the GPU for hours and can make the desktop crawl, so the stage starts nothing until **Enhance non-AI when idle** is switched on, in the tray menu or on the main window's toolbar. Switching it on is not a "run now" — it hands the whole thing to Evolver, which from then on manages the encode by your presence, no more flipping required. It starts or resumes an encode only once you've been idle past `NONAI_USER_IDLE_THRESHOLD_SECONDS` (5 min), and the instant you touch the keyboard or mouse it *suspends* the detached ffmpeg — frozen in place at zero CPU/GPU, no work lost — then resumes it exactly where it left off when you idle out again. A fast GUI poll (`NONAI_PRESENCE_POLL_SECONDS`, 20s) parks and thaws it between the slow pipeline ticks, so returning to the computer takes effect within seconds. Over a day of on-and-off use the encode ekes out progress in the gaps instead of restarting from scratch. *Switching it off* is not the same as stepping back: it kills the in-flight ffmpeg outright and the video keeps its place in the queue — no retry penalty; an encode that already finished is still promoted. Headless CLI runs (`python evolver.py`) have no toggle and neither start, suspend, nor stop encodes; they only promote finished ones.

**Gradually** means: one video at a time — and more broadly, **one Topaz process working on the computer at a time**, because stacked Topaz encodes are what exhausted memory and crashed the computer. The stage refuses to start while *any* Topaz ffmpeg is running (its own, an orphan, or a manual GUI export). The AI upscale stage waits (`skip_reason: topaz_busy`) only for a Topaz process Evolver did not start: the non-AI encode it did start is frozen while the AI videos upscale, a minute or so each, and carries on where it stopped once they are done — so a video sent to Genau or to Evolver never waits on a library video that can take days to finish while you are at the computer. These encodes take hours, and the tray watchdog kills a pipeline run at eleven minutes, so the stage never waits on ffmpeg: it launches a single detached, below-normal-priority Topaz process and returns; each later scheduler tick checks on it. A finished encode (output duration ≥ 98% of the source's) is promoted and its original retired — or, while the drive `retired_root` is on is not there, left exactly as it is, with nothing new started, until the first run that can reach it; an interrupted or failed one is retried once and then parked in `.nonai-upscale-skip.txt` (repo root, gitignored, one `path<TAB>reason` per line — delete a line to retry it). An encode still *actively* running after 24 hours is killed, but only after confirming the pid still belongs to Topaz ffmpeg — time spent suspended for user presence is banked in the job and subtracted, so a heavily-paused encode is never mistaken for a stuck one.

A new encode starts only when *all* of these hold: the toggle is on, the user has been idle past the presence threshold, the AI upscale queue is drained, no Topaz ffmpeg is already running, CPU is below the busy threshold, at least `NONAI_MIN_AVAILABLE_RAM_GB` (8) of RAM is free, at least 250 GB of the drive is free, so the AI upscale keeps the room below that, and at least `NONAI_COOLDOWN_MINUTES` (30) have passed since the previous encode ended — so an unattended night alternates encode / breather instead of running the GPU flat out end to end — and Topaz Video's sign-in has not expired (see "Topaz sign-in" below). The tick log's `deferred=` field says which gate held a start back (`user_present`, `topaz_busy`, `low_ram`, `ai_clips_waiting`, `cooldown`, `topaz_sign_in_expired`). A video *asked for* from the queue window answers to fewer of them: it starts whatever the toggle says, whoever is at the computer and however recently the last encode ended, and is held back only by the computer's own limits — another Topaz process, low memory, a nearly full drive, an expired sign-in — and by newly downloaded AI videos, which take a minute each and cannot run beside it. The disk floor is also enforced *during* an encode: if free space crosses it mid-write, the encode is stopped (no retry penalty) instead of running toward a full disk.

**The queue window**. **Enhance queue...**, in the tray menu or on the main window's toolbar, opens the same list the stage works from: one list, in the order the stage will take it, each video named by the title the library records (`tasks/nonai_titles.py`) or by its file name where it has none. The first row is whatever the computer is on, and says what is happening to it — upscaling, paused because you are at the computer, upscaling at your request, or starting — with how far through it is. With nothing in flight the first row is simply the video that starts next.

Two things you can do there. Drag a row up or down and everything from the top of the list down to where you dropped it keeps that order; the rows below go on following Evolver's own order. Drag a row to the **top** and that video is the next one upscaled: whatever encode is in flight is stopped — that video goes second, and the hours it had done are lost, since a stopped encode starts over — and the new first video starts the usual way, once you are away from the computer.

The arrow beside the first row — only the first row has one — is what upscales a video **now**. Click it and it fills: that video runs whoever is at the computer, the ask is recorded in `nonai_upscale_request.json`, and the run that starts it is brought forward instead of waiting out the rest of the ten-minute interval. Click it again and it goes hollow: the video waits until you are away, as the rest do, and an encode already running is paused again within seconds. A video whose upscale has finished stays in the first row, with no arrow, until Evolver's next run replaces the original with it.

The window reads the queue and makes its changes off its own thread, so a run busy starting an encode never stops it answering the mouse.

**Watching it**: every tick appends one line to `evolver.log` — `Non-AI enhancement: started=... in_flight=... promoted=... stopped=... failed=... pending=... left=...h done=...%` — so a `grep "Non-AI"` over the log is the quickest status. While an encode runs, `in_flight` carries its progress, e.g. `in_flight=other/0 unsorted/clip.mp4 (37% encoded)`, measured by probing the duration written to the growing partial so far (the first minute or two may show no percentage while the file's header lands); a frozen encode reads `… [suspended: user present]`. What's encoding right now (source, output, pid, start time, and how long it has spent suspended) sits in `nonai_upscale_job.json`, and the encode's own stderr streams to `nonai_upscale_ffmpeg.log`. The same per-tick summary — including `in_flight_percent` — lands in each run's record, visible in the main window's run history under the **Enhance non-AI videos** stage row, which reads e.g. `180 queued (41.5h left, 29% done)`.

**How far along it is** is weighed by running time, not by video count, because the two say different things: the day it was written the library was 59% upscaled by video and 29% by running time, the short videos having gone first. The project is what the queue holds plus what the library already has an upscale of — however that upscale was made, since a good part of the library was done by hand in the Topaz GUI before this stage existed. A video the project cannot reach is in neither total: one parked in a sub-stage that still wants a human with a trimmer, one the skip list retired, one sitting in a bucket's "good to go" that nobody asked to re-encode. The running times come off the sidecars the **Set video kinds** stage writes, so this costs a walk and a JSON read per video rather than four hundred ffprobe spawns every ten minutes; until that stage has been over the library, videos with no recorded time are counted apart (`… 12 not yet measured`) and left out of both totals rather than guessed at.

In-flight state lives in `%LOCALAPPDATA%\Evolver\` (`nonai_upscale_job.json`, `nonai_upscale_attempts.json`, `nonai_upscale_cooldown.json`, plus the encode's `nonai_upscale_ffmpeg.log`) — deliberately *outside* the project tree, because the file sync service covering it kept renaming the in-flight job file to `nonai_upscale_job [conflicted N].json` mid-run, which orphaned live encodes and let new ones stack on top. As a backstop, if the job file is ever lost while a lone Topaz encode of ours is still running, the stage re-identifies it from the process's own command line and adopts it back under supervision instead of starting another. Quitting the tray app does not kill the encode; the next session picks it back up from the state file.

## Finding a video after it moves

Each library video carries one ID, `id` at the top of its metadata sidecar, given out the first time any app asks for it (`app_support.video_ids`). The apps that remember a video name it by that ID instead of its path: a Genaumacher session and a Scripture project as `video_id`, Fun Time's watch counts as the key of the video's row, and a carved clip's scene as `clip.full_video_id`. Every stage that moves a video takes its sidecar with it, so the ID goes where the video goes, and each app finds the video by the ID wherever it now is; no app's records are rewritten after a move. A video moved by hand outside Evolver leaves its sidecar behind and so loses its ID, along with its favorite and watch weight. Each copy of a video's record onto another file, such as the non-AI upscale's carry from its original, leaves the ID behind, since the copy is another file.

## Origenerator's gallery entries

A video another site made shows in Origenerator's gallery, under a workflow named for the site. Evolver is the one that knows when such a video has been filed and upscaled, so Evolver says when; the code that writes a gallery row stays Origenerator's, in one copy. Origenerator publishes a command for it in `origenerator_gallery_contract.json` (`outside_video_entries_command`), the way it publishes the one for its work while closed, and `tasks/origenerator_commands.py` runs that command out of Origenerator's own checkout and interpreter: after each upscale the Upscale stage files, unless Origenerator sent the video itself, and once in every run at the end of Update weights. The command writes nothing twice, brings back nothing that waits in Origenerator's Trash or was deleted for good there, and works whether or not Origenerator is open; an open Origenerator shows what it wrote at its next reading of the gallery. An Origenerator that publishes no such command is left alone.

The AI videos' values go to the gallery the same way, through the `records_command` Origenerator publishes there, one verb for each: `record` hands a site's scraped record of a video (and brings a Kino upscale with no row in), `upscaled` what made an upscale, `watched` every AI video's watch totals, and `favorite` each `favorite` or `unfavorite` the phone made. Each answers how many videos it found a row for; a record the gallery does not take stays in Evolver's state for the next run.

## What both apps watched

Fun Time counts what its Funestras complete, skip and lock in `fun_time/state/watch_stats.json`. Warm Gun, on the phone, writes the same events — and `favorite`, `unfavorite`, `trash` — one JSON line each into `*.jsonl` files in Warm Gun's journal folder (`warm_gun_journal_dir` in the settings all of Haglio shares), a folder inside the library so the file sync that carries the videos carries the journal here too. While the app still writes to a folder of its own outside the library, name that folder as `warm_gun_outbox` in the content overlay and it is read as well — a line reached through both folders counts once, so the app can be changed and the folder retired without a day where the two sides disagree. While the drive that folder is on is not there, the stage leaves every weight and the phone's favorites as they were, rather than weigh every video without the viewing the folder holds, and says so in the log. A line is `{"t": <unix seconds>, "event": "...", "path": "..."}`, the path relative to the lane the phone played it from: `1_sorted/<source>/<orientation>/<file>`, `non_AI/<bucket>/...`, or `genau/<Genau's flicks folder>/<file>`, which lines written before that folder was renamed spell `genau/clips/<file>`. Every journal in the folder is read and a line that appears in two of them counts once.

The **Update weights** stage sums the two for every library video. An AI video's totals — Fun Time's counts kept under the video's path and under the id its old sidecar gave it, which the gallery keeps as `library_id`, with the phone's — go to Origenerator's gallery in one `watched` call, and a phone favorite of one goes there with `favorite`. Every other video's are kept on its sidecar:

```json
"watch": {"completions": 4, "skips": 1, "locks": 1, "weight": 4.0},
"favorite": true,
"web_url": "https://example.com/gallery/101"
```

`weight` is the playback multiplier both apps shuffle by: 2 to the power of `(completions + 3·locks − skips) / 3`, clamped to an eighth and eightfold. Neither app keeps the formula; a sidecar with no `watch` block weighs 1. `favorite` is present only when true, and is the one place a favorite is kept: Fun Time marks one at a lock, with the `web_url` of the page a website's video came from, and takes it off at a discard, and this stage marks a favorite or unfavorite from the phone exactly once — the last one applied is kept in `%LOCALAPPDATA%\Evolver\warm_gun_favorites.json` — so a favorite undone in Fun Time stays undone. Both write it through `app_support.favorites`.

## Run manually (CLI)

From the repo root, on the project venv (a python off PATH has none of the
sibling packages Evolver imports):

```bash
.venv/Scripts/python.exe evolver.py
```

A command-line run that finds the tray (or any other Evolver) in the middle of a run starts nothing, says so in the log, and exits 1.

## Matching carved clips to their scenes

A clip carved out of a compilation is a literal excerpt of a full scene, but
the filenames cannot say which one: the scenes are named for a performer and a
hash, with no movie title to match against. So the answer comes from the
frames. `tasks/clip_match.py` samples both sides down to small gray
thumbnails, hashes each frame as a grid of light and dark cells, and looks for
the offset at which a clip's run of hashes sits inside a scene's; black bars are
cropped off first, since a hash says where things are in the frame and a
pillarboxed clip has moved its whole content inward. What it finds is written
into the clip's sidecar as `clip.full_video` and `clip.scene_offset`, which is
what the Transfer scene funscripts to clips and Transfer clip funscripts to scenes stages carry a funscript by, and what
The Main Funestra steps from a clip to its scene by.

It is not a pipeline stage: it reads every candidate video end to end, which
takes minutes over a library of hundreds, where the pipeline holds itself to
eleven and runs every ten. Run it by hand after the library has gained scenes or
clips worth matching:

```bash
python tools/run_stage.py clip_match
```

Only the `2D/non_AI` library is searched, that being where carved clips and the
scenes they came from both live. A scene is any video with no `clip` record on
its sidecar; every version of one cut is folded together so only the cheapest is
decoded. Every clip whose frames are found in a scene is linked to it, each to
the scene that holds it best, so one scene can have many clips. A clip's own
version family (the one `tasks/nonai_group.py` records) is offered a linked
version's answer rather than told it, since a family read off names can hold two
genuinely different cuts.

## One-time correspondence check

To run the same check by hand:

```bash
python check_correspondence.py
```

Output reports any mismatches — upscales without their `1_sorted` video, `1_sorted` videos without their upscale, upscale names found in more than one place, and Genau flicks missing from Genau's folder. The scheduled flow now runs this same check automatically after any needed upscale work is finished, and after the duplicate-size scan.

## Logs

- Log file: `evolver.log`
- Each run logs sort, scripts-sync, bookmark-sync, prompt-scrape, upscale, duplicate-scan, and correspondence summary counts

## Test suite

The suite runs under `pytest` (configured in `pyproject.toml`) and is enforced in
CI: the **merge gate (full suite)** workflow runs every test on windows-latest for
each pull request and is a required check on the merge queue, so a red tree cannot
land on `main`.

Install the dev extras once, then run from repo root:

```bash
pip install -e ".[dev]"
python -m pytest -q
```

What is covered:

- Shape detection logic (`util/ffprobe.py`) via mocked `ffprobe` output
- Sort-stage collision behavior and empty-dir cleanup (`tasks/sort.py`)
- Duplicate-size scan for likely same-content source videos (`check_duplicate_sizes.py`)
- Funscript alignment so `videos/scripts/scripts` mirrors `videos/videos` when basename matches are unique within the same `AI` or `non_AI` tree, or within the script's own source folder, plus version-copy support for processed/original counterparts (`tasks/scripts_sync.py`)
- Correspondence rules for `<sorted_stem>_topaz<ext>` matching (`check_correspondence.py`)
- Scheduler flow behavior, including the pending-work check that decides whether the upscale runs (`evolver.py`)
- Already-processed detection (`tasks/upscale.py`)
- Partial-file handling across upscale cleanup and downstream scanners (`tasks/upscale.py`, `check_correspondence.py`, `tasks/prompt_scrape.py`, `tasks/sort.py`)
- Non-AI candidate discovery, priority order, and the detached-encode lifecycle: launch, in-flight, promote, retry, skip-list, and stuck-job kill (`tasks/nonai_upscale.py`)
- Single-instance ownership and the duplicate-launch handoff, both halves of it: that a second launch opens the running instance's window, and that the running instance is listening for one (`gui/single_instance.py`, `gui/app.py`)
- That no launch ends without saying why, whether it fails the handoff or crashes before there is a window (`gui/app.py`, `tray_app.py`)

## Output temp-file contract

The upscale writes Topaz output to a temporary file outside the library, where pCloud never syncs it half written, before promoting it to the final `_topaz` path.

- Temp files are named `<stem>.partial.<uuid>`, with no video extension, so no player lists an unfinished encode
- Temp files are not considered valid library videos
- Shared filtering and cleanup lives in `util/media_files.py`
- On each upscale run, stale partial outputs of earlier runs are deleted before new work starts

For a concise maintainer-oriented summary, see `docs/maintenance_notes.md`.

## Notes

- Nothing Evolver runs deletes a video sent to Trash: one in the `trash` folder inside Kino's or Genau's own stays there, with its `1_sorted` source, its metadata and its funscripts, until Delete Permanently in Origenerator's Trash, or for a non-AI video in **Review non-AI trash...**, deletes it.
- Scripts Sync always runs. It first moves a script when its basename matches exactly one video in the same `AI` or `non_AI` tree within `videos/videos` (or exactly one in the script's own source folder), then fills in missing counterpart funscripts for matching processed/original video versions when it can do so unambiguously.
- Bookmarks Sync resolves the Chrome profile from Chrome's `Local State` and rewrites the `Fun Time Faves` folder on that profile's bookmarks bar from the `web_url` of every favorite whose video is still there, skipping the run when the library's records cannot be reached.
- Transfer Prompts skips any video whose prompt Origenerator's gallery already has. A video whose scrape fails (for example, its source page was deleted) is marked failed in `scraped_records.json` so it is not retried every run; take its entry out of the file's `failed` section to force a retry. The current scraper only extracts Provider prompts.
- Upscale runs whenever pending work exists, even if nothing new arrived in `0_inbox` during that scheduler tick, and is conservative by default: at most `config.UPSCALE_BATCH_LIMIT` videos per run.
- If CPU usage is already above `config.CPU_BUSY_SKIP_THRESHOLD_PCT`, Evolver skips the upscale for that scheduler tick instead of competing with other work.
- If free disk space drops below `config.LOW_DISK_WARNING_GB`, Evolver stops the upscale early and warns instead of continuing toward a full disk.
- Enhance non-AI videos always runs so it can check on its detached encode — suspending or resuming it to match the user's presence — but only launches a new one when the AI queue is drained, the user is away, and the computer is otherwise quiet.
- Duplicate Check flags likely duplicates by exact filesize, and the Correspondence Check is the final integrity check; either popup points you to `evolver.log` for the full details.
- Errors are shown in a Windows alert dialog.
- Existing output checks prevent duplicate processing.
