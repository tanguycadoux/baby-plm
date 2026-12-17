"""Project: the aggregate holding a routing."""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType

from baby_plm.domain.dependency import Dependency
from baby_plm.domain.errors import (
    BuiltInOperationTypeError,
    DomainError,
    DuplicateDependencyError,
    DuplicateOperationError,
    DuplicateOperationTypeError,
    DuplicatePrefixError,
    HierarchyCycleError,
    NonSiblingDependencyError,
    OperationTypeInUseError,
    SelfDependencyError,
    UnknownDependencyError,
    UnknownOperationError,
    UnknownOperationTypeError,
)
from baby_plm.domain.hierarchy import Hierarchy
from baby_plm.domain.layout import LayoutMode, Position
from baby_plm.domain.operation import Operation, OperationId
from baby_plm.domain.operation_type import (
    BUILT_IN_OPERATION_TYPES,
    OperationType,
    OperationTypeId,
    RemovedOperationType,
    is_built_in_operation_type,
)


@dataclass(frozen=True, slots=True)
class RemovedNode:
    """One operation removed with a subtree, with its place in the project."""

    operation: Operation
    index: int
    """Position of the operation in the insertion order."""
    position: Position | None
    parent: OperationId | None
    collapsed: bool = False


@dataclass(frozen=True, slots=True)
class RemovedOperation:
    """Everything removed along with an operation, to be able to restore it.

    Removing a group removes its whole subtree: ``descendants`` holds the
    removed descendants and ``dependencies`` every dependency involving
    the subtree.
    """

    operation: Operation
    index: int
    """Position of the operation in the insertion order."""
    dependencies: tuple[Dependency, ...]
    dependency_indices: tuple[int, ...]
    """Position of each removed dependency in the insertion order, ascending."""
    position: Position | None
    parent: OperationId | None
    descendants: tuple[RemovedNode, ...]
    """Removed descendants, in insertion order."""
    collapsed: bool = False
    main_links: tuple[Dependency, ...] = ()
    """Removed dependencies that were main links."""

    @property
    def nodes(self) -> tuple[RemovedNode, ...]:
        """The removed operation and its descendants, in insertion order."""
        root = RemovedNode(
            self.operation, self.index, self.position, self.parent, self.collapsed
        )
        return tuple(sorted((root, *self.descendants), key=lambda n: n.index))


