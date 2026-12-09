"""Use cases: commands, undo/redo and state of the open document."""

from baby_plm.app.command import Command, MacroCommand
from baby_plm.app.commands import (
    AddDependency,
    AddOperation,
    MoveOperation,
    RemoveDependency,
    RemoveOperation,
    UpdateOperation,
)
from baby_plm.app.document import Document, with_project_extension
from baby_plm.app.editing import (
    create_operation,
    move_operations,
    remove_operations,
)
from baby_plm.app.undo_stack import Listener, UndoStack, UndoStackError

__all__ = [
    "AddDependency",
    "AddOperation",
    "Command",
    "Document",
    "Listener",
    "MacroCommand",
    "MoveOperation",
    "RemoveDependency",
    "RemoveOperation",
    "UndoStack",
    "UndoStackError",
    "UpdateOperation",
    "create_operation",
    "move_operations",
    "remove_operations",
    "with_project_extension",
]
