"""Errors raised when a schedule cannot be computed."""

from uuid import UUID


class SchedulingError(Exception):
    """Base class for all scheduling errors."""


class DependencyCycleError(SchedulingError):
    """Dependencies form a cycle: no schedule exists.

    ``operation_ids`` lists the operations caught in the cycle or waiting
    on it, at the level where it was found, in insertion order.
    """

    def __init__(self, operation_ids: tuple[UUID, ...]) -> None:
        super().__init__(
            "Dependency cycle between: " + ", ".join(str(o) for o in operation_ids)
        )
        self.operation_ids = operation_ids
