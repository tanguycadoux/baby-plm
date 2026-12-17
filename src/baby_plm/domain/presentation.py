"""Presentation order: the routing as a sequence of steps to show.

The order is a pure function of the project: every operation comes after
all its predecessors (topological order). Ties are broken by the place of
the nodes in the node view, left to right then top to bottom, so that the
presentation follows the reading of the graph; operations without a
position come last, in insertion order. ``graphlib`` does not guarantee
this order, hence a Kahn sort with an explicit priority.

Groups: a dependency only links siblings and applies to the whole content
of a group, so each level of the hierarchy is ordered on its own. A group
is presented in one block: a step introduces it, then its content follows,
before the next sibling (strategy "by branch") or the next level of
siblings (strategy "by level").
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from baby_plm.domain.errors import PresentationCycleError
from baby_plm.domain.layout import Position
from baby_plm.domain.operation import OperationId
from baby_plm.domain.project import Project

type _SortKey = tuple[int, float, float, int]


class PresentationStrategy(Enum):
    """How parallel branches are presented.

    ``BY_BRANCH``: each parallel branch is unrolled up to its junction
    before the next one starts, one operation per step. ``BY_LEVEL``:
    operations ready at the same time share one step.
    """

    BY_BRANCH = "by_branch"
    BY_LEVEL = "by_level"


@dataclass(frozen=True, slots=True)
class PresentationStep:
    """One step of the presentation.

    ``operation_ids`` are sibling operations shown together (a single one
    with the strategy by branch). ``groups`` are the groups containing
    them, outermost first: the context of the step.
    """

    operation_ids: tuple[OperationId, ...]
    groups: tuple[OperationId, ...] = ()


def presentation_order(
    project: Project,
    strategy: PresentationStrategy,
    positions: Mapping[OperationId, Position] | None = None,
) -> tuple[PresentationStep, ...]:
    """Return the steps presenting every operation of the project once.

    ``positions`` are the node places used to break ties (the project
    positions by default; the view passes the displayed ones, which differ
    in automatic layout mode). Raise ``PresentationCycleError`` if the
    dependencies of a level form a cycle.
    """
    places = project.positions if positions is None else positions
    insertion = {o: i for i, o in enumerate(project.operations)}

    def key(operation_id: OperationId) -> _SortKey:
        index = insertion[operation_id]
        place = places.get(operation_id)
        if place is None:
            return (1, 0.0, 0.0, index)
        return (0, place.x, place.y, index)

    steps: list[PresentationStep] = []

    def present(parent: OperationId | None, context: tuple[OperationId, ...]) -> None:
        for batch in _order_level(project, project.children_of(parent), strategy, key):
            steps.append(PresentationStep(batch, context))
            for operation_id in batch:
                if project.is_group(operation_id):
                    present(operation_id, (*context, operation_id))

    present(None, ())
    return tuple(steps)


def _order_level(
    project: Project,
    siblings: Sequence[OperationId],
    strategy: PresentationStrategy,
    key: Callable[[OperationId], _SortKey],
) -> list[tuple[OperationId, ...]]:
    """Order sibling operations into batches, following their dependencies."""
    members = set(siblings)
    successors: dict[OperationId, list[OperationId]] = {o: [] for o in siblings}
    waiting = dict.fromkeys(siblings, 0)
    for dependency in project.dependencies:
        if dependency.upstream in members:
            successors[dependency.upstream].append(dependency.downstream)
            waiting[dependency.downstream] += 1
    sources = [o for o in siblings if waiting[o] == 0]
    if strategy is PresentationStrategy.BY_BRANCH:
        batches = _by_branch(sources, successors, waiting, key)
    else:
        batches = _by_level(sources, successors, waiting, key)
    presented = {o for batch in batches for o in batch}
    if len(presented) < len(siblings):
        blocked = sorted(members - presented, key=key)
        raise PresentationCycleError(tuple(blocked))
    return batches


def _by_branch(
    sources: list[OperationId],
    successors: Mapping[OperationId, list[OperationId]],
    waiting: dict[OperationId, int],
    key: Callable[[OperationId], _SortKey],
) -> list[tuple[OperationId, ...]]:
    """Depth-first Kahn sort: the last operation made ready comes next.

    After an operation, its first ready successor continues the branch;
    when a branch stops at a junction still waiting for other branches,
    the most recently opened branch is resumed.
    """
    stack = sorted(sources, key=key, reverse=True)
    batches: list[tuple[OperationId, ...]] = []
    while stack:
        operation_id = stack.pop()
        batches.append((operation_id,))
        stack.extend(sorted(_release(operation_id, successors, waiting), key=key)[::-1])
    return batches


def _by_level(
    sources: list[OperationId],
    successors: Mapping[OperationId, list[OperationId]],
    waiting: dict[OperationId, int],
    key: Callable[[OperationId], _SortKey],
) -> list[tuple[OperationId, ...]]:
    """Kahn sort by levels: every operation ready at once shares a batch."""
    batches: list[tuple[OperationId, ...]] = []
    ready = sorted(sources, key=key)
    while ready:
        batches.append(tuple(ready))
        released = [s for o in ready for s in _release(o, successors, waiting)]
        ready = sorted(released, key=key)
    return batches


def _release(
    operation_id: OperationId,
    successors: Mapping[OperationId, list[OperationId]],
    waiting: dict[OperationId, int],
) -> list[OperationId]:
    """Mark the operation as presented and return the successors now ready."""
    ready: list[OperationId] = []
    for successor in successors[operation_id]:
        waiting[successor] -= 1
        if waiting[successor] == 0:
            ready.append(successor)
    return ready
