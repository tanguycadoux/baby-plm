"""Durations of operations, including the computed duration of groups.

The duration of a group is computed on its *blocks*: its descendants,
where every nested group in ``COMPUTED`` mode is expanded into its own
contents, recursively, while a ``MANUAL`` group or a leaf operation stays
one atomic block with its entered duration (zero when it has none).

Dependencies between descendants of the group are projected onto these
blocks: an end inside an atomic group maps to that group, and a
dependency from or to an expanded group applies to all its blocks.
Dependencies leaving the group are ignored, and so are projections
whose two ends fall in the same block. The duration is the longest path
through the resulting graph.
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

    This is the length of the longest path through the group's blocks
    (see the module documentation), whatever the group's own duration
    mode. An operation without children gives zero. Raise
    ``UnknownOperationError`` if the operation does not belong to the
    project, and ``DependencyCycleError`` if the dependencies between
    blocks form a cycle.
    """
    project.get_operation(group_id)
    blocks = _blocks_of(project, group_id)
    edges: dict[tuple[OperationId, OperationId], None] = {}
    for dependency in project.dependencies:
        upstreams = _blocks_containing(project, group_id, dependency.upstream)
        downstreams = _blocks_containing(project, group_id, dependency.downstream)
        for upstream in upstreams:
            for downstream in downstreams:
                if upstream != downstream:
                    edges[upstream, downstream] = None
    durations = {block: _entered_duration(project, block) for block in blocks}
    return _longest_path(blocks, tuple(edges), durations)


def _is_expanded(project: Project, operation_id: OperationId) -> bool:
    """Whether the operation is a group whose duration comes from its contents."""
    operation = project.get_operation(operation_id)
    return operation.duration_mode is DurationMode.COMPUTED and project.is_group(
        operation_id
    )


def _entered_duration(project: Project, operation_id: OperationId) -> timedelta:
    return project.get_operation(operation_id).estimated_duration or ZERO


def _blocks_of(project: Project, group_id: OperationId) -> tuple[OperationId, ...]:
    """Atomic blocks inside the group, in depth-first insertion order."""
    blocks: list[OperationId] = []
    for child in project.children_of(group_id):
        if _is_expanded(project, child):
            blocks.extend(_blocks_of(project, child))
        else:
            blocks.append(child)
    return tuple(blocks)


def _blocks_containing(
    project: Project, group_id: OperationId, operation_id: OperationId
) -> tuple[OperationId, ...]:
    """Blocks of the group that an end of a dependency stands for.

    Empty when the operation lies outside the group.
    """
    ancestors = project.ancestors_of(operation_id)
    if group_id not in ancestors:
        return ()
    path = (*reversed(ancestors[: ancestors.index(group_id)]), operation_id)
    for node in path:
        if not _is_expanded(project, node):
            return (node,)
    return _blocks_of(project, operation_id)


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
