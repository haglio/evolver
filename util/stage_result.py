from __future__ import annotations


class StageResult:
    @property
    def ok(self) -> bool:
        return True

    @property
    def needs_an_eye(self) -> bool:
        return False

    @property
    def unexpected_library_changes(self) -> tuple[str, ...]:
        return ()

    @property
    def skip_reason(self) -> str | None:
        return None
