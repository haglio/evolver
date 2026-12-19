from __future__ import annotations

from pathlib import Path

from app_support.json_store import locked_update, read_json_or_empty

from util.media_files import path_key

_RECORDS = "records"
_FAILED = "failed"


class ScrapedRecords:
    def __init__(self, file: Path) -> None:
        self._file = file
        self._contents: dict | None = None

    def staged(self, video: Path) -> dict | None:
        entry = self._section(_RECORDS).get(path_key(video))
        return None if entry is None else entry["record"]

    def waiting(self) -> list[tuple[Path, dict]]:
        return [(Path(entry["upscale"]), entry["record"])
                for entry in self._section(_RECORDS).values()]

    def stage(self, video: Path, record: dict) -> None:
        self._change(_RECORDS, path_key(video), {"upscale": str(video), "record": record})

    def drop(self, video: Path) -> None:
        self._change(_RECORDS, path_key(video), None)

    def failed(self, video: Path) -> bool:
        return path_key(video) in self._section(_FAILED)

    def mark_failed(self, video: Path, error: BaseException) -> None:
        self._change(_FAILED, path_key(video), f"{video.name}\n{error}")

    def _section(self, name: str) -> dict:
        if self._contents is None:
            self._contents = read_json_or_empty(self._file)
        section = self._contents.get(name)
        return section if isinstance(section, dict) else {}

    def _change(self, name: str, key: str, value: object) -> None:
        def changed(current: dict) -> dict:
            section = dict(current.get(name) or {})
            if value is None:
                section.pop(key, None)
            else:
                section[key] = value
            return {**current, name: section}

        self._contents = locked_update(self._file, changed)
