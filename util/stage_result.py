from __future__ import annotations


class StageResult:
    skip_reason: str | None = None

    @property
    def ok(self) -> bool:
        return True

    @property
    def needs_an_eye(self) -> bool:
        return False

    @property
    def unexpected_library_changes(self) -> tuple[str, ...]:
        return ()
