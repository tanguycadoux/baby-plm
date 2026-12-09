"""Concrete commands editing operations, dependencies and layout."""

from dataclasses import replace

from baby_plm.app.command import Command
from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Position,
    Project,
    RemovedOperation,
)


class AddOperation(Command):
    """Add a new operation, optionally placed in the node view."""

    text = "Ajouter l'opération"

    def __init__(self, operation: Operation, position: Position | None = None) -> None:
        self._operation = operation
        self._position = position

    def redo(self, project: Project) -> None:
        project.add_operation(self._operation, self._position)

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
    """Replace an operation by a new value with the same id."""

    text = "Modifier l'opération"

    def __init__(self, operation: Operation) -> None:
        self._new = operation
        self._old: Operation | None = None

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
            _clear_position(project, self._operation_id)
        else:
            project.move_operation(self._operation_id, self._old)

    def merge_with(self, other: Command) -> bool:
        if not isinstance(other, MoveOperation):
            return False
        if other._operation_id != self._operation_id:
            return False
        self._new = other._new
        return True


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

    def redo(self, project: Project) -> None:
        project.remove_dependency(self._dependency)

    def undo(self, project: Project) -> None:
        project.add_dependency(self._dependency)


def _clear_position(project: Project, operation_id: OperationId) -> None:
    """Remove the node position of an operation.

    The domain has no direct way to do it, so the operation is removed and
    restored without position (it then moves to the end of the insertion
    order, as after undoing a removal).
    """
    removed = project.remove_operation(operation_id)
    project.restore_operation(replace(removed, position=None))
