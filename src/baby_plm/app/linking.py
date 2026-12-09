"""Linking two operations with a dependency, after checking it is allowed."""

from enum import Enum

from baby_plm.app.commands import AddDependency
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import Dependency, OperationId, Project, would_create_cycle


class LinkRefusal(Enum):
    """Why a dependency between two operations is not allowed."""

    SELF = "self"
    """An operation cannot depend on itself."""
    NESTED = "nested"
    """A group cannot be linked to one of its descendants."""
    DUPLICATE = "duplicate"
    """The dependency already exists."""
    CYCLE = "cycle"
    """The dependency would close a cycle (checked on the expanded graph)."""


class LinkRefusedError(Exception):
    """The dependency is not allowed; ``reason`` says why."""

    def __init__(self, reason: LinkRefusal) -> None:
        super().__init__(f"Dependency refused: {reason.value}")
        self.reason = reason


def link_refusal(
    project: Project, upstream: OperationId, downstream: OperationId
) -> LinkRefusal | None:
    """Return why ``upstream -> downstream`` cannot be added, None if it can.

    Raises ``UnknownOperationError`` if either operation does not belong
    to the project.
    """
    project.get_operation(upstream)
    project.get_operation(downstream)
    if upstream == downstream:
        return LinkRefusal.SELF
    if upstream in project.ancestors_of(downstream) or downstream in (
        project.ancestors_of(upstream)
    ):
        return LinkRefusal.NESTED
    dependency = Dependency(upstream, downstream)
    if dependency in project.dependencies:
        return LinkRefusal.DUPLICATE
    if would_create_cycle(project, dependency):
        return LinkRefusal.CYCLE
    return None


def link_operations(
    stack: UndoStack, upstream: OperationId, downstream: OperationId
) -> Dependency:
    """Add the dependency ``upstream -> downstream`` as one history entry.

    Raises ``LinkRefusedError`` if ``link_refusal`` refuses it: nothing is
    recorded then.
    """
    reason = link_refusal(stack.project, upstream, downstream)
    if reason is not None:
        raise LinkRefusedError(reason)
    dependency = Dependency(upstream, downstream)
    stack.push(AddDependency(dependency))
    return dependency
