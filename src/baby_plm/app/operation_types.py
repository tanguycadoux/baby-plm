"""Editing the operation types of a project, and the type of operations.

These helpers build the domain values from user input and push the
matching commands. Invalid input raises the domain errors
(``InvalidOperationTypeNameError``, ``InvalidPrefixError``,
``DuplicatePrefixError``, ``BuiltInOperationTypeError``,
``OperationTypeInUseError``...) and leaves the project and its history
unchanged.
"""

from collections.abc import Collection
from dataclasses import replace

from baby_plm.app.commands import (
    AddOperationType,
    RemoveOperationType,
    UpdateOperation,
    UpdateOperationType,
)
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import (
    OperationId,
    OperationType,
    OperationTypeId,
    new_operation_type_id,
)

SET_TYPE_TEXT = "Changer le type"


def normalize_prefix(text: str) -> str:
    """Prefix typed by the user, without surrounding blanks and in uppercase."""
    return text.strip().upper()


def add_operation_type(stack: UndoStack, name: str, prefix: str) -> OperationType:
    """Add a custom operation type and return it. One history entry."""
    operation_type = OperationType(
        new_operation_type_id(), name.strip(), normalize_prefix(prefix)
    )
    stack.push(AddOperationType(operation_type))
    return operation_type


def update_operation_type(
    stack: UndoStack, type_id: OperationTypeId, name: str, prefix: str
) -> None:
    """Rename a custom operation type or change its prefix. One history entry.

    Nothing is recorded if the type is left as it is.
    """
    current = stack.project.get_operation_type(type_id)
    updated = OperationType(type_id, name.strip(), normalize_prefix(prefix))
    if updated == current:
        return
    stack.push(UpdateOperationType(updated))


def remove_operation_type(stack: UndoStack, type_id: OperationTypeId) -> None:
    """Remove a custom operation type that no operation uses. One history entry."""
    stack.push(RemoveOperationType(type_id))


def set_operations_type(
    stack: UndoStack,
    operation_ids: Collection[OperationId],
    type_id: OperationTypeId,
) -> None:
    """Give the type to the operations, as one history entry.

    Operations that already have the type are left as they are; nothing
    is recorded if none changes.
    """
    project = stack.project
    project.get_operation_type(type_id)  # raises if the type is unknown
    with stack.macro(SET_TYPE_TEXT):
        for operation_id in operation_ids:
            operation = project.get_operation(operation_id)
            if operation.type_id != type_id:
                stack.push(UpdateOperation(replace(operation, type_id=type_id)))
