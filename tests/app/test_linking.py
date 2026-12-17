"""Tests for linking operations and removing operations and dependencies together."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    LinkRefusal,
    LinkRefusedError,
    SetParent,
    UndoStack,
    groups_to_link_instead,
    link_operations,
    link_refusal,
    remove_elements,
)
from baby_plm.domain import (
    Dependency,
    Operation,
    Position,
    Project,
    UnknownOperationError,
)
from tests.app.snapshot import snapshot

CUT, WELD, PAINT = Operation("Cut"), Operation("Weld"), Operation("Paint")
GROUP, DRILL = Operation("Group"), Operation("Drill")


@pytest.fixture
def stack() -> UndoStack:
    """Cut -> Weld -> Paint, and Group containing Drill, unlinked."""
    stack = UndoStack(Project("Frame"))
    for index, operation in enumerate((CUT, WELD, PAINT, GROUP, DRILL)):
        stack.push(AddOperation(operation, Position(index * 100, 0)))
    stack.push(SetParent(DRILL.id, GROUP.id))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    stack.push(AddDependency(Dependency(WELD.id, PAINT.id)))
    stack.set_clean()
    return stack


# Refusals


def test_new_link_is_allowed(stack: UndoStack) -> None:
    assert link_refusal(stack.project, CUT.id, PAINT.id) is None


def test_link_to_itself_is_refused(stack: UndoStack) -> None:
    assert link_refusal(stack.project, CUT.id, CUT.id) is LinkRefusal.SELF


def test_existing_link_is_refused(stack: UndoStack) -> None:
    assert link_refusal(stack.project, CUT.id, WELD.id) is LinkRefusal.DUPLICATE


def test_link_closing_a_cycle_is_refused(stack: UndoStack) -> None:
    assert link_refusal(stack.project, PAINT.id, CUT.id) is LinkRefusal.CYCLE


def test_link_between_a_group_and_its_content_is_refused(stack: UndoStack) -> None:
    project = stack.project

    assert link_refusal(project, GROUP.id, DRILL.id) is LinkRefusal.NESTED
    assert link_refusal(project, DRILL.id, GROUP.id) is LinkRefusal.NESTED


def test_links_across_levels_are_refused(stack: UndoStack) -> None:
    project = stack.project

    assert link_refusal(project, CUT.id, DRILL.id) is LinkRefusal.NOT_SIBLINGS
    assert link_refusal(project, DRILL.id, CUT.id) is LinkRefusal.NOT_SIBLINGS
    assert link_refusal(project, GROUP.id, PAINT.id) is None


def test_groups_to_link_instead(stack: UndoStack) -> None:
    project = stack.project
    other, bend = Operation("Other"), Operation("Bend")
    stack.push(AddOperation(other))
    stack.push(AddOperation(bend, parent=other.id))

    assert groups_to_link_instead(project, CUT.id, DRILL.id) == (GROUP.id,)
    assert groups_to_link_instead(project, DRILL.id, CUT.id) == (GROUP.id,)
    assert groups_to_link_instead(project, DRILL.id, bend.id) == (
        GROUP.id,
        other.id,
    )
    assert groups_to_link_instead(project, CUT.id, WELD.id) == ()
    assert groups_to_link_instead(project, GROUP.id, DRILL.id) == ()


def test_cycle_through_a_group_is_refused(stack: UndoStack) -> None:
    stack.push(AddDependency(Dependency(PAINT.id, GROUP.id)))

    assert link_refusal(stack.project, GROUP.id, CUT.id) is LinkRefusal.CYCLE


def test_unknown_operation_is_an_error(stack: UndoStack) -> None:
    with pytest.raises(UnknownOperationError):
        link_refusal(stack.project, CUT.id, Operation("Ghost").id)


# Linking


def test_link_operations_is_one_undoable_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    dependency = link_operations(stack, CUT.id, GROUP.id)

    assert dependency == Dependency(CUT.id, GROUP.id)
    assert stack.project.dependencies[-1] == dependency
    assert stack.undo_text == "Relier les opérations"
    stack.undo()
    assert snapshot(stack.project) == before


def test_refused_link_records_nothing(stack: UndoStack) -> None:
    with pytest.raises(LinkRefusedError) as error:
        link_operations(stack, PAINT.id, CUT.id)

    assert error.value.reason is LinkRefusal.CYCLE
    assert stack.is_clean
    assert stack.project.dependencies[-1] == Dependency(WELD.id, PAINT.id)


# Removing operations and dependencies together


def test_remove_one_dependency(stack: UndoStack) -> None:
    remove_elements(stack, [], [Dependency(CUT.id, WELD.id)])

    assert stack.project.dependencies == (Dependency(WELD.id, PAINT.id),)
    assert stack.undo_text == "Délier les opérations"


def test_remove_several_dependencies_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    remove_elements(stack, [], list(stack.project.dependencies))

    assert stack.project.dependencies == ()
    assert stack.undo_text == "Délier les opérations"
    stack.undo()
    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_remove_operations_and_dependencies_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    remove_elements(stack, [GROUP.id], [Dependency(CUT.id, WELD.id)])

    assert list(stack.project.operations) == [CUT.id, WELD.id, PAINT.id]
    assert stack.project.dependencies == (Dependency(WELD.id, PAINT.id),)
    assert stack.undo_text == "Supprimer la sélection"
    stack.undo()
    assert snapshot(stack.project) == before


def test_dependencies_of_removed_operations_are_skipped(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    remove_elements(stack, [WELD.id], [Dependency(CUT.id, WELD.id)])

    assert stack.project.dependencies == ()
    assert stack.undo_text == "Supprimer l'opération"
    stack.undo()
    assert snapshot(stack.project) == before


def test_remove_nothing_records_nothing(stack: UndoStack) -> None:
    remove_elements(stack, [], [Dependency(PAINT.id, CUT.id)])

    assert stack.is_clean
