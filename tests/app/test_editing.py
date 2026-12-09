"""Tests for multi-command editing operations."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    UndoStack,
    create_operation,
    move_operations,
    remove_operations,
)
from baby_plm.domain import Dependency, Operation, Position, Project
from tests.app.snapshot import snapshot

CUT, WELD, PAINT = Operation("Cut"), Operation("Weld"), Operation("Paint")


@pytest.fixture
def stack() -> UndoStack:
    stack = UndoStack(Project("Frame"))
    for index, operation in enumerate((CUT, WELD, PAINT)):
        stack.push(AddOperation(operation, Position(index * 100, 0)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    stack.push(AddDependency(Dependency(WELD.id, PAINT.id)))
    stack.set_clean()
    return stack


def test_create_operation(stack: UndoStack) -> None:
    operation = create_operation(stack, "Drill", Position(5, 6))

    assert stack.project.get_operation(operation.id).label == "Drill"
    assert stack.project.positions[operation.id] == Position(5, 6)
    assert stack.undo_text == "Ajouter l'opération"


def test_remove_one_operation(stack: UndoStack) -> None:
    remove_operations(stack, [WELD.id])

    assert WELD.id not in stack.project.operations
    assert stack.project.dependencies == ()
    assert stack.undo_text == "Supprimer l'opération"


def test_remove_several_operations_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    remove_operations(stack, [CUT.id, WELD.id])

    assert list(stack.project.operations) == [PAINT.id]
    assert stack.undo_text == "Supprimer les opérations"
    stack.undo()
    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_remove_nothing_pushes_nothing(stack: UndoStack) -> None:
    remove_operations(stack, [])

    assert stack.is_clean


def test_move_several_operations_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    move_operations(stack, {CUT.id: Position(1, 1), PAINT.id: Position(2, 2)})

    assert stack.project.positions[PAINT.id] == Position(2, 2)
    assert stack.undo_text == "Déplacer les opérations"
    stack.undo()
    assert snapshot(stack.project) == before


def test_move_one_operation(stack: UndoStack) -> None:
    move_operations(stack, {CUT.id: Position(1, 1)})

    assert stack.undo_text == "Déplacer l'opération"


def test_remove_group_with_its_selected_content(stack: UndoStack) -> None:
    frame = Operation("Frame")
    stack.project.add_operation(frame)
    stack.project.set_parent(WELD.id, frame.id)
    before = snapshot(stack.project)

    remove_operations(stack, [WELD.id, frame.id])

    assert list(stack.project.operations) == [CUT.id, PAINT.id]
    assert stack.undo_text == "Supprimer l'opération"
    stack.undo()
    assert snapshot(stack.project) == before
