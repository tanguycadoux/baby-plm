"""Graph-level validation of a routing: cycles and isolated operations.

Referential rules (self-dependencies, duplicate dependencies) are enforced
by ``Project`` itself; this module only checks properties of the whole
graph. Every function is pure and its output is deterministic: operations
are considered in project insertion order, successors in dependency
insertion order.
"""

from collections.abc import Collection, Mapping, Sequence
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

    A lone operation is not isolated: the check only applies to projects
    with more than one operation.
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
        if operation_id not in linked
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
    return dependency.upstream in _reachable(
        _successor_graph(project), dependency.downstream
    )


def _successor_graph(project: Project) -> _Graph:
    graph: dict[OperationId, list[OperationId]] = {o: [] for o in project.operations}
    for dependency in project.dependencies:
        graph[dependency.upstream].append(dependency.downstream)
    return graph


def _predecessor_graph(project: Project) -> _Graph:
    graph: dict[OperationId, list[OperationId]] = {o: [] for o in project.operations}
    for dependency in project.dependencies:
        graph[dependency.downstream].append(dependency.upstream)
    return graph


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
