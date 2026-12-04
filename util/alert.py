# Qt is imported inside the call: the startup crash reporter comes through here when PySide6 may be what failed to import.

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Collection, Sequence
from pathlib import Path

from app_support.work_on_this import WorkOnThis

from local_state import CHECKOUT, LOCAL_STATE_DIR

log = logging.getLogger(__name__)

ICON_FILE = CHECKOUT / "icon.ico"
ERRORS_SHOWN_FILE = LOCAL_STATE_DIR / "errors_shown_while_they_last.json"
WORK_ON_THIS = WorkOnThis("Evolver", CHECKOUT, "Evolver's log, its Run history")


def show_error(title: str, message: str, links: Sequence[tuple[str, Path]] = (), *,
               dismissible: bool = False, same_errors: Collection[str] | None = None,
               work_on_this: bool = True) -> bool:
    if work_on_this and not _any_new(title, [message] if same_errors is None else same_errors):
        log.info("Not showing %s again: the same error is still happening since its window was shown", title)
        return False
    return _show(title, message, links, error=True, dismissible=dismissible,
                 work_on_this=WORK_ON_THIS if work_on_this else None)


def report_check(title: str, *, failing: bool, message: Callable[[], str],
                 links: Sequence[tuple[str, Path]] = ()) -> None:
    if not failing:
        forget_errors(title)
        return
    log.info("Showing the %s window", title)
    show_error(title, message(), links=links)
    log.info("The %s window closed", title)


def forget_errors(title: str, *, except_for: Collection[str] = ()) -> None:
    try:
        shown = _read_shown()
        still = sorted(set(shown.get(title, ())) & {_fingerprint(title, error) for error in except_for})
        if still:
            shown[title] = still
        else:
            shown.pop(title, None)
        _write_shown(shown)
    except Exception:
        log.exception("Could not forget the errors of %s that went away", title)


def show_warning(title: str, message: str) -> bool:
    return _show(title, message, (), error=False)


def _show(title: str, message: str, links: Sequence[tuple[str, Path]], *, error: bool,
          work_on_this: WorkOnThis | None = None, **look: object) -> bool:
    try:
        from shared_ui import alert as family  # noqa: PLC0415  (see the module docstring)
        from shared_ui.preview_icon import app_icon  # noqa: PLC0415  (see the module docstring)

        from util.preview import shown_as  # noqa: PLC0415  (see the module docstring)

        shown = shown_as()
        icon = ICON_FILE if shown is None else app_icon(ICON_FILE, shown)
        found = [family.Link(text, target) for text, target in links]
        if error:
            return family.show_error(title, message, icon=icon, links=found, work_on_this=work_on_this, **look)
        return family.show_warning(title, message, icon=icon, links=found, **look)
    except Exception:
        log.exception("Could not open the alert dialog: %s", title)
        targets = "\n".join(str(target) for _text, target in links)
        _fall_back_to_windows(title, f"{message}\n\n{targets}" if targets else message, work_on_this)
        return False


def _any_new(title: str, errors: Collection[str]) -> bool:
    try:
        shown = _read_shown()
        had = set(shown.get(title, ()))
        now = {_fingerprint(title, error) for error in errors}
        if now <= had:
            return False
        shown[title] = sorted(had | now)
        _write_shown(shown)
    except Exception:
        log.exception("Could not read or write the errors already shown: %s", title)
    return True


def _fingerprint(title: str, error: str) -> str:
    return hashlib.sha256(f"{title}\n{error}".encode()).hexdigest()


def _read_shown() -> dict[str, list[str]]:
    record = ERRORS_SHOWN_FILE
    return json.loads(record.read_text(encoding="utf-8")) if record.exists() else {}


def _write_shown(shown: dict[str, list[str]]) -> None:
    ERRORS_SHOWN_FILE.parent.mkdir(parents=True, exist_ok=True)
    ERRORS_SHOWN_FILE.write_text(json.dumps(shown, sort_keys=True), encoding="utf-8")


def _fall_back_to_windows(title: str, message: str, work_on_this: WorkOnThis | None) -> None:
    try:
        from app_support.win32 import show_error_popup  # noqa: PLC0415  (see the module docstring)

        show_error_popup(title, message, app_icon=ICON_FILE, work_on_this=work_on_this)
    except Exception:
        log.exception("Could not open the Windows dialog either: %s", title)
