"""Tests for the computation of alignments and distributions."""

import pytest

from baby_plm.app import (
    Alignment,
    Box,
    Distribution,
    Document,
    Offset,
    alignment_offsets,
    arrange_operations,
    distribution_offsets,
)
from baby_plm.app.commands import AddOperation
from baby_plm.domain import Operation, Position

A = Box(0, 0, 100, 40)
B = Box(50, 100, 200, 60)
C = Box(400, 30, 100, 40)
BOXES = {"a": A, "b": B, "c": C}


@pytest.mark.parametrize(
    ("alignment", "expected"),
    [
        (Alignment.LEFT, {"b": Offset(-50, 0), "c": Offset(-400, 0)}),
        (Alignment.RIGHT, {"a": Offset(400, 0), "b": Offset(250, 0)}),
        (
            Alignment.CENTER,
            {"a": Offset(200, 0), "b": Offset(100, 0), "c": Offset(-200, 0)},
        ),
        (Alignment.TOP, {"b": Offset(0, -100), "c": Offset(0, -30)}),
        (Alignment.BOTTOM, {"a": Offset(0, 120), "c": Offset(0, 90)}),
        (
            Alignment.MIDDLE,
            {"a": Offset(0, 60), "b": Offset(0, -50), "c": Offset(0, 30)},
        ),
    ],
)
def test_alignment(alignment: Alignment, expected: dict[str, Offset]) -> None:
    assert alignment_offsets(BOXES, alignment) == expected


def test_alignment_needs_two_boxes() -> None:
    assert alignment_offsets({"a": A}, Alignment.LEFT) == {}
    assert alignment_offsets({}, Alignment.LEFT) == {}


def test_aligned_boxes_do_not_move() -> None:
    boxes = {"a": Box(10, 0, 5, 5), "b": Box(10, 50, 8, 5)}
    assert alignment_offsets(boxes, Alignment.LEFT) == {}


def test_distribute_horizontally_equalizes_gaps() -> None:
    boxes = {
        "a": Box(0, 0, 100, 40),
        "b": Box(120, 0, 100, 40),
        "c": Box(500, 0, 100, 40),
    }
    # Span 600, widths 300: two gaps of 150.
    assert distribution_offsets(boxes, Distribution.HORIZONTAL) == {"b": Offset(130, 0)}


def test_distribute_orders_by_position_not_by_mapping() -> None:
    boxes = {
        "last": Box(500, 0, 100, 40),
        "first": Box(0, 0, 100, 40),
        "middle": Box(120, 0, 100, 40),
    }
    assert distribution_offsets(boxes, Distribution.HORIZONTAL) == {
        "middle": Offset(130, 0)
    }


def test_distribute_vertically_with_different_sizes() -> None:
    boxes = {
        "a": Box(0, 0, 10, 10),
        "b": Box(0, 20, 10, 30),
        "c": Box(0, 40, 10, 20),
        "d": Box(0, 100, 10, 10),
    }
    # Span 110, heights 70: three gaps of 40/3.
    offsets = distribution_offsets(boxes, Distribution.VERTICAL)
    assert set(offsets) == {"b", "c"}
    assert offsets["b"].dx == 0
    assert offsets["b"].dy == pytest.approx(10 + 40 / 3 - 20)
    assert offsets["c"].dy == pytest.approx(10 + 40 / 3 + 30 + 40 / 3 - 40)


def test_distribution_needs_three_boxes() -> None:
    assert distribution_offsets({"a": A, "b": B}, Distribution.HORIZONTAL) == {}


def test_arrange_operations_is_one_history_entry() -> None:
    document = Document.new()
    stack = document.undo_stack
    first, second = Operation("A"), Operation("B")
    stack.push(AddOperation(first, Position(0, 0)))
    stack.push(AddOperation(second, Position(10, 10)))
    arrange_operations(
        stack,
        {first.id: Position(5, 5), second.id: Position(5, 10)},
        Alignment.LEFT.text,
    )
    assert document.project.positions[first.id] == Position(5, 5)
    assert stack.undo_text == Alignment.LEFT.text
    stack.undo()
    assert document.project.positions[first.id] == Position(0, 0)
    assert document.project.positions[second.id] == Position(10, 10)
