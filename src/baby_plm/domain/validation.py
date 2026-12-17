"""Graph-level validation of a routing: cycles and isolated operations.

Referential rules (self-dependencies, duplicate dependencies) are enforced
by ``Project`` itself; this module only checks properties of the whole
graph. Every function is pure and its output is deterministic: operations
are considered in project insertion order, successors in dependency
insertion order.

Groups: a dependency only links sibling operations, and a dependency
from or to a group applies to its whole content. Each level of the
hierarchy is thus an independent graph, and a cycle of the expanded graph
always shows as a cycle between siblings at some level: cycles are
searched level by level, directly on the dependencies.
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

    A self-dependency counts as a cycle. Raises ``UnknownOperationError``
    if either end does not belong to the project.
    """
    project.get_operation(dependency.upstream)
    project.get_operation(dependency.downstream)
    if dependency.upstream == dependency.downstream:
        return True
    forward = _successor_graph(project)
    return dependency.upstream in _reachable(forward, dependency.downstream)


def _successor_graph(project: Project) -> _Graph:
    return _graph(project, lambda d: (d.upstream, d.downstream))


def _predecessor_graph(project: Project) -> _Graph:
    return _graph(project, lambda d: (d.downstream, d.upstream))


def _graph(
    project: Project,
    orient: Callable[[Dependency], tuple[OperationId, OperationId]],
) -> _Graph:
    """Graph of the dependencies; ``orient`` gives their (source, target).

    Neighbours follow dependency insertion order.
    """
    graph: dict[OperationId, list[OperationId]] = {o: [] for o in project.operations}
    for dependency in project.dependencies:
        source, target = orient(dependency)
        graph[source].append(target)
    return graph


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
