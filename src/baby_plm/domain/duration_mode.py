"""How the duration of an operation is obtained."""

from enum import Enum


class DurationMode(Enum):
    """Origin of an operation's estimated duration.

    ``MANUAL``: entered by the user. ``COMPUTED``: derived from the
    operation's children (meaningful for groups only).
    """

    MANUAL = "manual"
    COMPUTED = "computed"