class Project:
    """A routing: operations, their dependencies and their layout.

    The project guarantees referential integrity: dependencies, positions
    and collapsed states always refer to operations of the project, an operation
    never depends on itself and a dependency exists at most once.
    Operations nest into groups: an operation is never its own ancestor
    and a dependency only links sibling operations (same parent group, or
    both at top level): the content of a group is reached through the
    group itself.
    Graph-level rules (cycles, isolated operations) are checked by the
    validation module.
    """

    def __init__(self, name: str, start_date: date | None = None) -> None:
        self.name = name
        self.start_date = start_date
        self._operations: dict[OperationId, Operation] = {}
        self._dependencies: dict[Dependency, None] = {}  # ordered set
        self._positions: dict[OperationId, Position] = {}
        self._collapsed: set[OperationId] = set()
        self._main_links: set[Dependency] = set()
        self.layout_mode = LayoutMode.MANUAL
        self._hierarchy = Hierarchy()
        self._operation_types: dict[OperationTypeId, OperationType] = {
            t.id: t for t in BUILT_IN_OPERATION_TYPES
        }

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
        parent: OperationId | None = None,
    ) -> None:
        """Add a new operation, optionally placed in the node view.

        The operation is appended, or inserted at ``index`` in the
        insertion order (used to undo a removal exactly). It is nested in
        ``parent`` if given, else added at top level.
        """
        if operation.id in self._operations:
            raise DuplicateOperationError(operation.id)
        if parent is not None:
            self._require_operation(parent)
        self._require_operation_type(operation.type_id)
        _insert(self._operations, operation.id, operation, index)
        if position is not None:
            self._positions[operation.id] = position
        self._hierarchy.set_parent(operation.id, parent)

    def update_operation(self, operation: Operation) -> Operation:
        """Replace the operation with the same id and return the previous one."""
        previous = self.get_operation(operation.id)
        self._require_operation_type(operation.type_id)
        self._operations[operation.id] = operation
        return previous

    def reorder_operation(self, operation_id: OperationId, index: int) -> int:
        """Move the operation to ``index`` in the insertion order.

        Return its previous index, so that the move can be undone. Only
        the operation moves: its descendants keep their places.
        """
        self._require_operation(operation_id)
        order = list(self._operations)
        previous = order.index(operation_id)
        operation = self._operations.pop(operation_id)
        _insert(self._operations, operation_id, operation, index)
        return previous

    def remove_operation(self, operation_id: OperationId) -> RemovedOperation:
        """Remove the operation and its descendants.

        Their dependencies, positions and collapsed states are removed too.
        """
        self._require_operation(operation_id)
        subtree = {operation_id, *self.descendants_of(operation_id)}
        indexed = [
            (i, d)
            for i, d in enumerate(self._dependencies)
            if d.upstream in subtree or d.downstream in subtree
        ]
        main_links = tuple(d for _, d in indexed if d in self._main_links)
        for _, dependency in indexed:
            del self._dependencies[dependency]
            self._main_links.discard(dependency)
        nodes = [
            self._detach(o, i)
            for i, o in list(enumerate(self._operations))
            if o in subtree
        ]
        root = next(n for n in nodes if n.operation.id == operation_id)
        return RemovedOperation(
            operation=root.operation,
            index=root.index,
            dependencies=tuple(d for _, d in indexed),
            dependency_indices=tuple(i for i, _ in indexed),
            position=root.position,
            parent=root.parent,
            descendants=tuple(n for n in nodes if n is not root),
            collapsed=root.collapsed,
            main_links=main_links,
        )

    def restore_operation(self, removed: RemovedOperation) -> None:
        """Put back a subtree removed by ``remove_operation``, in place."""
        if removed.parent is not None:
            self._require_operation(removed.parent)
        for node in removed.nodes:
            self.add_operation(node.operation, node.position, node.index)
        for node in removed.nodes:
            self._hierarchy.set_parent(node.operation.id, node.parent)
            if node.collapsed:
                self._collapsed.add(node.operation.id)
        for index, dependency in zip(
            removed.dependency_indices, removed.dependencies, strict=True
        ):
            self.add_dependency(dependency, index)
        self._main_links.update(removed.main_links)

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
        if not self._are_siblings(dependency.upstream, dependency.downstream):
            raise NonSiblingDependencyError(dependency.upstream, dependency.downstream)
        if dependency in self._dependencies:
            raise DuplicateDependencyError(dependency.upstream, dependency.downstream)
        _insert(self._dependencies, dependency, None, index)

    def remove_dependency(self, dependency: Dependency) -> int:
        """Remove an existing dependency and return its index in the insertion order."""
        if dependency not in self._dependencies:
            raise UnknownDependencyError(dependency.upstream, dependency.downstream)
        index = list(self._dependencies).index(dependency)
        del self._dependencies[dependency]
        self._main_links.discard(dependency)
        return index

    @property
    def main_links(self) -> frozenset[Dependency]:
        """Dependencies keeping their two operations on one row.

        Presentation data for the automatic layout: an operation has at
        most one main link coming in and one going out.
        """
        return frozenset(self._main_links)

    def is_main_link(self, dependency: Dependency) -> bool:
        """Return whether the dependency is a main link."""
        self._require_dependency(dependency)
        return dependency in self._main_links

    def set_main_link(
        self, dependency: Dependency, main: bool
    ) -> tuple[Dependency, ...]:
        """Mark the dependency as a main link, or not.

        Marking it unmarks the other main links leaving its upstream or
        entering its downstream operation: they are returned, in insertion
        order.
        """
        self._require_dependency(dependency)
        if not main:
            self._main_links.discard(dependency)
            return ()
        replaced = tuple(
            d
            for d in self._dependencies
            if d in self._main_links
            and d != dependency
            and (
                d.upstream == dependency.upstream
                or d.downstream == dependency.downstream
            )
        )
        self._main_links.difference_update(replaced)
        self._main_links.add(dependency)
        return replaced

    def _require_dependency(self, dependency: Dependency) -> None:
        if dependency not in self._dependencies:
            raise UnknownDependencyError(dependency.upstream, dependency.downstream)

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

    @property
    def collapsed_groups(self) -> frozenset[OperationId]:
        """Operations shown collapsed in the node view.

        Collapsing is presentation data, meaningful for groups only; it is
        kept when a group loses its children, so that it comes back as is.
        """
        return frozenset(self._collapsed)

    def is_collapsed(self, operation_id: OperationId) -> bool:
        """Return whether the operation is shown collapsed."""
        self._require_operation(operation_id)
        return operation_id in self._collapsed

    def set_collapsed(self, operation_id: OperationId, collapsed: bool) -> bool:
        """Collapse or expand the operation and return its previous state."""
        previous = self.is_collapsed(operation_id)
        if collapsed:
            self._collapsed.add(operation_id)
        else:
            self._collapsed.discard(operation_id)
        return previous

    # Hierarchy (groups)

    def parent_of(self, operation_id: OperationId) -> OperationId | None:
        """Return the group containing the operation, or None at top level."""
        self._require_operation(operation_id)
        return self._hierarchy.parent_of(operation_id)

    def children_of(self, parent_id: OperationId | None) -> tuple[OperationId, ...]:
        """Direct children of a group (top-level operations for None).

        Children are listed in insertion order.
        """
        if parent_id is not None:
            self._require_operation(parent_id)
        return tuple(
            o for o in self._operations if self._hierarchy.parent_of(o) == parent_id
        )

    def ancestors_of(self, operation_id: OperationId) -> tuple[OperationId, ...]:
        """Groups containing the operation, nearest first."""
        self._require_operation(operation_id)
        return self._hierarchy.ancestors_of(operation_id)

    def descendants_of(self, operation_id: OperationId) -> tuple[OperationId, ...]:
        """Operations nested at any depth in the operation, in insertion order."""
        self._require_operation(operation_id)
        return tuple(
            o for o in self._operations if self._hierarchy.is_ancestor(operation_id, o)
        )

    def is_group(self, operation_id: OperationId) -> bool:
        """Return whether the operation has at least one child."""
        self._require_operation(operation_id)
        return self._hierarchy.has_children(operation_id)

    def set_parent(
        self, operation_id: OperationId, parent_id: OperationId | None
    ) -> OperationId | None:
        """Nest the operation in ``parent_id`` (None: top level).

        Return the previous parent. Raise ``HierarchyCycleError`` if the
        operation would become its own ancestor, and
        ``NonSiblingDependencyError`` if one of its dependencies would then
        link operations that are not siblings.
        """
        return self.set_parents({operation_id: parent_id})[operation_id]

    def set_parents(
        self, parents: Mapping[OperationId, OperationId | None]
    ) -> dict[OperationId, OperationId | None]:
        """Move several operations to new parents at once.

        The rules are checked on the final state only, so that linked
        siblings can move together. Return the previous parent of each
        moved operation. On error (see ``set_parent``), nothing changes.
        """
        for operation_id, parent_id in parents.items():
            self._require_operation(operation_id)
            if parent_id is not None:
                self._require_operation(parent_id)
        previous = {o: self._hierarchy.parent_of(o) for o in parents}
        for operation_id, parent_id in parents.items():
            self._hierarchy.set_parent(operation_id, parent_id)
        try:
            self._check_hierarchy(parents)
        except DomainError:
            for operation_id, parent_id in previous.items():
                self._hierarchy.set_parent(operation_id, parent_id)
            raise
        return previous

    def _check_hierarchy(self, moved: Mapping[OperationId, OperationId | None]) -> None:
        for operation_id, parent_id in moved.items():
            if parent_id is not None and self._closes_hierarchy_loop(operation_id):
                raise HierarchyCycleError(operation_id, parent_id)
        for dependency in self._dependencies:
            if (dependency.upstream in moved or dependency.downstream in moved) and (
                not self._are_siblings(dependency.upstream, dependency.downstream)
            ):
                raise NonSiblingDependencyError(
                    dependency.upstream, dependency.downstream
                )

    def _closes_hierarchy_loop(self, operation_id: OperationId) -> bool:
        """Whether walking up from the operation comes back to it."""
        seen: set[OperationId] = set()
        parent = self._hierarchy.parent_of(operation_id)
        while parent is not None and parent not in seen:
            if parent == operation_id:
                return True
            seen.add(parent)
            parent = self._hierarchy.parent_of(parent)
        return False

    def _are_siblings(self, first: OperationId, second: OperationId) -> bool:
        return self._hierarchy.parent_of(first) == self._hierarchy.parent_of(second)

    def _detach(self, operation_id: OperationId, index: int) -> RemovedNode:
        """Remove one operation with its position, parent link and collapsed state."""
        collapsed = operation_id in self._collapsed
        self._collapsed.discard(operation_id)
        return RemovedNode(
            operation=self._operations.pop(operation_id),
            index=index,
            position=self._positions.pop(operation_id, None),
            parent=self._hierarchy.set_parent(operation_id, None),
            collapsed=collapsed,
        )

    # Helpers

    def _require_operation(self, operation_id: OperationId) -> None:
        if operation_id not in self._operations:
            raise UnknownOperationError(operation_id)

    # Operation types

    @property
    def operation_types(self) -> Mapping[OperationTypeId, OperationType]:
        """Read-only view of all types: built-in ones first, then custom ones."""
        return MappingProxyType(self._operation_types)

    @property
    def custom_operation_types(self) -> tuple[OperationType, ...]:
        """Types added to the project, in insertion order."""
        return tuple(
            t
            for t in self._operation_types.values()
            if not is_built_in_operation_type(t.id)
        )

    def get_operation_type(self, type_id: OperationTypeId) -> OperationType:
        """Return the operation type, or raise ``UnknownOperationTypeError``."""
        self._require_operation_type(type_id)
        return self._operation_types[type_id]

    def add_operation_type(
        self, operation_type: OperationType, index: int | None = None
    ) -> None:
        """Add a custom operation type with a prefix not used by any other type.

        The type is appended, or inserted at ``index`` among the custom
        types (used to undo a removal exactly).
        """
        if operation_type.id in self._operation_types:
            raise DuplicateOperationTypeError(operation_type.id)
        self._require_free_prefix(operation_type)
        if index is not None:
            index += len(BUILT_IN_OPERATION_TYPES)
        _insert(self._operation_types, operation_type.id, operation_type, index)

    def update_operation_type(self, operation_type: OperationType) -> OperationType:
        """Replace the custom type with the same id and return the previous one."""
        previous = self._get_custom_operation_type(operation_type.id)
        self._require_free_prefix(operation_type)
        self._operation_types[operation_type.id] = operation_type
        return previous

    def remove_operation_type(self, type_id: OperationTypeId) -> RemovedOperationType:
        """Remove a custom type that no operation uses."""
        operation_type = self._get_custom_operation_type(type_id)
        users = tuple(o.id for o in self._operations.values() if o.type_id == type_id)
        if users:
            raise OperationTypeInUseError(type_id, users)
        index = self.custom_operation_types.index(operation_type)
        del self._operation_types[type_id]
        return RemovedOperationType(operation_type, index)

    def restore_operation_type(self, removed: RemovedOperationType) -> None:
        """Put back a type removed by ``remove_operation_type``, in place."""
        self.add_operation_type(removed.operation_type, removed.index)

    def _get_custom_operation_type(self, type_id: OperationTypeId) -> OperationType:
        operation_type = self.get_operation_type(type_id)
        if is_built_in_operation_type(type_id):
            raise BuiltInOperationTypeError(type_id)
        return operation_type

    def _require_operation_type(self, type_id: OperationTypeId) -> None:
        if type_id not in self._operation_types:
            raise UnknownOperationTypeError(type_id)

    def _require_free_prefix(self, operation_type: OperationType) -> None:
        for other in self._operation_types.values():
            if other.id != operation_type.id and other.prefix == operation_type.prefix:
                raise DuplicatePrefixError(operation_type.prefix, other.id)


def _insert[K, V](mapping: dict[K, V], key: K, value: V, index: int | None) -> None:
    """Insert ``key`` at ``index`` in the dict order (append if ``index`` is None)."""
    if index is None:
        mapping[key] = value
        return
    items = list(mapping.items())
    items.insert(index, (key, value))
    mapping.clear()
    mapping.update(items)
