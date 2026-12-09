"""Project: the aggregate holding a routing."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from baby_plm.domain.dependency import Dependency
from baby_plm.domain.errors import (
    DuplicateDependencyError,
    DuplicateOperationError,
    SelfDependencyError,
    UnknownDependencyError,
    UnknownOperationError,
)
from baby_plm.domain.layout import Position
from baby_plm.domain.operation import Operation, OperationId


@dataclass(frozen=True, slots=True)
class RemovedOperation:
    """Everything removed along with an operation, to be able to restore it."""

    operation: Operation
    index: int
    """Position of the operation in the insertion order."""
    dependencies: tuple[Dependency, ...]
    dependency_indices: tuple[int, ...]
    """Position of each removed dependency in the insertion order, ascending."""
    position: Position | None


class Project:
    """A routing: operations, their dependencies and their layout.

    The project guarantees referential integrity: dependencies and
    positions always refer to operations of the project, an operation
    never depends on itself and a dependency exists at most once.
    Graph-level rules (cycles, isolated operations) are checked by the
    validation module.
    """

    def __init__(self, name: str, start_date: date | None = None) -> None:
        self.name = name
        self.start_date = start_date
        self._operations: dict[OperationId, Operation] = {}
        self._dependencies: dict[Dependency, None] = {}  # ordered set
        self._positions: dict[OperationId, Position] = {}

    # Operations

    @property
    def operations(self) -> Mapping[OperationId, Operation]:
        """Read-only view of the operations, in insertion order."""
        return MappingProxyType(self._operations)

    def get_operation(self, operation_id: OperationId) -> Operation:
        """Return the operation, or raise ``UnknownOperationError``."""
        self._require_operation(operation_id)
        return self._operations[operation_id]

    def add_operation(
        self,
        operation: Operation,
        position: Position | None = None,
        index: int | None = None,
    ) -> None:
        """Add a new operation, optionally placed in the node view.

        The operation is appended, or inserted at ``index`` in the
        insertion order (used to undo a removal exactly).
        """
        if operation.id in self._operations:
            raise DuplicateOperationError(operation.id)
        _insert(self._operations, operation.id, operation, index)
        if position is not None:
            self._positions[operation.id] = position

    def update_operation(self, operation: Operation) -> Operation:
        """Replace the operation with the same id and return the previous one."""
        previous = self.get_operation(operation.id)
        self._operations[operation.id] = operation
        return previous

    def remove_operation(self, operation_id: OperationId) -> RemovedOperation:
        """Remove the operation with its dependencies and position."""
        operation = self.get_operation(operation_id)
        index = list(self._operations).index(operation_id)
        indexed = [
            (i, d) for i, d in enumerate(self._dependencies) if d.involves(operation_id)
        ]
        for _, dependency in indexed:
            del self._dependencies[dependency]
        del self._operations[operation_id]
        position = self._positions.pop(operation_id, None)
        return RemovedOperation(
            operation=operation,
            index=index,
            dependencies=tuple(d for _, d in indexed),
            dependency_indices=tuple(i for i, _ in indexed),
            position=position,
        )

    def restore_operation(self, removed: RemovedOperation) -> None:
        """Put back an operation removed by ``remove_operation``, in place."""
        self.add_operation(removed.operation, removed.position, removed.index)
        for index, dependency in zip(
            removed.dependency_indices, removed.dependencies, strict=True
        ):
            self.add_dependency(dependency, index)

    # Dependencies

    @property
    def dependencies(self) -> tuple[Dependency, ...]:
        """All dependencies, in insertion order."""
        return tuple(self._dependencies)

    def add_dependency(self, dependency: Dependency, index: int | None = None) -> None:
        """Add a dependency between two operations of the project.

        The dependency is appended, or inserted at ``index`` in the
        insertion order (used to undo a removal exactly).
        """
        self._require_operation(dependency.upstream)
        self._require_operation(dependency.downstream)
        if dependency.upstream == dependency.downstream:
            raise SelfDependencyError(dependency.upstream)
        if dependency in self._dependencies:
            raise DuplicateDependencyError(dependency.upstream, dependency.downstream)
        _insert(self._dependencies, dependency, None, index)

    def remove_dependency(self, dependency: Dependency) -> int:
        """Remove an existing dependency and return its index in the insertion order."""
        if dependency not in self._dependencies:
            raise UnknownDependencyError(dependency.upstream, dependency.downstream)
        index = list(self._dependencies).index(dependency)
        del self._dependencies[dependency]
        return index

    def dependencies_of(self, operation_id: OperationId) -> Iterator[Dependency]:
        """Dependencies where the operation is upstream or downstream."""
        return (d for d in self._dependencies if d.involves(operation_id))

    def predecessors(self, operation_id: OperationId) -> tuple[OperationId, ...]:
        """Operations that must be finished before this one starts."""
        self._require_operation(operation_id)
        return tuple(
            d.upstream for d in self._dependencies if d.downstream == operation_id
        )

    def successors(self, operation_id: OperationId) -> tuple[OperationId, ...]:
        """Operations that wait for this one."""
        self._require_operation(operation_id)
        return tuple(
            d.downstream for d in self._dependencies if d.upstream == operation_id
        )

    # Layout

    @property
    def positions(self) -> Mapping[OperationId, Position]:
        """Read-only view of the node positions."""
        return MappingProxyType(self._positions)

    def move_operation(
        self, operation_id: OperationId, position: Position
    ) -> Position | None:
        """Set the node position and return the previous one, if any."""
        self._require_operation(operation_id)
        previous = self._positions.get(operation_id)
        self._positions[operation_id] = position
        return previous

    def clear_position(self, operation_id: OperationId) -> Position | None:
        """Remove the node position and return it, if any."""
        self._require_operation(operation_id)
        return self._positions.pop(operation_id, None)

    # Helpers

    def _require_operation(self, operation_id: OperationId) -> None:
        if operation_id not in self._operations:
            raise UnknownOperationError(operation_id)


def _insert[K, V](mapping: dict[K, V], key: K, value: V, index: int | None) -> None:
    """Insert ``key`` at ``index`` in the dict order (append if ``index`` is None)."""
    if index is None:
        mapping[key] = value
        return
    items = list(mapping.items())
    items.insert(index, (key, value))
    mapping.clear()
    mapping.update(items)
