"""Concrete commands editing operations, dependencies, layout and operation types."""

from collections.abc import Mapping

from baby_plm.app.command import Command
from baby_plm.domain import (
    Dependency,
    LayoutMode,
    Operation,
    OperationId,
    OperationType,
    OperationTypeId,
    Position,
    Project,
    RemovedOperation,
    RemovedOperationType,
)

UPDATE_TEXT = "Modifier l'opération"


class AddOperation(Command):
    """Add a new operation, optionally placed in the node view.

    The operation is appended at top level unless ``index`` (place in the
    insertion order) or ``parent`` (enclosing group) is given.
    """

    text = "Ajouter l'opération"

    def __init__(
        self,
        operation: Operation,
        position: Position | None = None,
        *,
        index: int | None = None,
        parent: OperationId | None = None,
    ) -> None:
        self._operation = operation
        self._position = position
        self._index = index
        self._parent = parent

    def redo(self, project: Project) -> None:
        project.add_operation(
            self._operation, self._position, self._index, self._parent
        )

    def undo(self, project: Project) -> None:
        project.remove_operation(self._operation.id)


class RemoveOperation(Command):
    """Remove an operation with its dependencies and position."""

    text = "Supprimer l'opération"

    def __init__(self, operation_id: OperationId) -> None:
        self._operation_id = operation_id
        self._removed: RemovedOperation | None = None

    def redo(self, project: Project) -> None:
        self._removed = project.remove_operation(self._operation_id)

    def undo(self, project: Project) -> None:
        assert self._removed is not None, "undo called before redo"
        project.restore_operation(self._removed)


class UpdateOperation(Command):
    """Replace an operation by a new value with the same id.

    ``text`` names the change in the history, « Modifier l'opération » by
    default.
    """

    def __init__(self, operation: Operation, text: str = UPDATE_TEXT) -> None:
        self._new = operation
        self._old: Operation | None = None
        self._text = text

    @property
    def text(self) -> str:
        return self._text

    def redo(self, project: Project) -> None:
        self._old = project.update_operation(self._new)

    def undo(self, project: Project) -> None:
        assert self._old is not None, "undo called before redo"
        project.update_operation(self._old)


class MoveOperation(Command):
    """Move a node; consecutive moves of the same node merge into one."""

    text = "Déplacer l'opération"

    def __init__(self, operation_id: OperationId, position: Position) -> None:
        self._operation_id = operation_id
        self._new = position
        self._old: Position | None = None

    def redo(self, project: Project) -> None:
        self._old = project.move_operation(self._operation_id, self._new)

    def undo(self, project: Project) -> None:
        if self._old is None:
            project.clear_position(self._operation_id)
        else:
            project.move_operation(self._operation_id, self._old)

    def merge_with(self, other: Command) -> bool:
        if not isinstance(other, MoveOperation):
            return False
        if other._operation_id != self._operation_id:
            return False
        self._new = other._new
        return True


class SetParent(Command):
    """Nest an operation in a group, or move it to top level (None)."""

    text = "Changer le groupe de l'opération"

    def __init__(
        self, operation_id: OperationId, parent_id: OperationId | None
    ) -> None:
        self._operation_id = operation_id
        self._new = parent_id
        self._old: OperationId | None = None

    def redo(self, project: Project) -> None:
        self._old = project.set_parent(self._operation_id, self._new)

    def undo(self, project: Project) -> None:
        project.set_parent(self._operation_id, self._old)


class SetParents(Command):
    """Move several operations to new parents at once.

    Linked siblings moving together stay linked: the domain only checks
    the final state.
    """

    text = "Changer le groupe des opérations"

    def __init__(self, parents: Mapping[OperationId, OperationId | None]) -> None:
        self._new = dict(parents)
        self._old: dict[OperationId, OperationId | None] | None = None

    def redo(self, project: Project) -> None:
        self._old = project.set_parents(self._new)

    def undo(self, project: Project) -> None:
        assert self._old is not None, "undo called before redo"
        project.set_parents(self._old)


class ReorderOperation(Command):
    """Move an operation to another place in the insertion order."""

    text = "Réordonner l'opération"

    def __init__(self, operation_id: OperationId, index: int) -> None:
        self._operation_id = operation_id
        self._new = index
        self._old: int | None = None

    def redo(self, project: Project) -> None:
        self._old = project.reorder_operation(self._operation_id, self._new)

    def undo(self, project: Project) -> None:
        assert self._old is not None, "undo called before redo"
        project.reorder_operation(self._operation_id, self._old)


