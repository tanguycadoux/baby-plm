"""Editing operations that may span several commands."""

from collections.abc import Collection, Mapping

from baby_plm.app.commands import AddOperation, MoveOperation, RemoveOperation
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import Operation, OperationId, Position, Project

REMOVE_SEVERAL_TEXT = "Supprimer les opérations"
MOVE_SEVERAL_TEXT = "Déplacer les opérations"


def create_operation(stack: UndoStack, label: str, position: Position) -> Operation:
    """Add a new operation placed at ``position`` and return it."""
    operation = Operation(label)
    stack.push(AddOperation(operation, position))
    return operation


def remove_operations(stack: UndoStack, operation_ids: Collection[OperationId]) -> None:
    """Remove operations and their dependencies as one history entry.

    Removing a group removes its content: operations nested in another
    removed one are skipped.
    """
    roots = _outermost(stack.project, operation_ids)
    removals = [RemoveOperation(operation_id) for operation_id in roots]
    _push_as_one(stack, removals, REMOVE_SEVERAL_TEXT)


def move_operations(stack: UndoStack, moves: Mapping[OperationId, Position]) -> None:
    """Move nodes as one history entry."""
    commands = [MoveOperation(operation_id, pos) for operation_id, pos in moves.items()]
    _push_as_one(stack, commands, MOVE_SEVERAL_TEXT)


def _outermost(
    project: Project, operation_ids: Collection[OperationId]
) -> list[OperationId]:
    """The operations that have no ancestor among ``operation_ids``."""
    selected = set(operation_ids)
    return [
        operation_id
        for operation_id in operation_ids
        if selected.isdisjoint(project.ancestors_of(operation_id))
    ]


def _push_as_one(
    stack: UndoStack,
    commands: list[RemoveOperation] | list[MoveOperation],
    several_text: str,
) -> None:
    if len(commands) == 1:
        stack.push(commands[0])
        return
    if not commands:
        return
    with stack.macro(several_text):
        for command in commands:
            stack.push(command)
