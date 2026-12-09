"""Formatting of domain values for display."""

from datetime import timedelta

SECONDS_PER_MINUTE = 60
MINUTES_PER_HOUR = 60


def format_duration(duration: timedelta) -> str:
    """Format a duration as hours and minutes, e.g. « 1 h 30 min »."""
    total_minutes = round(duration.total_seconds() / SECONDS_PER_MINUTE)
    hours, minutes = divmod(total_minutes, MINUTES_PER_HOUR)
    if hours and minutes:
        return f"{hours} h {minutes:02d} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"
