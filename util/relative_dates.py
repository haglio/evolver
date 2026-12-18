from __future__ import annotations

import calendar
import datetime
import re

_RELATIVE_DATE_RE = re.compile(r"^(\d+)(mo|[mhdw])\s+ago$", re.IGNORECASE)


def today() -> datetime.date:
    return datetime.datetime.now().astimezone().date()


def as_iso_date(value: str) -> str:
    match = _RELATIVE_DATE_RE.match(value.strip())
    if not match:
        return _as_a_day_month_and_year(value)
    amount = int(match.group(1))
    unit = match.group(2).lower()
    now = today()
    if unit in {"m", "h"}:
        return now.isoformat()
    if unit == "d":
        return (now - datetime.timedelta(days=amount)).isoformat()
    if unit == "w":
        return (now - datetime.timedelta(weeks=amount)).isoformat()
    if unit == "mo":
        month = now.month - amount
        year = now.year
        while month < 1:
            month += 12
            year -= 1
        day = min(now.day, calendar.monthrange(year, month)[1])
        return datetime.date(year, month, day).isoformat()
    return value


_DAY_MONTH_YEAR_RE = re.compile(r"^(\d{1,2})\s+([A-Za-z]{3})[A-Za-z]*\s+(\d{4})$")
_MONTHS = {name.lower(): number for number, name in enumerate(calendar.month_abbr) if name}


def _as_a_day_month_and_year(value: str) -> str:
    match = _DAY_MONTH_YEAR_RE.match(value.strip())
    month = _MONTHS.get(match.group(2).lower()) if match else None
    if month is None:
        return value
    return datetime.date(int(match.group(3)), month, int(match.group(1))).isoformat()
