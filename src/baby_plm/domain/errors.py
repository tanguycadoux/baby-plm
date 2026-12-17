"""Errors raised when a domain invariant would be broken."""

from uuid import UUID


class DomainError(Exception):
    """Base class for all domain errors."""


class UnknownOperationError(DomainError):
    """The operation does not belong to the project."""

    def __init__(self, operation_id: UUID) -> None:
        super().__init__(f"Unknown operation: {operation_id}")
        self.operation_id = operation_id


class DuplicateOperationError(DomainError):
    """An operation with the same id already belongs to the project."""

    def __init__(self, operation_id: UUID) -> None:
        super().__init__(f"Operation already exists: {operation_id}")
        self.operation_id = operation_id


class SelfDependencyError(DomainError):
    """An operation cannot depend on itself."""

    def __init__(self, operation_id: UUID) -> None:
        super().__init__(f"Operation cannot depend on itself: {operation_id}")
        self.operation_id = operation_id


class DuplicateDependencyError(DomainError):
    """The dependency already exists."""

    def __init__(self, upstream_id: UUID, downstream_id: UUID) -> None:
        super().__init__(f"Dependency already exists: {upstream_id} -> {downstream_id}")
        self.upstream_id = upstream_id
        self.downstream_id = downstream_id


class UnknownDependencyError(DomainError):
    """The dependency does not belong to the project."""

    def __init__(self, upstream_id: UUID, downstream_id: UUID) -> None:
        super().__init__(f"Unknown dependency: {upstream_id} -> {downstream_id}")
        self.upstream_id = upstream_id
        self.downstream_id = downstream_id


# Groups


class HierarchyCycleError(DomainError):
    """An operation cannot be nested in itself or in one of its descendants."""

    def __init__(self, operation_id: UUID, parent_id: UUID) -> None:
        super().__init__(
            f"Operation cannot be nested in itself or a descendant: "
            f"{operation_id} -> {parent_id}"
        )
        self.operation_id = operation_id
        self.parent_id = parent_id


class NonSiblingDependencyError(DomainError):
    """A dependency can only link sibling operations.

    Siblings share the same parent group, or are both at top level. The
    content of a group is reached through the group itself.
    """

    def __init__(self, upstream_id: UUID, downstream_id: UUID) -> None:
        super().__init__(
            f"Dependency between operations of different groups: "
            f"{upstream_id} -> {downstream_id}"
        )
        self.upstream_id = upstream_id
        self.downstream_id = downstream_id


# Operation types


class InvalidOperationTypeNameError(DomainError):
    """The name of an operation type is empty."""

    def __init__(self, name: str) -> None:
        super().__init__(f"Operation type name must not be empty: {name!r}")
        self.name = name


class InvalidPrefixError(DomainError):
    """A code prefix must be 1 to 6 uppercase ASCII letters."""

    def __init__(self, prefix: str) -> None:
        super().__init__(f"Invalid code prefix: {prefix!r}")
        self.prefix = prefix


class UnknownOperationTypeError(DomainError):
    """The operation type does not belong to the project."""

    def __init__(self, type_id: str) -> None:
        super().__init__(f"Unknown operation type: {type_id}")
        self.type_id = type_id


class DuplicateOperationTypeError(DomainError):
    """An operation type with the same id already belongs to the project."""

    def __init__(self, type_id: str) -> None:
        super().__init__(f"Operation type already exists: {type_id}")
        self.type_id = type_id


class DuplicatePrefixError(DomainError):
    """Another operation type of the project already uses the prefix."""

    def __init__(self, prefix: str, type_id: str) -> None:
        super().__init__(f"Prefix {prefix!r} is already used by type {type_id}")
        self.prefix = prefix
        self.type_id = type_id
        """Id of the type already using the prefix."""


class BuiltInOperationTypeError(DomainError):
    """Built-in operation types cannot be modified or removed."""

    def __init__(self, type_id: str) -> None:
        super().__init__(f"Built-in operation type cannot be changed: {type_id}")
        self.type_id = type_id


class OperationTypeInUseError(DomainError):
    """The operation type cannot be removed while operations use it."""

    def __init__(self, type_id: str, operation_ids: tuple[UUID, ...]) -> None:
        super().__init__(
            f"Operation type {type_id} is used by {len(operation_ids)} operation(s)"
        )
        self.type_id = type_id
        self.operation_ids = operation_ids


class PresentationCycleError(DomainError):
    """The operations cannot be ordered: their dependencies form a cycle."""

    def __init__(self, operation_ids: tuple[UUID, ...]) -> None:
        super().__init__(
            f"Dependencies form a cycle between {len(operation_ids)} operation(s)"
        )
        self.operation_ids = operation_ids
        """Sibling operations left unordered: the cycle and what follows it."""
