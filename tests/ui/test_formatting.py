"""Tests for display formatting."""

from datetime import timedelta

import pytest

from baby_plm.ui.formatting import format_duration


@pytest.mark.parametrize(
    ("duration", "expected"),
    [
        (timedelta(0), "0 min"),
        (timedelta(minutes=45), "45 min"),
        (timedelta(hours=2), "2 h"),
        (timedelta(hours=1, minutes=5), "1 h 05 min"),
        (timedelta(days=1, hours=1), "25 h"),
        (timedelta(seconds=89), "1 min"),
    ],
)
def test_format_duration(duration: timedelta, expected: str) -> None:
    assert format_duration(duration) == expected
