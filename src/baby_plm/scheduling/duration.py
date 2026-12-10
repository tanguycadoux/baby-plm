"""Durations of operations, including the computed duration of groups.

A group is an independent sub-routing: its children are only linked to
each other, and they all start when the group starts. The computed
duration of a group is the longest path through its children, each one
weighing its effective duration (computed in turn for a nested group in
``COMPUTED`` mode, entered otherwise, zero when it has none).
"""

from collections.abc import Mapping, Sequence
from datetime import timedelta

from baby_plm.domain import DurationMode, OperationId, Project
from baby_plm.scheduling.errors import DependencyCycleError

ZERO = timedelta(0)


def effective_duration(project: Project, operation_id: OperationId) -> timedelta:
    """Return the duration used for scheduling the operation.

    A group in ``COMPUTED`` mode gets its computed duration (see
    ``group_duration``); any other operation gets its estimated duration,
    or zero when it has none. Raise ``UnknownOperationError`` if the
    operation does not belong to the project, and ``DependencyCycleError``
    if a computed duration cannot be obtained because of a cycle.
    """
    if _is_expanded(project, operation_id):
        return group_duration(project, operation_id)
    return _entered_duration(project, operation_id)


def group_duration(project: Project, group_id: OperationId) -> timedelta:
    """Return the duration computed from the contents of the group.

    This is the length of the longest path through the group's children
    (see the module documentation), whatever the group's own duration
    mode. An operation without children gives zero. Raise
    ``UnknownOperationError`` if the operation does not belong to the
    project, and ``DependencyCycleError`` if the dependencies between
    children (at any depth of a computed duration) form a cycle.
    """
    children = project.children_of(group_id)
    members = set(children)
    edges = tuple(
        (d.upstream, d.downstream)
        for d in project.dependencies
        if d.upstream in members and d.downstream in members
    )
    durations = {child: effective_duration(project, child) for child in children}
    return _longest_path(children, edges, durations)


def _is_expanded(project: Project, operation_id: OperationId) -> bool:
    """Whether the operation is a group whose duration comes from its contents."""
    operation = project.get_operation(operation_id)
    return operation.duration_mode is DurationMode.COMPUTED and project.is_group(
        operation_id
    )


def _entered_duration(project: Project, operation_id: OperationId) -> timedelta:
    return project.get_operation(operation_id).estimated_duration or ZERO


def _longest_path(
    nodes: Sequence[OperationId],
    edges: Sequence[tuple[OperationId, OperationId]],
    durations: Mapping[OperationId, timedelta],
) -> timedelta:
    """Length of the longest path in the weighted DAG (Kahn's algorithm)."""
    successors: dict[OperationId, list[OperationId]] = {n: [] for n in nodes}
    remaining = dict.fromkeys(nodes, 0)
    for upstream, downstream in edges:
        successors[upstream].append(downstream)
        remaining[downstream] += 1
    start = dict.fromkeys(nodes, ZERO)
    ready = [n for n in nodes if remaining[n] == 0]
    longest = ZERO
    visited = 0
    while ready:
        node = ready.pop()
        visited += 1
        finish = start[node] + durations[node]
        longest = max(longest, finish)
        for successor in successors[node]:
            start[successor] = max(start[successor], finish)
            remaining[successor] -= 1
            if remaining[successor] == 0:
                ready.append(successor)
    if visited < len(nodes):
        raise DependencyCycleError(tuple(n for n in nodes if remaining[n] > 0))
    return longest
