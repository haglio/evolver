# Maintenance Notes

## Finalized vs partial video files

Evolver writes Topaz output to a temporary file outside the library, under `unfinished_encodes` in its local state folder (`ai` and `non_ai`, one per stage), and moves it into the library only once the encode is whole. pCloud syncs the library, and a file it meets half written it can rename as a conflicted copy while ffmpeg is still writing it, which leaves nothing to file when the encode ends. The two folders are apart because each stage clears its own leftovers, and one must never take the other's encode in flight.

- Temporary outputs are named `<stem>.partial.<uuid>`, with no video extension, so Fun Time, Nau, Genau and anything else that lists videos by extension never takes an unfinished encode for a video.
- ffmpeg is told the container with `-f mp4`, since the name gives it nothing to infer one from.
- Stages that scan for videos must ignore partial files. Any name holding `.partial.` is one, whatever it ends in: Origenerator's exports into the inbox still end in `.mp4` while they copy.
- The upscale stage (`tasks/upscale.py`) removes any stale partial outputs from its folder before starting new work.
- The non-AI stage (`tasks/nonai_upscale.py`) does the same in its own, sparing only the tmp file its live detached job is still writing.

The shared helpers for this contract live in `util/media_files.py`:

- `partial_path()` and `partial_stem()`
- `is_partial_path()`
- `is_finalized_video_file()`
- `library_videos()` and `library_files()`
- `remove_partial_files()`

If a future change adds a new stage that scans video trees, prefer `library_videos(...)` instead of open-coding `rglob("*")` plus an extension check.

`tasks/stray_files.py` is the one deliberate exception. It exists to look at what `library_videos()` filters *out*, so it lists every file with `library_files()`, and skips partial files by name: an in-flight write is neither a stray to fix nor news to report.

## Tests that protect this behavior

- `tests/test_media_files.py` covers the name, and the sweep.
- `tests/test_upscale.py` and `tests/test_nonai_upscale.py` cover what each stage writes and what it sweeps.
- `tests/test_stray_files.py`, `tests/test_correspondence.py`, `tests/test_prompt_scrape.py` and `tests/test_lanes.py` cover scans that must pass partial files by.

When modifying temp-file naming, output promotion, or library scans, run:

```bash
.venv/Scripts/python.exe -m pytest
```
