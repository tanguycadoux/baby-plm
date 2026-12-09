"""Automatic operation codes, always computed from the routing.

A code is the prefix of the operation type, a number and, possibly,
branch letters (rule "S1"), for example ``OP3BA``. Codes are computed
level by level, among the children of the same parent:

1. Projection: a dependency between operations of different levels
   counts, at each level, as a dependency between their respective
   ancestors (or themselves) on that level, when they differ.
2. Number: rank in the level graph, 1 + the length of the longest path
   from an operation without predecessor. Numbers are shared between
   types.
3. Branch letters: the level graph is split, between the operations
   every path goes through, into forks whose branches get a letter in
   screen order (top to bottom, then left to right). Several operations
   without predecessor are the branches of a fork. A join may close
   several nested forks at once, but must close every branch of a fork.
4. Fallback rule "S2": a part of the graph that is not a proper nesting
   of forks and joins gets one letter per rank, only when several of its
   operations share the same number.
5. Groups: children codes are built from the code of their group without
   its prefix, a dot and their own number, each with the prefix of its
   own type (``ASM2`` contains ``OP2.1``, ``LOG2.2A``).

Graph irregularities never raise: a dependency closing a cycle (found by
a depth-first walk in screen order) is ignored, and so are dependencies
implied by a longer path (transitive ones), which carry no structure.
"""

import heapq
from collections.abc import Iterable, Mapping, Sequence
from string import ascii_uppercase

from baby_plm.domain.operation import OperationId
from baby_plm.domain.project import Project

type _Key = tuple[int, float, float, int]
type _Edge = tuple[OperationId, OperationId]
type _Successors = dict[OperationId, list[OperationId]]

_LEVEL_SEPARATOR = "."


def compute_codes(project: Project) -> dict[OperationId, str]:
    """Return the code of every operation of the project, at every level.

    The result follows the project insertion order. This function never
    raises on the content of a project, even with dependency cycles.
    """
    keys = _screen_keys(project)
    children: dict[OperationId | None, list[OperationId]] = {}
    for operation_id in project.operations:
        children.setdefault(project.parent_of(operation_id), []).append(operation_id)
    edges = _level_edges(project)
    local: dict[OperationId, str] = {}
    for parent, members in children.items():
        local.update(_level_codes(members, edges.get(parent, {}), keys))
    return {
        operation_id: _prefix(project, operation_id)
        + _full_suffix(project, operation_id, local)
        for operation_id in project.operations
    }


def _screen_keys(project: Project) -> dict[OperationId, _Key]:
    """Sort key of each operation: top to bottom, left to right, unplaced last."""
    keys: dict[OperationId, _Key] = {}
    for index, operation_id in enumerate(project.operations):
        position = project.positions.get(operation_id)
        if position is None:
            keys[operation_id] = (1, 0.0, 0.0, index)
        else:
            keys[operation_id] = (0, position.y, position.x, index)
    return keys


def _prefix(project: Project, operation_id: OperationId) -> str:
    operation_type = project.operation_types.get(
        project.get_operation(operation_id).type_id
    )
    return operation_type.prefix if operation_type is not None else ""


def _full_suffix(
    project: Project, operation_id: OperationId, local: Mapping[OperationId, str]
) -> str:
    """Code without prefix: the local codes of the ancestors, then its own."""
    return _LEVEL_SEPARATOR.join(local[node] for node in _chain(project, operation_id))


def _level_edges(
    project: Project,
) -> dict[OperationId | None, dict[_Edge, None]]:
    """Dependencies projected on each level, keyed by the parent of the level.

    Each dependency gives at most one edge: between the first two
    different operations of the ancestor chains of its ends, read from
    the top level down. Deeper levels have different parents.
    """
    edges: dict[OperationId | None, dict[_Edge, None]] = {}
    for dependency in project.dependencies:
        upstream_chain = _chain(project, dependency.upstream)
        downstream_chain = _chain(project, dependency.downstream)
        parent: OperationId | None = None
        for upstream, downstream in zip(upstream_chain, downstream_chain, strict=False):
            if upstream != downstream:
                edges.setdefault(parent, {})[upstream, downstream] = None
                break
            parent = upstream
    return edges


