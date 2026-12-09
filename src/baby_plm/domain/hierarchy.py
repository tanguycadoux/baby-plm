"""Parent-child structure of operations: groups.

A group is an operation that has at least one child. The hierarchy only
stores the parent of each nested operation; the project checks that ids
belong to it and orders children by insertion order.
"""

from baby_plm.domain.operation import OperationId


class Hierarchy:
    """Parent of each operation nested in a group (raw structure, no checks)."""

    def __init__(self) -> None:
        self._parents: dict[OperationId, OperationId] = {}

    def parent_of(self, operation_id: OperationId) -> OperationId | None:
        """Return the parent of the operation, or None at top level."""
        return self._parents.get(operation_id)

    def ancestors_of(self, operation_id: OperationId) -> tuple[OperationId, ...]:
        """Return the ancestors of the operation, nearest first."""
        ancestors: list[OperationId] = []
        parent = self._parents.get(operation_id)
        while parent is not None:
            ancestors.append(parent)
            parent = self._parents.get(parent)
        return tuple(ancestors)

    def is_ancestor(self, ancestor: OperationId, operation_id: OperationId) -> bool:
        """Return whether ``ancestor`` is a (strict) ancestor of the operation."""
        return ancestor in self.ancestors_of(operation_id)

    def are_nested(self, first: OperationId, second: OperationId) -> bool:
        """Return whether one operation is a strict ancestor of the other."""
        return self.is_ancestor(first, second) or self.is_ancestor(second, first)

    def has_children(self, operation_id: OperationId) -> bool:
        """Return whether the operation is the parent of another one."""
        return operation_id in self._parents.values()

    def set_parent(
        self, operation_id: OperationId, parent_id: OperationId | None
    ) -> OperationId | None:
        """Set (or clear, with None) the parent and return the previous one."""
        previous = self._parents.pop(operation_id, None)
        if parent_id is not None:
            self._parents[operation_id] = parent_id
        return previous
