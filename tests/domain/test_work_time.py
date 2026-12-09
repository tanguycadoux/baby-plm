"""Tests for the working-time conventions."""

from datetime import timedelta

from baby_plm.domain import WORK_DAY, WORK_HOUR, WORK_MONTH, WORK_WEEK


def hours(duration: timedelta) -> float:
    return duration / timedelta(hours=1)


def test_ms_project_conventions() -> None:
    assert hours(WORK_HOUR) == 1
    assert hours(WORK_DAY) == 8
    assert hours(WORK_WEEK) == 40
    assert hours(WORK_MONTH) == 160
