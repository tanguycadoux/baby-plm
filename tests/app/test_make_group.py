"""Tests for turning an operation into a group."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    GroupingError,
    UndoStack,
    can_make_group,
    group_operations,
    make_group,
)
from baby_plm.domain import Dependency, Operation, Position, Project
from tests.app.snapshot import snapshot

CUT, WELD, PAINT = Operation("Cut"), Operation("Weld"), Operation("Paint")


@pytest.fixture
def stack() -> UndoStack:
    """Cut -> Weld, Paint."""
    stack = UndoStack(Project("Frame"))
    for index, operation in enumerate((CUT, WELD, PAINT)):
        stack.push(AddOperation(operation, Position(index * 100, 0)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    stack.set_clean()
    return stack


def test_make_group(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    child = make_group(stack, WELD.id, "New")

    project = stack.project
    assert project.is_group(WELD.id)
    assert project.children_of(WELD.id) == (child.id,)
    assert project.operations[child.id].label == "New"
    assert list(project.operations) == [CUT.id, WELD.id, child.id, PAINT.id]
    assert project.positions[child.id] == Position(100, 0)
    assert project.dependencies == (Dependency(CUT.id, WELD.id),)
    assert stack.undo_text == "Transformer en groupe"
    stack.undo()
    assert snapshot(project) == before
    assert stack.is_clean


def test_make_group_of_a_nested_operation(stack: UndoStack) -> None:
    group = group_operations(stack, [PAINT.id]).id

    child = make_group(stack, PAINT.id, "New")

    assert stack.project.parent_of(child.id) == PAINT.id
    assert stack.project.parent_of(PAINT.id) == group


def test_refuses_a_group(stack: UndoStack) -> None:
    group = group_operations(stack, [PAINT.id]).id

    assert not can_make_group(stack.project, group)
    with pytest.raises(GroupingError):
        make_group(stack, group, "New")


def test_can_make_group(stack: UndoStack) -> None:
    assert can_make_group(stack.project, CUT.id)
    assert not can_make_group(stack.project, Operation("Other").id)
