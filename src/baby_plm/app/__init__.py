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
    ReorderOperation,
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
    can_ungroup_operations,
    create_operation,
    group_operations,
    move_operations,
    remove_operations,
    set_group_collapsed,
    ungroup_operation,
    ungroup_operations,
)
from baby_plm.app.operation_tree import (
    OperationTreeNode,
    operation_tree,
    ordered_children,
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
    "OperationTreeNode",
    "RemoveDependency",
    "RemoveOperation",
    "RemoveOperationType",
    "ReorderOperation",
    "SetCollapsed",
    "SetParent",
    "UndoStack",
    "UndoStackError",
    "UpdateOperation",
    "UpdateOperationType",
    "can_group_operations",
    "can_ungroup_operation",
    "can_ungroup_operations",
    "create_operation",
    "group_operations",
    "move_operations",
    "operation_tree",
    "ordered_children",
    "remove_operations",
    "set_group_collapsed",
    "ungroup_operation",
    "ungroup_operations",
    "with_project_extension",
]