class SetCollapsed(Command):
    """Collapse a group into a single node, or expand it (presentation state)."""

    def __init__(self, operation_id: OperationId, collapsed: bool) -> None:
        self._operation_id = operation_id
        self._new = collapsed
        self._old = False

    @property
    def text(self) -> str:
        return "Replier le groupe" if self._new else "Déplier le groupe"

    def redo(self, project: Project) -> None:
        self._old = project.set_collapsed(self._operation_id, self._new)

    def undo(self, project: Project) -> None:
        project.set_collapsed(self._operation_id, self._old)


class SetLayoutMode(Command):
    """Choose between manual and automatic layout (presentation state)."""

    def __init__(self, mode: LayoutMode) -> None:
        self._new = mode
        self._old = LayoutMode.MANUAL

    @property
    def text(self) -> str:
        if self._new is LayoutMode.AUTOMATIC:
            return "Disposition automatique"
        return "Disposition manuelle"

    def redo(self, project: Project) -> None:
        self._old = project.layout_mode
        project.layout_mode = self._new

    def undo(self, project: Project) -> None:
        project.layout_mode = self._old


class AddDependency(Command):
    """Link two operations."""

    text = "Relier les opérations"

    def __init__(self, dependency: Dependency) -> None:
        self._dependency = dependency

    def redo(self, project: Project) -> None:
        project.add_dependency(self._dependency)

    def undo(self, project: Project) -> None:
        project.remove_dependency(self._dependency)


class RemoveDependency(Command):
    """Unlink two operations."""

    text = "Délier les opérations"

    def __init__(self, dependency: Dependency) -> None:
        self._dependency = dependency
        self._index: int | None = None
        self._main = False

    def redo(self, project: Project) -> None:
        self._main = project.is_main_link(self._dependency)
        self._index = project.remove_dependency(self._dependency)

    def undo(self, project: Project) -> None:
        assert self._index is not None, "undo called before redo"
        project.add_dependency(self._dependency, self._index)
        if self._main:
            project.set_main_link(self._dependency, True)


class SetMainLink(Command):
    """Mark a dependency as a main link of the layout, or not."""

    def __init__(self, dependency: Dependency, main: bool) -> None:
        self._dependency = dependency
        self._new = main
        self._old = False
        self._replaced: tuple[Dependency, ...] = ()

    @property
    def text(self) -> str:
        return "Définir le lien principal" if self._new else "Retirer le lien principal"

    def redo(self, project: Project) -> None:
        self._old = project.is_main_link(self._dependency)
        self._replaced = project.set_main_link(self._dependency, self._new)

    def undo(self, project: Project) -> None:
        project.set_main_link(self._dependency, self._old)
        for dependency in self._replaced:
            project.set_main_link(dependency, True)


# Operation types


class AddOperationType(Command):
    """Add a custom operation type."""

    text = "Ajouter le type"

    def __init__(self, operation_type: OperationType) -> None:
        self._operation_type = operation_type

    def redo(self, project: Project) -> None:
        project.add_operation_type(self._operation_type)

    def undo(self, project: Project) -> None:
        project.remove_operation_type(self._operation_type.id)


class UpdateOperationType(Command):
    """Replace a custom operation type by a new value with the same id."""

    text = "Modifier le type"

    def __init__(self, operation_type: OperationType) -> None:
        self._new = operation_type
        self._old: OperationType | None = None

    def redo(self, project: Project) -> None:
        self._old = project.update_operation_type(self._new)

    def undo(self, project: Project) -> None:
        assert self._old is not None, "undo called before redo"
        project.update_operation_type(self._old)


class RemoveOperationType(Command):
    """Remove a custom operation type that no operation uses."""

    text = "Supprimer le type"

    def __init__(self, type_id: OperationTypeId) -> None:
        self._type_id = type_id
        self._removed: RemovedOperationType | None = None

    def redo(self, project: Project) -> None:
        self._removed = project.remove_operation_type(self._type_id)

    def undo(self, project: Project) -> None:
        assert self._removed is not None, "undo called before redo"
        project.restore_operation_type(self._removed)
