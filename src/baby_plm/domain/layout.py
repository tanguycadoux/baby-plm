"""Position of operations in the node view.

This is presentation data: it is saved with the project but kept apart
from the business model.
"""

from dataclasses import dataclass
from enum import Enum


@dataclass(frozen=True, slots=True)
class Position:
    """Position of a node in scene coordinates."""

    x: float
    y: float


class LayoutMode(Enum):
    """How the nodes of the node view are placed.

    ``MANUAL``: the user places them freely. ``AUTOMATIC``: the view
    computes their places from the dependencies, after every change.
    """

    MANUAL = "manual"
    AUTOMATIC = "automatic"
