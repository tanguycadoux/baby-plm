"""Graph-level validation of a routing: cycles and isolated operations.

Referential rules (self-dependencies, duplicate dependencies) are enforced
by ``Project`` itself; this module only checks properties of the whole
graph. Every function is pure and its output is deterministic: operations
are considered in project insertion order, successors in dependency
insertion order.

Groups: a dependency from or to a group applies to its whole content.
Cycles are therefore searched in the expanded graph, where a dependency
``u -> v`` links every operation of the subtree of ``u`` (``u`` and its
descendants) to every operation of the subtree of ``v``. Warnings still
name the project's own operations.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from baby_plm.domain.dependency import Dependency
from baby_plm.domain.operation import OperationId
from baby_plm.domain.project import Project

type _Graph = Mapping[OperationId, Sequence[OperationId]]


@dataclass(frozen=True, slots=True)
class CycleWarning:
    """Operations caught in a cycle of dependencies.

    ``operation_ids`` lists every operation of a strongly connected group
    (each one can reach all the others), in walk order starting from the
    earliest added operation: for a simple cycle, this is the cycle order.
    """

    operation_ids: tuple[OperationId, ...]


@dataclass(frozen=True, slots=True)
class IsolatedOperationWarning:
    """Operation linked to no other one, in a project with several operations."""

    operation_id: OperationId

    @property
    def operation_ids(self) -> tuple[OperationId, ...]:
        """The operations to highlight, like ``CycleWarning.operation_ids``."""
        return (self.operation_id,)


type GraphWarning = CycleWarning | IsolatedOperationWarning


def validate(project: Project) -> list[GraphWarning]:
    """Return all graph warnings: cycles first, then isolated operations."""
    cycles: list[GraphWarning] = [CycleWarning(ids) for ids in find_cycles(project)]
    isolated: list[GraphWarning] = [
        IsolatedOperationWarning(operation_id)
        for operation_id in find_isolated_operations(project)
    ]
    return cycles + isolated


def find_cycles(project: Project) -> list[tuple[OperationId, ...]]:
    """Return the groups of operations caught in cycles.

    Each group is a strongly connected component with a cycle, ordered as
    described in ``CycleWarning``. Groups are ordered by their first
    operation.
    """
    forward = _successor_graph(project)
    backward = _predecessor_graph(project)
    cycles: list[tuple[OperationId, ...]] = []
    seen: set[OperationId] = set()
    for operation_id in forward:
        if operation_id in seen:
            continue
        component = _reachable(forward, operation_id) & _reachable(
            backward, operation_id
        )
        if component:
            cycles.append(tuple(_walk(forward, operation_id, component)))
            seen |= component
    return cycles


def find_isolated_operations(project: Project) -> list[OperationId]:
    """Return the operations without any dependency, in insertion order.

    An operation is linked when a dependency involves it, one of its
    ancestors or one of its descendants. A lone operation is not
    isolated: the check only applies to projects with more than one
    operation.
    """
    if len(project.operations) < 2:
        return []
    linked = {
        operation_id
        for dependency in project.dependencies
        for operation_id in (dependency.upstream, dependency.downstream)
    }
    return [
        operation_id
        for operation_id in project.operations
        if not _family(project, operation_id) & linked
    ]


def would_create_cycle(project: Project, dependency: Dependency) -> bool:
    """Return whether adding ``dependency`` would close a cycle through it.

    The check is made on the expanded graph. A self-dependency, or a
    dependency between an operation and one of its ancestors, counts as a
    cycle. Raises ``UnknownOperationError`` if either end does not belong
    to the project.
    """
    upstream_tree = set(_subtree(project, dependency.upstream))
    downstream_tree = _subtree(project, dependency.downstream)
    if upstream_tree.intersection(downstream_tree):
        return True
    forward = _successor_graph(project)
    return any(_reachable(forward, start) & upstream_tree for start in downstream_tree)


def _successor_graph(project: Project) -> _Graph:
    return _expanded_graph(project, lambda d: (d.upstream, d.downstream))


def _predecessor_graph(project: Project) -> _Graph:
    return _expanded_graph(project, lambda d: (d.downstream, d.upstream))


def _expanded_graph(
    project: Project,
    orient: Callable[[Dependency], tuple[OperationId, OperationId]],
) -> _Graph:
    """Graph linking every operation of the source subtree to the target subtree.

    ``orient`` gives the (source, target) of each dependency. Neighbours
    follow dependency insertion order, then subtree order, without
    duplicates.
    """
    subtrees = {o: _subtree(project, o) for o in project.operations}
    graph: dict[OperationId, dict[OperationId, None]] = {
        o: {} for o in project.operations
    }
    for dependency in project.dependencies:
        source, target = orient(dependency)
        for node in subtrees[source]:
            graph[node].update(dict.fromkeys(subtrees[target]))
    return {o: tuple(neighbours) for o, neighbours in graph.items()}


def _subtree(project: Project, operation_id: OperationId) -> tuple[OperationId, ...]:
    """The operation followed by its descendants (in insertion order)."""
    return (operation_id, *project.descendants_of(operation_id))


def _family(project: Project, operation_id: OperationId) -> set[OperationId]:
    """The operation with its ancestors and descendants."""
    return {
        operation_id,
        *project.ancestors_of(operation_id),
        *project.descendants_of(operation_id),
    }


def _reachable(graph: _Graph, start: OperationId) -> set[OperationId]:
    """Operations reachable from ``start`` through at least one edge."""
    reached: set[OperationId] = set()
    pending = list(graph[start])
    while pending:
        current = pending.pop()
        if current not in reached:
            reached.add(current)
            pending.extend(graph[current])
    return reached


def _walk(
    graph: _Graph, start: OperationId, allowed: Collection[OperationId]
) -> list[OperationId]:
    """Depth-first preorder from ``start``, restricted to ``allowed``."""
    order: list[OperationId] = []
    visited: set[OperationId] = set()
    pending = [start]
    while pending:
        current = pending.pop()
        if current in visited:
            continue
        visited.add(current)
        order.append(current)
        nexts = [n for n in graph[current] if n in allowed and n not in visited]
        pending.extend(reversed(nexts))
    return order
