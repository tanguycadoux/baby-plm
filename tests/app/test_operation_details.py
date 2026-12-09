"""Tests for the details of an operation and the helpers editing its fields."""

from collections.abc import Callable
from datetime import timedelta

import pytest

from baby_plm.app import (
    AddOperation,
    UndoStack,
    operation_details,
    set_operation_description,
    set_operation_duration,
    set_operation_duration_mode,
    set_operation_label,
    set_operation_resource,
)
from baby_plm.domain import (
    ASSEMBLY,
    FABRICATION,
    Dependency,
    DurationMode,
    ImageRef,
    Operation,
    Project,
    UnknownOperationError,
    new_operation_id,
)
from tests.app.snapshot import snapshot

CUT = Operation(
    "Cut",
    description="Saw the tubes",
    estimated_duration=timedelta(hours=1),
    resource="Saw",
    images=(ImageRef("cut.png"),),
)
WELD = Operation("Weld", estimated_duration=timedelta(minutes=30))
FRAME = Operation(
    "Frame",
    estimated_duration=timedelta(hours=5),
    duration_mode=DurationMode.COMPUTED,
    type_id=ASSEMBLY.id,
)


@pytest.fixture
def stack() -> UndoStack:
    stack = UndoStack(Project("Bike"))
    stack.push(AddOperation(FRAME))
    stack.push(AddOperation(CUT, parent=FRAME.id))
    stack.push(AddOperation(WELD, parent=FRAME.id))
    stack.project.add_dependency(Dependency(CUT.id, WELD.id))
    stack.set_clean()
    return stack


# Details


def test_details_of_an_operation(stack: UndoStack) -> None:
    details = operation_details(stack.project, CUT.id)

    assert details.id == CUT.id
    assert details.label == "Cut"
    assert details.description == "Saw the tubes"
    assert details.resource == "Saw"
    assert details.type_id == FABRICATION.id
    assert not details.is_group
    assert details.duration_mode is DurationMode.MANUAL
    assert not details.is_duration_computed
    assert details.duration == timedelta(hours=1)
    assert details.images == (ImageRef("cut.png"),)


def test_computed_group_shows_its_computed_duration(stack: UndoStack) -> None:
    details = operation_details(stack.project, FRAME.id)

    assert details.is_group
    assert details.is_duration_computed
    assert details.duration == timedelta(hours=1, minutes=30)


def test_manual_group_shows_its_entered_duration(stack: UndoStack) -> None:
    set_operation_duration_mode(stack, FRAME.id, DurationMode.MANUAL)

    details = operation_details(stack.project, FRAME.id)

    assert not details.is_duration_computed
    assert details.duration == timedelta(hours=5)


def test_computed_mode_of_a_plain_operation_shows_its_entered_duration() -> None:
    project = Project("Bike")
    drill = Operation(
        "Drill",
        estimated_duration=timedelta(minutes=10),
        duration_mode=DurationMode.COMPUTED,
    )
    project.add_operation(drill)

    details = operation_details(project, drill.id)

    assert not details.is_duration_computed
    assert details.duration == timedelta(minutes=10)


def test_computed_duration_is_none_with_a_cycle(stack: UndoStack) -> None:
    stack.project.add_dependency(Dependency(WELD.id, CUT.id))

    assert operation_details(stack.project, FRAME.id).duration is None


def test_details_of_an_unknown_operation_raise(stack: UndoStack) -> None:
    with pytest.raises(UnknownOperationError):
        operation_details(stack.project, new_operation_id())


# Edits


def test_set_label_strips_blanks_as_one_entry(stack: UndoStack) -> None:
    set_operation_label(stack, CUT.id, "  Saw  ")

    assert stack.project.operations[CUT.id].label == "Saw"
    assert stack.undo_text == "Modifier le libellé"
    stack.undo()
    assert stack.project.operations[CUT.id] == CUT
    assert stack.is_clean


def test_blank_label_is_refused(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    set_operation_label(stack, CUT.id, "   ")

    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_set_description_keeps_the_text_as_typed(stack: UndoStack) -> None:
    set_operation_description(stack, CUT.id, "Line 1\nLine 2 ")

    assert stack.project.operations[CUT.id].description == "Line 1\nLine 2 "
    assert stack.undo_text == "Modifier la description"


def test_set_resource(stack: UndoStack) -> None:
    set_operation_resource(stack, CUT.id, " Lathe ")

    assert stack.project.operations[CUT.id].resource == "Lathe"
    assert stack.undo_text == "Modifier le poste"


def test_set_duration_and_clear_it(stack: UndoStack) -> None:
    set_operation_duration(stack, CUT.id, timedelta(minutes=90))
    assert stack.project.operations[CUT.id].estimated_duration == timedelta(minutes=90)
    assert stack.undo_text == "Modifier la durée"

    set_operation_duration(stack, CUT.id, None)

    assert stack.project.operations[CUT.id].estimated_duration is None
    stack.undo()
    stack.undo()
    assert stack.is_clean


def test_set_duration_mode_keeps_the_entered_duration(stack: UndoStack) -> None:
    set_operation_duration_mode(stack, FRAME.id, DurationMode.MANUAL)

    frame = stack.project.operations[FRAME.id]
    assert frame.duration_mode is DurationMode.MANUAL
    assert frame.estimated_duration == timedelta(hours=5)
    assert stack.undo_text == "Changer le mode de durée"


@pytest.mark.parametrize(
    "edit",
    [
        lambda s: set_operation_label(s, CUT.id, "Cut"),
        lambda s: set_operation_description(s, CUT.id, "Saw the tubes"),
        lambda s: set_operation_resource(s, CUT.id, "Saw "),
        lambda s: set_operation_duration(s, CUT.id, timedelta(hours=1)),
        lambda s: set_operation_duration_mode(s, FRAME.id, DurationMode.COMPUTED),
    ],
)
def test_unchanged_value_records_nothing(
    stack: UndoStack, edit: Callable[[UndoStack], None]
) -> None:
    edit(stack)

    assert stack.is_clean
    assert not stack.can_redo


def test_edits_of_an_unknown_operation_raise(stack: UndoStack) -> None:
    with pytest.raises(UnknownOperationError):
        set_operation_resource(stack, new_operation_id(), "Saw")
