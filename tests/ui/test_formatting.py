"""Tests for display formatting."""

from datetime import timedelta

import pytest

from baby_plm.ui.formatting import (
    DurationFormatError,
    format_duration,
    parse_duration,
)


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


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1 h 05 min", timedelta(hours=1, minutes=5)),
        ("2 h", timedelta(hours=2)),
        ("45 min", timedelta(minutes=45)),
        ("45", timedelta(minutes=45)),
        ("0", timedelta(0)),
        ("1 h 30", timedelta(minutes=90)),
        ("1h30", timedelta(minutes=90)),
        ("1H30MIN", timedelta(minutes=90)),
        ("90 min", timedelta(minutes=90)),
        ("90 mn", timedelta(minutes=90)),
        ("90m", timedelta(minutes=90)),
        ("2 heures", timedelta(hours=2)),
        ("10 minutes", timedelta(minutes=10)),
        ("1,5 h", timedelta(minutes=90)),
        ("1.5h", timedelta(minutes=90)),
        ("0,25 h", timedelta(minutes=15)),
        ("1:30", timedelta(minutes=90)),
        ("  12 h  ", timedelta(hours=12)),
        ("1,4 min", timedelta(minutes=1)),
        ("150", timedelta(minutes=150)),
    ],
)
def test_parse_duration(text: str, expected: timedelta) -> None:
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "   "])
def test_blank_text_means_no_duration(text: str) -> None:
    assert parse_duration(text) is None


@pytest.mark.parametrize(
    "text",
    ["h", "min", "abc", "-1", "1 h 60", "1 j", "1:5", "1 h h", "30 min 1 h", "1,"],
)
def test_parse_duration_rejects_other_text(text: str) -> None:
    with pytest.raises(DurationFormatError):
        parse_duration(text)


@pytest.mark.parametrize("minutes", [0, 5, 45, 60, 65, 90, 600, 1505])
def test_parsing_reads_back_the_formatted_duration(minutes: int) -> None:
    duration = timedelta(minutes=minutes)

    assert parse_duration(format_duration(duration)) == duration
