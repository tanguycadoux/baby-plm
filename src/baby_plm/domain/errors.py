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
