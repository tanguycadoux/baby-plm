"""Tests for the helpers editing operation types and the type of operations."""

import pytest

from baby_plm.app import (
    AddOperation,
    UndoStack,
    add_operation_type,
    normalize_prefix,
    remove_operation_type,
    set_operations_type,
    update_operation_type,
)
from baby_plm.domain import (
    ASSEMBLY,
    FABRICATION,
    BuiltInOperationTypeError,
    DuplicatePrefixError,
    InvalidOperationTypeNameError,
    InvalidPrefixError,
    Operation,
    OperationTypeInUseError,
    Project,
)
from tests.app.snapshot import snapshot

CUT = Operation("Cut")
WELD = Operation("Weld")


@pytest.fixture
def stack() -> UndoStack:
    stack = UndoStack(Project("Frame"))
    stack.push(AddOperation(CUT))
    stack.push(AddOperation(WELD))
    stack.set_clean()
    return stack


def test_normalize_prefix() -> None:
    assert normalize_prefix("  ctl ") == "CTL"


def test_add_operation_type_normalizes_input(stack: UndoStack) -> None:
    added = add_operation_type(stack, "  Contrôle ", "ctl")

    assert added.name == "Contrôle"
    assert added.prefix == "CTL"
    assert stack.project.custom_operation_types == (added,)
    assert stack.undo_text == "Ajouter le type"


@pytest.mark.parametrize(
    ("name", "prefix", "error"),
    [
        ("  ", "CTL", InvalidOperationTypeNameError),
        ("Contrôle", "", InvalidPrefixError),
        ("Contrôle", "C1", InvalidPrefixError),
        ("Contrôle", "CONTROLE", InvalidPrefixError),
        ("Contrôle", "op", DuplicatePrefixError),
    ],
)
def test_invalid_new_type_changes_nothing(
    stack: UndoStack, name: str, prefix: str, error: type[Exception]
) -> None:
    before = snapshot(stack.project)

    with pytest.raises(error):
        add_operation_type(stack, name, prefix)

    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_update_operation_type(stack: UndoStack) -> None:
    added = add_operation_type(stack, "Contrôle", "CTL")

    update_operation_type(stack, added.id, "Inspection", "insp")

    assert stack.project.get_operation_type(added.id).prefix == "INSP"
    assert stack.undo_text == "Modifier le type"
    stack.undo()
    assert stack.project.get_operation_type(added.id) == added


def test_update_without_change_records_nothing(stack: UndoStack) -> None:
    added = add_operation_type(stack, "Contrôle", "CTL")

    update_operation_type(stack, added.id, "Contrôle ", "ctl")

    assert stack.undo_text == "Ajouter le type"
    stack.undo()
    assert stack.is_clean


def test_update_to_used_prefix_is_refused(stack: UndoStack) -> None:
    added = add_operation_type(stack, "Contrôle", "CTL")

    with pytest.raises(DuplicatePrefixError):
        update_operation_type(stack, added.id, "Contrôle", "ASM")


def test_built_in_types_cannot_be_changed(stack: UndoStack) -> None:
    with pytest.raises(BuiltInOperationTypeError):
        update_operation_type(stack, FABRICATION.id, "Usinage", "OP")
    with pytest.raises(BuiltInOperationTypeError):
        remove_operation_type(stack, FABRICATION.id)


def test_remove_operation_type(stack: UndoStack) -> None:
    added = add_operation_type(stack, "Contrôle", "CTL")

    remove_operation_type(stack, added.id)

    assert added.id not in stack.project.operation_types
    stack.undo()
    assert stack.project.custom_operation_types == (added,)


def test_type_in_use_cannot_be_removed(stack: UndoStack) -> None:
    added = add_operation_type(stack, "Contrôle", "CTL")
    set_operations_type(stack, [CUT.id], added.id)

    with pytest.raises(OperationTypeInUseError):
        remove_operation_type(stack, added.id)


def test_set_operations_type_is_one_entry(stack: UndoStack) -> None:
    set_operations_type(stack, [CUT.id, WELD.id], ASSEMBLY.id)

    operations = stack.project.operations
    assert operations[CUT.id].type_id == ASSEMBLY.id
    assert operations[WELD.id].type_id == ASSEMBLY.id
    assert stack.undo_text == "Changer le type"
    stack.undo()
    assert operations[CUT.id].type_id == FABRICATION.id
    assert operations[WELD.id].type_id == FABRICATION.id
    assert stack.is_clean


def test_set_same_type_records_nothing(stack: UndoStack) -> None:
    set_operations_type(stack, [CUT.id], FABRICATION.id)

    assert stack.is_clean
    assert stack.undo_text == "Ajouter l'opération"
