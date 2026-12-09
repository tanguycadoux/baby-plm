"""Tests for the operation type commands: each redo/undo round trip is exact."""

from dataclasses import replace

import pytest

from baby_plm.app import (
    AddOperationType,
    Command,
    RemoveOperationType,
    UndoStack,
    UpdateOperationType,
)
from baby_plm.domain import (
    ASSEMBLY,
    FABRICATION,
    BuiltInOperationTypeError,
    DomainError,
    DuplicateOperationTypeError,
    DuplicatePrefixError,
    Operation,
    OperationType,
    OperationTypeInUseError,
    Project,
    UnknownOperationTypeError,
    new_operation_type_id,
)
from tests.app.snapshot import snapshot

CONTROL = OperationType(new_operation_type_id(), "Contrôle", "CTL")
PAINT = OperationType(new_operation_type_id(), "Peinture", "PNT")
TEST = OperationType(new_operation_type_id(), "Essai", "TST")
CHECK = Operation("Check", type_id=CONTROL.id)


@pytest.fixture
def project() -> Project:
    """Three custom types, the first one used by an operation."""
    project = Project("Frame")
    for operation_type in (CONTROL, PAINT, TEST):
        project.add_operation_type(operation_type)
    project.add_operation(CHECK)
    return project


def assert_round_trip(project: Project, command: Command) -> None:
    """Redo, undo, redo again: each step reaches the expected state."""
    before = snapshot(project)
    command.redo(project)
    after = snapshot(project)
    assert after != before

    command.undo(project)
    assert snapshot(project) == before

    command.redo(project)
    assert snapshot(project) == after

    command.undo(project)
    assert snapshot(project) == before


def assert_rejected(
    project: Project, command: Command, error: type[DomainError]
) -> None:
    before = snapshot(project)
    with pytest.raises(error):
        command.redo(project)
    assert snapshot(project) == before


# Round trips


def test_add_operation_type(project: Project) -> None:
    welding = OperationType(new_operation_type_id(), "Soudage", "SDG")
    command = AddOperationType(welding)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.custom_operation_types == (CONTROL, PAINT, TEST, welding)


def test_update_operation_type(project: Project) -> None:
    edited = replace(PAINT, name="Peinture poudre", prefix="PPD")
    command = UpdateOperationType(edited)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.custom_operation_types == (CONTROL, edited, TEST)


def test_remove_operation_type_restores_its_place(project: Project) -> None:
    command = RemoveOperationType(PAINT.id)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.custom_operation_types == (CONTROL, TEST)


def test_commands_through_undo_stack(project: Project) -> None:
    stack = UndoStack(project)
    before = snapshot(project)
    stack.push(RemoveOperationType(TEST.id))
    stack.push(UpdateOperationType(replace(PAINT, prefix="TST")))
    after = snapshot(project)

    stack.undo()
    stack.undo()
    assert snapshot(project) == before

    stack.redo()
    stack.redo()
    assert snapshot(project) == after


# Failing commands leave the project unchanged


def test_failing_commands_leave_project_unchanged(project: Project) -> None:
    unknown = OperationType(new_operation_type_id(), "Inconnu", "UNK")

    assert_rejected(project, AddOperationType(CONTROL), DuplicateOperationTypeError)
    assert_rejected(
        project,
        AddOperationType(OperationType(new_operation_type_id(), "Autre", "ASM")),
        DuplicatePrefixError,
    )
    assert_rejected(project, UpdateOperationType(unknown), UnknownOperationTypeError)
    assert_rejected(
        project, UpdateOperationType(replace(PAINT, prefix="CTL")), DuplicatePrefixError
    )
    assert_rejected(
        project,
        UpdateOperationType(replace(FABRICATION, name="Usinage")),
        BuiltInOperationTypeError,
    )
    assert_rejected(project, RemoveOperationType(unknown.id), UnknownOperationTypeError)
    assert_rejected(
        project, RemoveOperationType(ASSEMBLY.id), BuiltInOperationTypeError
    )
    assert_rejected(project, RemoveOperationType(CONTROL.id), OperationTypeInUseError)


# Merging and texts


def test_operation_type_commands_do_not_merge() -> None:
    command = UpdateOperationType(CONTROL)

    assert not command.merge_with(UpdateOperationType(replace(CONTROL, name="X")))


@pytest.mark.parametrize(
    ("command", "text"),
    [
        (AddOperationType(CONTROL), "Ajouter le type"),
        (UpdateOperationType(CONTROL), "Modifier le type"),
        (RemoveOperationType(CONTROL.id), "Supprimer le type"),
    ],
)
def test_texts(command: Command, text: str) -> None:
    assert command.text == text