def _chain(project: Project, operation_id: OperationId) -> tuple[OperationId, ...]:
    """The operation and its ancestors, top level first."""
    return (*reversed(project.ancestors_of(operation_id)), operation_id)


def _level_codes(
    members: Sequence[OperationId],
    edges: Iterable[_Edge],
    keys: Mapping[OperationId, _Key],
) -> dict[OperationId, str]:
    """Code without prefix of each operation of one level: number and letters."""
    graph = _LevelGraph(members, edges, keys)
    return {node: f"{graph.ranks[node]}{graph.letters[node]}" for node in members}


class _LevelGraph:
    """Acyclic, transitively reduced graph of one level, with its codes."""

    def __init__(
        self,
        members: Sequence[OperationId],
        edges: Iterable[_Edge],
        keys: Mapping[OperationId, _Key],
    ) -> None:
        self._keys = keys
        nodes = sorted(members, key=keys.__getitem__)
        successors = _acyclic_successors(nodes, edges, keys)
        self.order = _topological_order(nodes, successors, keys)
        self.successors = _transitive_reduction(self.order, successors)
        self.predecessors: _Successors = {node: [] for node in nodes}
        for node in self.order:
            for successor in self.successors[node]:
                self.predecessors[successor].append(node)
        self.ranks = self._compute_ranks()
        self.letters: dict[OperationId, str] = {}
        self._assign_letters()

    def _compute_ranks(self) -> dict[OperationId, int]:
        ranks = dict.fromkeys(self.order, 1)
        for node in self.order:
            for successor in self.successors[node]:
                ranks[successor] = max(ranks[successor], ranks[node] + 1)
        return ranks

    def _assign_letters(self) -> None:
        """Split regions into forks and series of mandatory operations (S1)."""
        pending: list[tuple[list[OperationId], str]] = [(self.order, "")]
        while pending:
            region, prefix = pending.pop()
            if len(region) == 1:
                self.letters[region[0]] = prefix
                continue
            components = self._components(region)
            if len(components) > 1:
                pending.extend(self._fork(region, components, prefix))
                continue
            cuts = self._cut_nodes(region)
            if not cuts:
                self._fallback(region, prefix)
                continue
            segment: list[OperationId] = []
            for node in region:
                if node in cuts:
                    self.letters[node] = prefix
                    if segment:
                        pending.append((segment, prefix))
                    segment = []
                else:
                    segment.append(node)
            if segment:
                pending.append((segment, prefix))

    def _fork(
        self,
        region: list[OperationId],
        components: list[list[OperationId]],
        prefix: str,
    ) -> list[tuple[list[OperationId], str]]:
        """Give one letter per branch, if each branch starts with one operation.

        Otherwise some branches merge before the join that closes the
        fork: the whole fork falls back to rule S2.
        """
        entries: list[OperationId] = []
        for component in components:
            members = set(component)
            starts = [
                node
                for node in component
                if not any(p in members for p in self.predecessors[node])
            ]
            if len(starts) != 1:
                self._fallback(region, prefix)
                return []
            entries.append(starts[0])
        branches = sorted(
            zip(entries, components, strict=True),
            key=lambda branch: self._keys[branch[0]],
        )
        return [
            (component, prefix + _letter(index))
            for index, (_, component) in enumerate(branches)
        ]

    def _fallback(self, region: Sequence[OperationId], prefix: str) -> None:
        """Rule S2: one letter per rank, when several operations share it."""
        by_rank: dict[int, list[OperationId]] = {}
        for node in region:
            by_rank.setdefault(self.ranks[node], []).append(node)
        for nodes in by_rank.values():
            if len(nodes) == 1:
                self.letters[nodes[0]] = prefix
                continue
            for index, node in enumerate(sorted(nodes, key=self._keys.__getitem__)):
                self.letters[node] = prefix + _letter(index)

    def _components(self, region: Sequence[OperationId]) -> list[list[OperationId]]:
        """Weakly connected components of the region, in region order."""
        members = set(region)
        component_of: dict[OperationId, int] = {}
        components: list[list[OperationId]] = []
        for start in region:
            if start in component_of:
                continue
            index = len(components)
            component_of[start] = index
            stack = [start]
            while stack:
                node = stack.pop()
                for neighbour in (*self.successors[node], *self.predecessors[node]):
                    if neighbour in members and neighbour not in component_of:
                        component_of[neighbour] = index
                        stack.append(neighbour)
            components.append([])
        for node in region:
            components[component_of[node]].append(node)
        return components

    def _cut_nodes(self, region: Sequence[OperationId]) -> set[OperationId]:
        """Operations of the region on every path from its starts to its ends.

        ``region`` is in topological order. An operation is on every path
        when the paths through it are all the paths.
        """
        members = set(region)
        before: dict[OperationId, int] = {}
        for node in region:
            inside = [p for p in self.predecessors[node] if p in members]
            before[node] = sum(before[p] for p in inside) if inside else 1
        after: dict[OperationId, int] = {}
        for node in reversed(region):
            inside = [s for s in self.successors[node] if s in members]
            after[node] = sum(after[s] for s in inside) if inside else 1
        total = sum(
            before[node]
            for node in region
            if not any(s in members for s in self.successors[node])
        )
        return {node for node in region if before[node] * after[node] == total}


