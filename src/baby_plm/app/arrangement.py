"""Align and distribute nodes of the node view.

The offsets are computed from the boxes the items take on screen, given by
the caller (the view knows the sizes), by pure functions; the moves are
then recorded as one history entry.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from enum import Enum

from baby_plm.app.commands import MoveOperation
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import OperationId, Position

MIN_ALIGNED = 2
"""Fewest boxes that can be aligned."""
MIN_DISTRIBUTED = 3
"""Fewest boxes that can be distributed (the outer ones stay in place)."""


@dataclass(frozen=True, slots=True)
class Box:
    """Rectangle taken by an item, in scene coordinates (y going down)."""

    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height


@dataclass(frozen=True, slots=True)
class Offset:
    """Translation of a box."""

    dx: float
    dy: float


class Alignment(Enum):
    """Edge or center line the boxes are lined up on."""

    LEFT = "Aligner à gauche"
    CENTER = "Aligner au centre"
    RIGHT = "Aligner à droite"
    TOP = "Aligner en haut"
    MIDDLE = "Aligner au milieu"
    BOTTOM = "Aligner en bas"

    @property
    def text(self) -> str:
        """Name of the history entry."""
        return self.value


class Distribution(Enum):
    """Direction along which the boxes are spaced evenly."""

    HORIZONTAL = "Répartir horizontalement"
    VERTICAL = "Répartir verticalement"

    @property
    def text(self) -> str:
        """Name of the history entry."""
        return self.value


def alignment_offsets[K](
    boxes: Mapping[K, Box], alignment: Alignment
) -> dict[K, Offset]:
    """Offsets lining the boxes up, for the boxes that move.

    Left, top, right and bottom alignments use the outermost edge of the
    boxes on that side; centers use the middle of their bounding box.
    Fewer than two boxes are left as they are.
    """
    if len(boxes) < MIN_ALIGNED:
        return {}
    horizontal = alignment in (Alignment.LEFT, Alignment.CENTER, Alignment.RIGHT)
    target = _alignment_line(boxes.values(), alignment)
    offsets: dict[K, Offset] = {}
    for key, box in boxes.items():
        shift = target - _alignment_coordinate(box, alignment)
        if shift:
            offsets[key] = Offset(shift, 0.0) if horizontal else Offset(0.0, shift)
    return offsets


def distribution_offsets[K](
    boxes: Mapping[K, Box], distribution: Distribution
) -> dict[K, Offset]:
    """Offsets leaving equal gaps between the boxes, for the boxes that move.

    The boxes are taken in the order of their left (or top) edge, ties
    keeping the given order. The first and the last stay in place; the
    others are placed between them with equal gaps, which are negative
    if the boxes do not fit. Fewer than three boxes are left as they are.
    """
    if len(boxes) < MIN_DISTRIBUTED:
        return {}
    horizontal = distribution is Distribution.HORIZONTAL
    start: Callable[[Box], float] = (lambda b: b.x) if horizontal else (lambda b: b.y)
    size: Callable[[Box], float] = (
        (lambda b: b.width) if horizontal else (lambda b: b.height)
    )
    ordered = sorted(boxes.items(), key=lambda item: start(item[1]))
    first, last = ordered[0][1], ordered[-1][1]
    span = start(last) + size(last) - start(first)
    gap = (span - sum(size(box) for _, box in ordered)) / (len(ordered) - 1)
    offsets: dict[K, Offset] = {}
    position = start(first) + size(first) + gap
    for key, box in ordered[1:-1]:
        shift = position - start(box)
        if shift:
            offsets[key] = Offset(shift, 0.0) if horizontal else Offset(0.0, shift)
        position += size(box) + gap
    return offsets


def arrange_operations(
    stack: UndoStack, moves: Mapping[OperationId, Position], text: str
) -> None:
    """Move operations as one history entry named ``text``."""
    with stack.macro(text):
        for operation_id, position in moves.items():
            stack.push(MoveOperation(operation_id, position))


def _alignment_line(boxes: Collection[Box], alignment: Alignment) -> float:
    match alignment:
        case Alignment.LEFT:
            return min(box.x for box in boxes)
        case Alignment.RIGHT:
            return max(box.right for box in boxes)
        case Alignment.CENTER:
            return (min(b.x for b in boxes) + max(b.right for b in boxes)) / 2
        case Alignment.TOP:
            return min(box.y for box in boxes)
        case Alignment.BOTTOM:
            return max(box.bottom for box in boxes)
        case Alignment.MIDDLE:
            return (min(b.y for b in boxes) + max(b.bottom for b in boxes)) / 2


def _alignment_coordinate(box: Box, alignment: Alignment) -> float:
    match alignment:
        case Alignment.LEFT:
            return box.x
        case Alignment.RIGHT:
            return box.right
        case Alignment.CENTER:
            return box.x + box.width / 2
        case Alignment.TOP:
            return box.y
        case Alignment.BOTTOM:
            return box.bottom
        case Alignment.MIDDLE:
            return box.y + box.height / 2
