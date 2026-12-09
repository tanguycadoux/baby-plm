"""Formatting of domain values for display, and parsing of what the user types."""

import re
from datetime import timedelta

SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60

_NUMBER = r"\d+(?:[.,]\d+)?"
_HOURS_UNIT = r"h(?:eures?)?"
_MINUTES_UNIT = r"m(?:in(?:utes?)?|n)?"
_DURATION = re.compile(
    rf"""
    (?:(?P<hours>{_NUMBER})\s*{_HOURS_UNIT})?   # « 1 h », « 1,5 h »
    \s*
    (?:(?P<minutes>{_NUMBER})\s*(?:{_MINUTES_UNIT})?)?  # « 30 », « 30 min »
    """,
    re.VERBOSE | re.IGNORECASE,
)
_CLOCK = re.compile(r"(?P<hours>\d+)\s*:\s*(?P<minutes>\d{2})")  # « 1:30 »


class DurationFormatError(ValueError):
    """The text typed by the user is not a duration."""


def format_duration(duration: timedelta) -> str:
    """Format a duration as hours and minutes, e.g. « 1 h 30 min »."""
    total_minutes = round(duration.total_seconds() / SECONDS_PER_MINUTE)
    hours, minutes = divmod(total_minutes, MINUTES_PER_HOUR)
    if hours and minutes:
        return f"{hours} h {minutes:02d} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


def parse_duration(text: str) -> timedelta | None:
    """Read a duration typed by the user, rounded to the minute.

    Accepts what ``format_duration`` writes (« 1 h 05 min ») and the usual
    shorthands: « 1h30 », « 1 h 30 », « 90 min », « 90 mn », « 1,5 h »,
    « 1.5h », « 1:30 », or a bare number of minutes (« 45 »). Units are
    case-insensitive and spaces optional. Blank text means no duration
    (None). Minutes after hours must be below 60. Raise
    ``DurationFormatError`` for anything else.
    """
    text = text.strip()
    if not text:
        return None
    match = _CLOCK.fullmatch(text) or _DURATION.fullmatch(text)
    if match is None or not any(match.groups()):
        raise DurationFormatError(text)
    hours = _number(match["hours"])
    minutes = _number(match["minutes"])
    if match["hours"] and minutes >= MINUTES_PER_HOUR:
        raise DurationFormatError(text)
    return timedelta(minutes=round(hours * MINUTES_PER_HOUR + minutes))


def _number(text: str | None) -> float:
    return float(text.replace(",", ".")) if text else 0.0