def _acyclic_successors(
    nodes: Sequence[OperationId],
    edges: Iterable[_Edge],
    keys: Mapping[OperationId, _Key],
) -> _Successors:
    """Successors in screen order, without the edges that close a cycle.

    A depth-first walk, in screen order, drops every edge leading back to
    an operation still being walked.
    """
    successors: _Successors = {node: [] for node in nodes}
    for upstream, downstream in edges:
        if upstream in successors and downstream in successors:
            successors[upstream].append(downstream)
    for node in nodes:
        successors[node].sort(key=keys.__getitem__)
    on_stack: set[OperationId] = set()
    done: set[OperationId] = set()
    for root in nodes:
        if root in done:
            continue
        on_stack.add(root)
        stack: list[tuple[OperationId, int]] = [(root, 0)]
        while stack:
            node, index = stack.pop()
            following = successors[node]
            if index == len(following):
                on_stack.discard(node)
                done.add(node)
                continue
            successor = following[index]
            if successor in on_stack:
                del following[index]
                stack.append((node, index))
                continue
            stack.append((node, index + 1))
            if successor not in done:
                on_stack.add(successor)
                stack.append((successor, 0))
    return successors


def _topological_order(
    nodes: Sequence[OperationId],
    successors: Mapping[OperationId, Sequence[OperationId]],
    keys: Mapping[OperationId, _Key],
) -> list[OperationId]:
    """Topological order of an acyclic graph, ties broken by screen order."""
    remaining = dict.fromkeys(nodes, 0)
    for node in nodes:
        for successor in successors[node]:
            remaining[successor] += 1
    ready = [(keys[node], node) for node in nodes if remaining[node] == 0]
    heapq.heapify(ready)
    order: list[OperationId] = []
    while ready:
        _, node = heapq.heappop(ready)
        order.append(node)
        for successor in successors[node]:
            remaining[successor] -= 1
            if remaining[successor] == 0:
                heapq.heappush(ready, (keys[successor], successor))
    return order


def _transitive_reduction(
    order: Sequence[OperationId],
    successors: Mapping[OperationId, Sequence[OperationId]],
) -> _Successors:
    """Drop the edges implied by a longer path (``order`` is topological)."""
    reachable: dict[OperationId, set[OperationId]] = {}
    reduced: _Successors = {}
    for node in reversed(order):
        following = successors[node]
        implied: set[OperationId] = set()
        for successor in following:
            implied |= reachable[successor]
        reduced[node] = [s for s in following if s not in implied]
        reachable[node] = implied.union(following)
    return reduced


def _letter(index: int) -> str:
    """Branch letter of the 0-based index: A..Z, then AA, AB..."""
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, len(ascii_uppercase))
        letters = ascii_uppercase[remainder] + letters
    return letters
