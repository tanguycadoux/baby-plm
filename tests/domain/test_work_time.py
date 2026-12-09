"""Tests for the working-time conventions."""

from datetime import timedelta

from baby_plm.domain import WORK_DAY, WORK_HOUR, WORK_MONTH, WORK_WEEK


def test_ms_project_conventions() -> None:
    assert WORK_HOUR == timedelta(hours=1)
    assert WORK_DAY == timedelta(hours=8)
    assert WORK_WEEK == 5 * WORK_DAY == timedelta(hours=40)
    assert WORK_MONTH == 20 * WORK_DAY == timedelta(hours=160)
