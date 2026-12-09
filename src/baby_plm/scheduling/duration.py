"""Durations of operations, including the computed duration of groups.

The duration of a group in ``COMPUTED`` mode is the longest path through
its direct children, weighted by their own durations. Dependencies between
children are projected: a dependency between descendants of two different
children counts as a dependency between those children. Dependencies
leaving the group are ignored. Operations without duration count as zero.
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
    return _DurationCalculator(project).effective(operation_id)


def group_duration(project: Project, group_id: OperationId) -> timedelta:
    """Return the duration computed from the children of the group.

    This is the length of the longest path through the direct children,
    whatever the group's own duration mode. Nested groups count with
    their effective duration. An operation without children gives zero.
    Raise ``UnknownOperationError`` if the operation does not belong to
    the project, and ``DependencyCycleError`` if the projected
    dependencies between children (at any depth) form a cycle.
    """
    return _DurationCalculator(project).computed(group_id)


def projected_dependencies(
    project: Project, group_id: OperationId
) -> tuple[tuple[OperationId, OperationId], ...]:
    """Dependencies between the direct children of the group, projected.

    Each project dependency whose two ends lie inside the group, under two
    different children, gives the pair ``(upstream child, downstream
    child)``. Pairs follow dependency insertion order, without duplicates.
    """
    project.get_operation(group_id)
    pairs: dict[tuple[OperationId, OperationId], None] = {}
    for dependency in project.dependencies:
        upstream = _child_containing(project, group_id, dependency.upstream)
        downstream = _child_containing(project, group_id, dependency.downstream)
        if upstream is not None and downstream is not None and upstream != downstream:
            pairs[upstream, downstream] = None
    return tuple(pairs)


class _DurationCalculator:
    """Computes durations with a cache, for one state of the project."""

    def __init__(self, project: Project) -> None:
        self._project = project
        self._computed: dict[OperationId, timedelta] = {}

    def effective(self, operation_id: OperationId) -> timedelta:
        operation = self._project.get_operation(operation_id)
        if operation.duration_mode is DurationMode.COMPUTED and self._project.is_group(
            operation_id
        ):
            return self.computed(operation_id)
        return operation.estimated_duration or ZERO

    def computed(self, group_id: OperationId) -> timedelta:
        if group_id not in self._computed:
            children = self._project.children_of(group_id)
            durations = {child: self.effective(child) for child in children}
            edges = projected_dependencies(self._project, group_id)
            self._computed[group_id] = _longest_path(children, edges, durations)
        return self._computed[group_id]


def _child_containing(
    project: Project, group_id: OperationId, operation_id: OperationId
) -> OperationId | None:
    """The direct child of the group that is or contains the operation."""
    current = operation_id
    for ancestor in project.ancestors_of(operation_id):
        if ancestor == group_id:
            return current
        current = ancestor
    return None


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
