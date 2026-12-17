"""Linking two operations with a dependency, after checking it is allowed."""

from enum import Enum

from baby_plm.app.commands import AddDependency
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import (
    Dependency,
    OperationId,
    Project,
    lift_link,
    would_create_cycle,
)


class LinkRefusal(Enum):
    """Why a dependency between two operations is not allowed."""

    SELF = "self"
    """An operation cannot depend on itself."""
    NESTED = "nested"
    """A group cannot be linked to one of its descendants."""
    NOT_SIBLINGS = "not_siblings"
    """Only siblings can be linked: the group holding an end is linked instead."""
    DUPLICATE = "duplicate"
    """The dependency already exists."""
    CYCLE = "cycle"
    """The dependency would close a cycle."""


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
    if project.parent_of(upstream) != project.parent_of(downstream):
        return LinkRefusal.NOT_SIBLINGS
    dependency = Dependency(upstream, downstream)
    if dependency in project.dependencies:
        return LinkRefusal.DUPLICATE
    if would_create_cycle(project, dependency):
        return LinkRefusal.CYCLE
    return None


def groups_to_link_instead(
    project: Project, upstream: OperationId, downstream: OperationId
) -> tuple[OperationId, ...]:
    """Groups to link instead of ``upstream -> downstream``, if not siblings.

    The dependency is lifted to the level where its ends are siblings:
    the result lists the ends that changed (the group holding the
    upstream end, then the one holding the downstream end). Empty when
    the operations are siblings, or when one is nested in the other.
    """
    lifted = lift_link(upstream, downstream, project.parent_of)
    if lifted is None:
        return ()
    return tuple(
        group
        for group, end in zip(lifted, (upstream, downstream), strict=True)
        if group != end
    )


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
