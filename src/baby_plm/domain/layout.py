"""Position of operations in the node view.

This is presentation data: it is saved with the project but kept apart
from the business model.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Position:
    """Position of a node in scene coordinates."""

    x: float
    y: float
