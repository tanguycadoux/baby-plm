"""Working-time units: how long a day, a week and a month of work last.

Durations are amounts of working time, stored as plain ``timedelta``.
Days, weeks and months follow the MS Project conventions: a day is
8 hours of work, a week 5 days and a month 20 days. They are fixed for
now and may later become a project setting.

These are not calendar units: the GANTT (milestone 3) will lay working
time on a calendar of working days, where 10 days of work span two
calendar weeks.
"""

from datetime import timedelta

HOURS_PER_DAY = 8
DAYS_PER_WEEK = 5
DAYS_PER_MONTH = 20

WORK_HOUR = timedelta(hours=1)
WORK_DAY = HOURS_PER_DAY * WORK_HOUR
WORK_WEEK = DAYS_PER_WEEK * WORK_DAY
WORK_MONTH = DAYS_PER_MONTH * WORK_DAY
