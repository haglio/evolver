from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_ran_out: ContextVar[list[bool] | None] = ContextVar("_ran_out", default=None)


@contextmanager
def watched() -> Iterator[Callable[[], bool]]:
    ran_out: list[bool] = []
    token = _ran_out.set(ran_out)
    try:
        yield lambda: bool(ran_out)
    finally:
        _ran_out.reset(token)


def note() -> None:
    ran_out = _ran_out.get()
    if ran_out is not None:
        ran_out.append(True)
