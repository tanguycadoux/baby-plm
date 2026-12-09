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
        (timedelta(seconds=89), "1 min"),
        (timedelta(hours=8), "1 j"),
        (timedelta(hours=12), "1 j 4 h"),
        (timedelta(hours=25), "3 j 1 h"),
        (timedelta(hours=40), "1 sem"),
        (timedelta(hours=104), "2 sem 3 j"),
        (timedelta(hours=80), "2 sem"),
        (timedelta(hours=160), "1 mois"),
        (timedelta(hours=8, minutes=30), "1 j 30 min"),
        (timedelta(hours=9, minutes=5), "1 j 1 h 05 min"),
        (timedelta(hours=160 + 40 + 24 + 2, minutes=30), "1 mois 1 sem 3 j 2 h 30 min"),
        (timedelta(hours=400), "2 mois 2 sem"),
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
        ("5j", timedelta(hours=40)),
        ("5 j", timedelta(hours=40)),
        ("1 jour", timedelta(hours=8)),
        ("3 jours", timedelta(hours=24)),
        ("2 jrs", timedelta(hours=16)),
        ("1 jr", timedelta(hours=8)),
        ("2 sem", timedelta(hours=80)),
        ("1 semaine", timedelta(hours=40)),
        ("3 semaines", timedelta(hours=120)),
        ("1 mois", timedelta(hours=160)),
        ("1 MOIS", timedelta(hours=160)),
        ("1 sem 2 j", timedelta(hours=56)),
        ("1 j 4 h", timedelta(hours=12)),
        ("1j4h30", timedelta(hours=12, minutes=30)),
        ("2,5 j", timedelta(hours=20)),
        ("0.5 sem", timedelta(hours=20)),
        ("1 mois 1 sem 3 j 2 h 30 min", timedelta(hours=226, minutes=30)),
        ("1 j 30 min", timedelta(hours=8, minutes=30)),
        ("10 j", timedelta(hours=80)),
    ],
)
def test_parse_duration(text: str, expected: timedelta) -> None:
    assert parse_duration(text) == expected


@pytest.mark.parametrize("text", ["", "   "])
def test_blank_text_means_no_duration(text: str) -> None:
    assert parse_duration(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "h",
        "min",
        "abc",
        "-1",
        "1 h 60",
        "1:5",
        "1:75",
        "1 h h",
        "30 min 1 h",
        "1,",
        "1 j 30",
        "1 h 2 j",
        "1 j 1 j",
        "30 1 h",
        "1 hx",
        "2 ans",
        "1 jourx",
    ],
)
def test_parse_duration_rejects_other_text(text: str) -> None:
    with pytest.raises(DurationFormatError):
        parse_duration(text)


@pytest.mark.parametrize(
    "minutes", [0, 5, 45, 60, 65, 479, 480, 481, 2400, 9600, 9600 + 2400 + 480 + 65]
)
def test_parsing_reads_back_the_formatted_duration(minutes: int) -> None:
    duration = timedelta(minutes=minutes)

    assert parse_duration(format_duration(duration)) == duration


def test_round_trip_across_days_weeks_and_months() -> None:
    steps = [*range(0, 24 * 60, 7), *range(0, 2000 * 60, 301)]
    for minutes in steps:
        duration = timedelta(minutes=minutes)
        assert parse_duration(format_duration(duration)) == duration, minutes
