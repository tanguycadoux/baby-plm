"""Use cases: commands, undo/redo and state of the open document."""

from baby_plm.app.command import Command, MacroCommand
from baby_plm.app.commands import (
    AddDependency,
    AddOperation,
    AddOperationType,
    MoveOperation,
    RemoveDependency,
    RemoveOperation,
    RemoveOperationType,
    SetCollapsed,
    SetParent,
    UpdateOperation,
    UpdateOperationType,
)
from baby_plm.app.document import Document, with_project_extension
from baby_plm.app.editing import (
    GroupingError,
    can_group_operations,
    can_ungroup_operation,
    create_operation,
    group_operations,
    move_operations,
    remove_operations,
    set_group_collapsed,
    ungroup_operation,
)
from baby_plm.app.undo_stack import Listener, UndoStack, UndoStackError

__all__ = [
    "AddDependency",
    "AddOperation",
    "AddOperationType",
    "Command",
    "Document",
    "GroupingError",
    "Listener",
    "MacroCommand",
    "MoveOperation",
    "RemoveDependency",
    "RemoveOperation",
    "RemoveOperationType",
    "SetCollapsed",
    "SetParent",
    "UndoStack",
    "UndoStackError",
    "UpdateOperation",
    "UpdateOperationType",
    "can_group_operations",
    "can_ungroup_operation",
    "create_operation",
    "group_operations",
    "move_operations",
    "remove_operations",
    "set_group_collapsed",
    "ungroup_operation",
    "with_project_extension",
]
