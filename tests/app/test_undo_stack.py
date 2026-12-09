"""Tests for the undo stack."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    MoveOperation,
    RemoveOperation,
    UndoStack,
    UndoStackError,
    UpdateOperation,
)
from baby_plm.domain import (
    Dependency,
    DuplicateOperationError,
    Operation,
    Position,
    Project,
    UnknownOperationError,
)
from tests.app.snapshot import snapshot

CUT = Operation("Cut")
WELD = Operation("Weld")


@pytest.fixture
def stack() -> UndoStack:
    project = Project("Frame")
    project.add_operation(CUT, Position(0, 0))
    project.add_operation(WELD, Position(100, 0))
    return UndoStack(project)


@pytest.fixture
def notifications(stack: UndoStack) -> list[None]:
    received: list[None] = []
    stack.subscribe(lambda: received.append(None))
    return received


def move(x: float) -> MoveOperation:
    return MoveOperation(CUT.id, Position(x, 0))


def rename(label: str) -> UpdateOperation:
    return UpdateOperation(Operation(label, id=CUT.id))


# Push, undo, redo


def test_new_stack_is_empty_and_clean(stack: UndoStack) -> None:
    assert not stack.can_undo
    assert not stack.can_redo
    assert stack.undo_text == ""
    assert stack.redo_text == ""
    assert stack.is_clean


def test_push_applies_command(stack: UndoStack) -> None:
    drill = Operation("Drill")
    stack.push(AddOperation(drill))

    assert drill.id in stack.project.operations
    assert stack.can_undo
    assert stack.undo_text == "Ajouter l'opération"


def test_undo_and_redo_restore_states(stack: UndoStack) -> None:
    states = [snapshot(stack.project)]
    stack.push(RemoveOperation(WELD.id))
    states.append(snapshot(stack.project))
    stack.push(rename("Laser cut"))
    states.append(snapshot(stack.project))

    stack.undo()
    assert snapshot(stack.project) == states[1]
    assert stack.redo_text == "Modifier l'opération"
    stack.undo()
    assert snapshot(stack.project) == states[0]
    assert not stack.can_undo
    stack.redo()
    assert snapshot(stack.project) == states[1]
    stack.redo()
    assert snapshot(stack.project) == states[2]
    assert not stack.can_redo


def test_push_clears_redo_history(stack: UndoStack) -> None:
    stack.push(rename("A"))
    stack.undo()
    assert stack.can_redo

    stack.push(rename("B"))

    assert not stack.can_redo
    assert stack.project.operations[CUT.id].label == "B"


def test_undo_or_redo_with_empty_history_is_refused(stack: UndoStack) -> None:
    with pytest.raises(UndoStackError):
        stack.undo()
    with pytest.raises(UndoStackError):
        stack.redo()


def test_failing_push_leaves_everything_unchanged(
    stack: UndoStack, notifications: list[None]
) -> None:
    stack.push(rename("A"))
    stack.push(rename("B"))
    stack.undo()
    before = snapshot(stack.project)
    notifications.clear()

    with pytest.raises(DuplicateOperationError):
        stack.push(AddOperation(CUT))

    assert snapshot(stack.project) == before
    assert stack.undo_text == "Modifier l'opération"
    assert stack.can_redo
    assert notifications == []


# Macros


def test_macro_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)
    with stack.macro("Supprimer la sélection"):
        stack.push(RemoveOperation(CUT.id))
        stack.push(RemoveOperation(WELD.id))
    after = snapshot(stack.project)

    assert stack.project.operations == {}
    assert stack.undo_text == "Supprimer la sélection"
    stack.undo()
    assert snapshot(stack.project) == before
    assert not stack.can_undo
    stack.redo()
    assert snapshot(stack.project) == after


def test_empty_macro_records_nothing(
    stack: UndoStack, notifications: list[None]
) -> None:
    with stack.macro("Rien"):
        pass

    assert not stack.can_undo
    assert notifications == []


def test_nested_macro_becomes_one_command_of_outer(stack: UndoStack) -> None:
    before = snapshot(stack.project)
    with stack.macro("Outer"):
        stack.push(rename("A"))
        with stack.macro("Inner"):
            stack.push(move(10))
            stack.push(RemoveOperation(WELD.id))

    assert stack.undo_text == "Outer"
    stack.undo()
    assert snapshot(stack.project) == before
    assert not stack.can_undo


def test_macro_rolls_back_when_block_raises(
    stack: UndoStack, notifications: list[None]
) -> None:
    before = snapshot(stack.project)

    with pytest.raises(UnknownOperationError), stack.macro("Échec"):
        stack.push(RemoveOperation(WELD.id))
        stack.push(AddDependency(Dependency(CUT.id, WELD.id)))

    assert snapshot(stack.project) == before
    assert not stack.can_undo
    assert notifications == []


def test_macro_notifies_once_when_closed(
    stack: UndoStack, notifications: list[None]
) -> None:
    with stack.macro("Macro"):
        stack.push(rename("A"))
        stack.push(move(10))
        assert notifications == []

    assert len(notifications) == 1


def test_undo_redo_and_set_clean_refused_in_open_macro(stack: UndoStack) -> None:
    stack.push(rename("A"))
    with stack.macro("Macro"):
        for action in (stack.undo, stack.redo, stack.set_clean):
            with pytest.raises(UndoStackError):
                action()


def test_moves_inside_macro_undo_together(stack: UndoStack) -> None:
    before = snapshot(stack.project)
    with stack.macro("Macro"):
        stack.push(move(10))
        stack.push(move(20))

    stack.undo()
    assert snapshot(stack.project) == before
    stack.redo()
    assert stack.project.positions[CUT.id] == Position(20, 0)


# Merging


def test_consecutive_moves_merge_into_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)
    stack.push(move(10))
    stack.push(move(20))
    stack.push(move(30))

    assert stack.project.positions[CUT.id] == Position(30, 0)
    stack.undo()
    assert snapshot(stack.project) == before
    assert not stack.can_undo
    stack.redo()
    assert stack.project.positions[CUT.id] == Position(30, 0)


def test_moves_of_different_operations_are_separate_entries(
    stack: UndoStack,
) -> None:
    stack.push(move(10))
    stack.push(MoveOperation(WELD.id, Position(0, 50)))

    stack.undo()
    assert stack.can_undo


def test_move_after_undo_merges_with_new_top(stack: UndoStack) -> None:
    stack.push(move(10))
    stack.push(rename("A"))
    stack.undo()

    stack.push(move(20))

    stack.undo()
    assert stack.project.positions[CUT.id] == Position(0, 0)
    assert not stack.can_undo


def test_no_merge_into_command_at_clean_point(stack: UndoStack) -> None:
    stack.push(move(10))
    stack.set_clean()
    stack.push(move(20))

    assert not stack.is_clean
    stack.undo()
    assert stack.is_clean
    assert stack.project.positions[CUT.id] == Position(10, 0)


def test_merge_allowed_after_command_following_clean_point(
    stack: UndoStack,
) -> None:
    stack.set_clean()
    stack.push(move(10))
    stack.push(move(20))

    stack.undo()
    assert stack.is_clean


# Clean state


def test_push_makes_stack_dirty_and_undo_makes_it_clean(stack: UndoStack) -> None:
    stack.push(rename("A"))
    assert not stack.is_clean

    stack.undo()
    assert stack.is_clean

    stack.redo()
    assert not stack.is_clean


def test_clean_point_in_the_middle_of_history(stack: UndoStack) -> None:
    stack.push(rename("A"))
    stack.set_clean()
    stack.push(rename("B"))

    stack.undo()
    assert stack.is_clean
    stack.undo()
    assert not stack.is_clean
    stack.redo()
    assert stack.is_clean


def test_clean_point_unreachable_after_push_on_undone_history(
    stack: UndoStack,
) -> None:
    stack.push(rename("A"))
    stack.set_clean()
    stack.undo()

    stack.push(rename("B"))

    assert not stack.is_clean
    stack.undo()
    assert not stack.is_clean


def test_clean_point_kept_when_push_does_not_drop_it(stack: UndoStack) -> None:
    stack.push(rename("A"))
    stack.set_clean()
    stack.push(rename("B"))
    stack.undo()

    stack.push(rename("C"))

    stack.undo()
    assert stack.is_clean


def test_set_clean_after_unreachable_clean_point(stack: UndoStack) -> None:
    stack.push(rename("A"))
    stack.set_clean()
    stack.undo()
    stack.push(rename("B"))

    stack.set_clean()

    assert stack.is_clean


# Notifications


def test_listeners_notified_after_each_change(
    stack: UndoStack, notifications: list[None]
) -> None:
    stack.push(rename("A"))
    stack.undo()
    stack.redo()
    stack.set_clean()

    assert len(notifications) == 4


def test_merged_push_notifies(stack: UndoStack, notifications: list[None]) -> None:
    stack.push(move(10))
    stack.push(move(20))

    assert len(notifications) == 2


def test_listener_sees_updated_state(stack: UndoStack) -> None:
    seen: list[tuple[bool, str]] = []
    stack.subscribe(lambda: seen.append((stack.is_clean, stack.undo_text)))

    stack.push(rename("A"))
    stack.set_clean()

    assert seen == [(False, "Modifier l'opération"), (True, "Modifier l'opération")]


def test_unsubscribe_stops_notifications(stack: UndoStack) -> None:
    received: list[None] = []
    unsubscribe = stack.subscribe(lambda: received.append(None))

    unsubscribe()
    unsubscribe()  # harmless twice
    stack.push(rename("A"))

    assert received == []


def test_listener_may_unsubscribe_while_notified(stack: UndoStack) -> None:
    received: list[str] = []

    def once() -> None:
        received.append("once")
        unsubscribe_once()

    unsubscribe_once = stack.subscribe(once)
    stack.subscribe(lambda: received.append("always"))

    stack.push(rename("A"))
    stack.push(rename("B"))

    assert received == ["once", "always", "always"]
