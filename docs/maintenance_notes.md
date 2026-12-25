# Maintenance Notes

## Finalized vs partial video files

Evolver writes Topaz output to a temporary file outside the library, under `unfinished_encodes/non_ai` in its local state folder, and moves it into the library only once the encode is whole. pCloud syncs the library, and a file it meets half written it can rename as a conflicted copy while ffmpeg is still writing it, which leaves nothing to file when the encode ends.

- A non-AI video is first copied whole to an `originals` folder in there, and Topaz reads that copy, so pCloud restarting during the encode's hours cannot spoil it. The copy is deleted once the encode is over.
- Temporary outputs are named `<stem>.partial.<uuid>`, with no video extension, so Fun Time, Nau, Genau and anything else that lists videos by extension never takes an unfinished encode for a video.
- ffmpeg is told the container with `-f mp4`, since the name gives it nothing to infer one from.
- Stages that scan for videos must ignore partial files. Any name holding `.partial.` is one, whatever it ends in:
- The non-AI stage (`tasks/nonai_upscale.py`) removes any stale partial outputs from its folder before starting new work, sparing only the tmp file its live detached job is still writing.

A partial's name comes from `app_support.video_names.partial_path()`, which Origenerator's enhancing uses too. The helpers that find and sweep partials live in `util/media_files.py`:

- `is_partial_path()`
- `library_videos()` and `library_files()`
- `remove_partial_files()`

If a future change adds a new stage that scans video trees, prefer `library_videos(...)` instead of open-coding `rglob("*")` plus an extension check.

`tasks/stray_files.py` is the one deliberate exception. It exists to look at what `library_videos()` filters *out*, so it lists every file with `library_files()`, and skips partial files by name: an in-flight write is neither a stray to fix nor news to report.

## Tests that protect this behavior

- `tests/test_media_files.py` covers the name, and the sweep.
- `tests/test_nonai_upscale.py` covers what the stage writes and what it sweeps.
- `tests/test_stray_files.py`, `tests/test_correspondence.py`, `tests/test_prompt_scrape.py` and `tests/test_lanes.py` cover scans that must pass partial files by.

When modifying temp-file naming, output promotion, or library scans, run:

```bash
.venv/Scripts/python.exe -m pytest
```
