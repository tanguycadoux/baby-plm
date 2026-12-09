"""Formatting of domain values for display, and parsing of what the user types.

Durations are working time: days, weeks and months follow the domain's
conventions (``baby_plm.domain.work_time``: 1 j = 8 h, 1 sem = 5 j,
1 mois = 20 j).
"""

import re
from dataclasses import dataclass
from datetime import timedelta

from baby_plm.domain import WORK_DAY, WORK_HOUR, WORK_MONTH, WORK_WEEK

MINUTE = timedelta(minutes=1)
MINUTES_PER_HOUR = 60


@dataclass(frozen=True, slots=True)
class _Unit:
    symbol: str  # as displayed
    length: timedelta
    pattern: str  # accepted spellings, case-insensitive


# From the largest unit to the smallest.
_UNITS = (
    _Unit("mois", WORK_MONTH, r"mois"),
    _Unit("sem", WORK_WEEK, r"semaines?|sem"),
    _Unit("j", WORK_DAY, r"jours?|jrs?|j"),
    _Unit("h", WORK_HOUR, r"heures?|h"),
    _Unit("min", MINUTE, r"minutes?|min|mn|m"),
)
_HOURS = 3
_MINUTES = 4

_NUMBER = r"\d+(?:[.,]\d+)?"
_TERM = re.compile(
    rf"\s*(?P<number>{_NUMBER})\s*"
    rf"(?:(?P<unit>{'|'.join(f'(?:{u.pattern})' for u in _UNITS)})(?![^\W\d_]))?",
    re.IGNORECASE,
)
_CLOCK = re.compile(r"(?P<hours>\d+)\s*:\s*(?P<minutes>\d{2})")  # « 1:30 »


class DurationFormatError(ValueError):
    """The text typed by the user is not a duration."""


def format_duration(duration: timedelta) -> str:
    """Format a duration with its largest working-time units, to the minute.

    Zero parts are left out: « 2 sem 3 j », « 1 j 4 h », « 1 h 05 min »
    (minutes take two digits after hours), « 1 mois », « 45 min ».
    """
    remaining = round(duration / MINUTE) * MINUTE
    parts: list[str] = []
    for index, unit in enumerate(_UNITS):
        count, remaining = divmod(remaining, unit.length)
        if not count:
            continue
        padded = index == _MINUTES and bool(parts) and parts[-1].endswith(" h")
        parts.append(f"{count:02d} min" if padded else f"{count} {unit.symbol}")
    return " ".join(parts) or "0 min"


def parse_duration(text: str) -> timedelta | None:
    """Read a duration typed by the user, rounded to the minute.

    The text is a sequence of numbers, each followed by a unit, from the
    largest unit to the smallest, each unit at most once: « 1 mois 1 sem
    3 j 2 h 30 min », « 5j », « 2,5 j », « 1h30 ». Units: mois ; sem,
    semaine(s) ; j, jr(s), jour(s) ; h, heure(s) ; min, mn, m, minute(s),
    case-insensitive. The last number may have no unit: minutes, alone
    (« 45 ») or after hours (« 1 h 30 »), where they must be below 60.
    « 1:30 » is also accepted. Blank text means no duration (None).
    Raise ``DurationFormatError`` for anything else.
    """
    text = text.strip()
    if not text:
        return None
    clock = _CLOCK.fullmatch(text)
    if clock is not None:
        return _clock_duration(text, int(clock["hours"]), int(clock["minutes"]))
    total = timedelta(0)
    previous: int | None = None  # index of the last unit read
    position = 0
    while position < len(text):
        term = _TERM.match(text, position)
        if term is None:
            raise DurationFormatError(text)
        position = term.end()
        index = _unit_index(term["unit"], previous, at_end=position == len(text))
        if index is None or (previous is not None and index <= previous):
            raise DurationFormatError(text)
        amount = float(term["number"].replace(",", "."))
        if previous == _HOURS and index == _MINUTES and amount >= MINUTES_PER_HOUR:
            raise DurationFormatError(text)
        total += amount * _UNITS[index].length
        previous = index
    return round(total / MINUTE) * MINUTE


def _unit_index(unit: str | None, previous: int | None, at_end: bool) -> int | None:
    """Index of the unit of a term, None if it cannot be told."""
    if unit is None:  # bare number: minutes, alone or after hours, at the end
        return _MINUTES if at_end and previous in (None, _HOURS) else None
    for index, candidate in enumerate(_UNITS):
        if re.fullmatch(candidate.pattern, unit, re.IGNORECASE):
            return index
    return None


def _clock_duration(text: str, hours: int, minutes: int) -> timedelta:
    if minutes >= MINUTES_PER_HOUR:
        raise DurationFormatError(text)
    return timedelta(hours=hours, minutes=minutes)
