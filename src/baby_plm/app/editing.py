"""Editing operations that may span several commands."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import Enum

from baby_plm.app.command import Command
from baby_plm.app.commands import (
    AddDependency,
    AddOperation,
    MoveOperation,
    RemoveDependency,
    RemoveOperation,
    ReorderOperation,
    SetCollapsed,
    SetMainLink,
    SetParents,
)
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Position,
    Project,
    UnknownDependencyError,
    lift_link,
    new_operation_id,
)

REMOVE_SEVERAL_TEXT = "Supprimer les opérations"
UNLINK_SEVERAL_TEXT = "Délier les opérations"
REMOVE_SELECTION_TEXT = "Supprimer la sélection"
MOVE_SEVERAL_TEXT = "Déplacer les opérations"
GROUP_TEXT = "Grouper les opérations"
UNGROUP_TEXT = "Sortir du groupe"
DISSOLVE_TEXT = "Dissoudre le groupe"
COLLAPSE_TEXT = "Replier le groupe"
ADD_TO_GROUP_TEXT = "Ajouter au groupe"
MAKE_GROUP_TEXT = "Transformer en groupe"
INSERT_TEXT = "Insérer une opération"
NEW_GROUP_LABEL = "Nouveau groupe"


class GroupingError(Exception):
    """The operations cannot be grouped or ungrouped as asked."""


class GroupingRefusal(Enum):
    """Why operations cannot be grouped or taken out of their group."""

    INVALID = "invalid"
    """The selection does not fit the action (no operation, several parents…)."""
    CYCLE = "cycle"
    """Lifting the links to the group would close a cycle."""


class AddToGroupRefusal(Enum):
    """Why operations cannot be added to a group."""

    ALREADY_INSIDE = "already_inside"
    """Every operation is already in the group, at some depth."""
    NESTED = "nested"
    """A group cannot enter itself or its own content."""
    DEPENDENCY = "dependency"
    """An operation is linked to the group or one of its ancestors."""
    CYCLE = "cycle"
    """Lifting the links to the group would close a cycle."""


class AddToGroupRefusedError(GroupingError):
    """The operations cannot be added to the group; ``reason`` says why."""

    def __init__(self, reason: AddToGroupRefusal) -> None:
        super().__init__(f"Adding to the group refused: {reason.value}")
        self.reason = reason


def create_operation(stack: UndoStack, label: str, position: Position) -> Operation:
    """Add a new operation placed at ``position`` and return it."""
    operation = Operation(label)
    stack.push(AddOperation(operation, position))
    return operation


def insert_operation(
    stack: UndoStack, dependency: Dependency, label: str, position: Position
) -> Operation:
    """Insert a new operation on a dependency, and return it.

    ``A -> B`` becomes ``A -> new -> B``: the new operation (default type,
    labelled ``label``, placed at ``position``) is a sibling of A and B,
    right after A in the insertion order. If A -> B was a main link, both
    new links are. One history entry, « Insérer une opération ». No cycle
    can appear, since A -> B was none. Raises
    ``UnknownDependencyError`` if the dependency does not exist.
    """
    project = stack.project
    if dependency not in project.dependencies:
        raise UnknownDependencyError(dependency.upstream, dependency.downstream)
    operation = Operation(label)
    index = list(project.operations).index(dependency.upstream) + 1
    main = project.is_main_link(dependency)
    with stack.macro(INSERT_TEXT):
        stack.push(
            AddOperation(
                operation,
                position,
                index=index,
                parent=project.parent_of(dependency.upstream),
            )
        )
        stack.push(RemoveDependency(dependency))
        stack.push(AddDependency(Dependency(dependency.upstream, operation.id)))
        stack.push(AddDependency(Dependency(operation.id, dependency.downstream)))
        if main:
            stack.push(SetMainLink(Dependency(dependency.upstream, operation.id), True))
            stack.push(
                SetMainLink(Dependency(operation.id, dependency.downstream), True)
            )
    return operation


def remove_operations(stack: UndoStack, operation_ids: Collection[OperationId]) -> None:
    """Remove operations and their dependencies as one history entry.

    Removing a group removes its content: operations nested in another
    removed one are skipped.
    """
    remove_elements(stack, operation_ids, ())


def remove_elements(
    stack: UndoStack,
    operation_ids: Collection[OperationId],
    dependencies: Collection[Dependency],
) -> None:
    """Remove operations and dependencies together, as one history entry.

    Removing an operation removes its content and its dependencies:
    operations nested in another removed one are skipped, and so are the
    given dependencies that removed operations take away (or that no
    longer exist). Nothing is recorded if there is nothing to remove.
    """
    project = stack.project
    roots = outermost_operations(project, operation_ids)
    removed = set(roots)
    for root in roots:
        removed.update(project.descendants_of(root))
    existing = set(project.dependencies)
    unlinks = [
        RemoveDependency(dependency)
        for dependency in dict.fromkeys(dependencies)  # ordered set
        if dependency in existing
        and dependency.upstream not in removed
        and dependency.downstream not in removed
    ]
    removals = [RemoveOperation(operation_id) for operation_id in roots]
    if not unlinks:
        text = REMOVE_SEVERAL_TEXT
    elif not removals:
        text = UNLINK_SEVERAL_TEXT
    else:
        text = REMOVE_SELECTION_TEXT
    _push_as_one(stack, [*unlinks, *removals], text)


def move_operations(stack: UndoStack, moves: Mapping[OperationId, Position]) -> None:
    """Move nodes as one history entry."""
    commands = [MoveOperation(operation_id, pos) for operation_id, pos in moves.items()]
    _push_as_one(stack, commands, MOVE_SEVERAL_TEXT)


def group_operations(
    stack: UndoStack, operation_ids: Collection[OperationId]
) -> Operation:
    """Wrap operations sharing the same parent into a new group, and return it.

    Operations nested in another of the given ones are skipped: they move
    with it. The group (of the default type, labelled "Nouveau groupe") takes the
    place of the grouped operations: it is nested in their parent,
    inserted at the place of the first of them in the insertion order and
    positioned at the top-left corner of their positions. Links between
    grouped operations stay inside the group; links with the outside are
    lifted to the group, without duplicates. One history entry.

    Raises ``GroupingError`` if ``group_refusal`` refuses the operations:
    nothing is recorded then.
    """
    project = stack.project
    for operation_id in operation_ids:
        project.get_operation(operation_id)
    if group_refusal(project, operation_ids) is not None:
        raise GroupingError("The operations cannot be grouped")
    selected = outermost_operations(project, operation_ids)
    parent = _common_parent(project, selected)
    order = list(project.operations)
    index = min(order.index(operation_id) for operation_id in selected)
    group = Operation(NEW_GROUP_LABEL)
    moves = dict.fromkeys(selected, group.id)
    relink = _relink(project, moves, (group.id, parent))
    assert relink is not None, "a new group has no link to its content"
    with stack.macro(GROUP_TEXT):
        _push_unlinks(stack, relink)
        stack.push(
            AddOperation(
                group,
                _top_left(project, selected),
                index=index,
                parent=parent,
            )
        )
        stack.push(SetParents(moves))
        _push_links(stack, relink)
    return group


def group_refusal(
    project: Project, operation_ids: Collection[OperationId]
) -> GroupingRefusal | None:
    """Return why ``group_operations`` refuses these operations, None if it accepts.

    The operations must share the same parent, and lifting their links
    with the outside to the new group must not close a cycle (``X -> A``
    and ``B -> X`` with A and B grouped).
    """
    if not set(operation_ids) <= project.operations.keys():
        return GroupingRefusal.INVALID
    selected = outermost_operations(project, operation_ids)
    try:
        parent = _common_parent(project, selected)
    except GroupingError:
        return GroupingRefusal.INVALID
    new_group = new_operation_id()
    relink = _relink(project, dict.fromkeys(selected, new_group), (new_group, parent))
    if relink is None or _closes_cycle(project, relink):
        return GroupingRefusal.CYCLE
    return None


def can_group_operations(
    project: Project, operation_ids: Collection[OperationId]
) -> bool:
    """Return whether ``group_operations`` accepts these operations."""
    return group_refusal(project, operation_ids) is None


def add_to_group_refusal(
    project: Project, operation_ids: Collection[OperationId], group_id: OperationId
) -> AddToGroupRefusal | None:
    """Return why ``add_to_group`` refuses these operations, None if it accepts them.

    Any operation can receive others: a group is an operation, and one
    without children becomes a group by receiving them. Only the outermost
    operations count, and those already in the group (at any depth) are
    left as they are. Raises ``UnknownOperationError`` if an operation
    does not belong to the project.
    """
    for operation_id in (*operation_ids, group_id):
        project.get_operation(operation_id)
    added = _added_to_group(project, operation_ids, group_id)
    if not added:
        return AddToGroupRefusal.ALREADY_INSIDE
    new_ancestors = {group_id, *project.ancestors_of(group_id)}
    if not new_ancestors.isdisjoint(added):
        return AddToGroupRefusal.NESTED
    relink = _relink(project, dict.fromkeys(added, group_id))
    if relink is None:
        return AddToGroupRefusal.DEPENDENCY
    if _closes_cycle(project, relink):
        return AddToGroupRefusal.CYCLE
    return None


def add_to_group(
    stack: UndoStack,
    operation_ids: Collection[OperationId],
    group_id: OperationId,
    moves: Mapping[OperationId, Position] | None = None,
) -> None:
    """Nest operations in a group, and move nodes, as one history entry.

    Operations nested in another of the given ones are skipped: they move
    with it; those already in the group (at any depth) stay where they
    are. The others become children of the group, placed after its last
    descendant in the insertion order, in their current order. An
    operation without children becomes a group this way, keeping its own
    data and dependencies. ``moves``
    gives new positions (typically where the operations were dropped).
    Links between added operations are kept; links with their former
    siblings are lifted to the level where their ends become siblings
    (typically, they then link the group), without duplicates.

    Raises ``AddToGroupRefusedError`` if ``add_to_group_refusal`` refuses
    the operations: nothing is recorded then.
    """
    project = stack.project
    reason = add_to_group_refusal(project, operation_ids, group_id)
    if reason is not None:
        raise AddToGroupRefusedError(reason)
    added = _added_to_group(project, operation_ids, group_id)
    with stack.macro(ADD_TO_GROUP_TEXT):
        for operation_id, position in (moves or {}).items():
            stack.push(MoveOperation(operation_id, position))
        previous = (group_id, *project.descendants_of(group_id))[-1]
        parents = dict.fromkeys(added, group_id)
        relink = _relink(project, parents)
        assert relink is not None, "checked by add_to_group_refusal"
        _push_unlinks(stack, relink)
        stack.push(SetParents(parents))
        _push_links(stack, relink)
        _place_after(stack, added, previous)


def make_group(stack: UndoStack, operation_id: OperationId, label: str) -> Operation:
    """Turn an operation without children into a group, and return its new child.

    The operation keeps its own data and dependencies, which then apply
    to its whole content. Its first child is a new operation of the
    default type, labelled ``label``, placed at the operation's position
    and right after it in the insertion order. One history entry.
    """
    project = stack.project
    if project.is_group(operation_id):
        raise GroupingError("The operation is already a group")
    child = Operation(label)
    index = list(project.operations).index(operation_id) + 1
    with stack.macro(MAKE_GROUP_TEXT):
        stack.push(
            AddOperation(
                child,
                project.positions.get(operation_id),
                index=index,
                parent=operation_id,
            )
        )
    return child


def can_make_group(project: Project, operation_id: OperationId) -> bool:
    """Return whether ``make_group`` accepts this operation."""
    return operation_id in project.operations and not project.is_group(operation_id)


def can_ungroup_operation(project: Project, operation_id: OperationId) -> bool:
    """Return whether ``ungroup_operation`` can dissolve this operation."""
    return operation_id in project.operations and project.is_group(operation_id)


def set_main_link(stack: UndoStack, dependency: Dependency, main: bool) -> None:
    """Mark the dependency as a main link of the layout, or not.

    Marking it unmarks, in the same history entry, the main links sharing
    its upstream or downstream operation. Nothing is recorded if the
    dependency is already in the requested state.
    """
    if stack.project.is_main_link(dependency) != main:
        stack.push(SetMainLink(dependency, main))


def set_group_collapsed(
    stack: UndoStack,
    group_id: OperationId,
    collapsed: bool,
    position: Position | None = None,
) -> None:
    """Collapse a group into a single node, or expand it, as one history entry.

    When collapsing, ``position`` (if given) is where the collapsed node is
    placed: typically where the expanded group was shown. The children
    keep their positions. Nothing is recorded if the group is already in
    the requested state.
    """
    project = stack.project
    if not project.is_group(group_id):
        raise GroupingError("The operation is not a group")
    if project.is_collapsed(group_id) == collapsed:
        return
    if not collapsed or position is None:
        stack.push(SetCollapsed(group_id, collapsed))
        return
    with stack.macro(COLLAPSE_TEXT):
        stack.push(SetCollapsed(group_id, collapsed))
        stack.push(MoveOperation(group_id, position))


def ungroup_operations(
    stack: UndoStack,
    operation_ids: Collection[OperationId],
) -> None:
    """Take operations out of their group, one level up, as one history entry.

    The operations must share the same group; operations nested in another
    of the given ones are skipped: they move with it. Each one is nested
    in the group's parent and placed right after the group in the
    insertion order, in their current order. Their positions and the
    links between them are kept; links with siblings left in the group
    are lifted to the group (``P -> X`` becomes ``G -> X``, ``X -> S``
    becomes ``X -> G``). A group left without children is kept, as a
    plain operation.

    Raises ``GroupingError`` if ``ungroup_refusal`` refuses the
    operations: nothing is recorded then.
    """
    project = stack.project
    if ungroup_refusal(project, operation_ids) is not None:
        raise GroupingError("The operations cannot leave their group")
    selected = outermost_operations(project, operation_ids)
    group = _common_parent(project, selected)
    assert group is not None, "checked by ungroup_refusal"
    moves = dict.fromkeys(selected, project.parent_of(group))
    relink = _relink(project, moves)
    assert relink is not None, "operations leaving a group are not nested"
    with stack.macro(UNGROUP_TEXT):
        _push_unlinks(stack, relink)
        stack.push(SetParents(moves))
        _push_links(stack, relink)
        _place_after(stack, selected, group)


def ungroup_refusal(
    project: Project, operation_ids: Collection[OperationId]
) -> GroupingRefusal | None:
    """Return why ``ungroup_operations`` refuses these operations, None if it accepts.

    The operations must share the same group, and lifting their links
    with the siblings left in the group must not close a cycle: an
    operation in the middle of a chain (``P -> X -> S``) cannot leave, as
    ``G -> X -> G`` would be a cycle.
    """
    if not set(operation_ids) <= project.operations.keys():
        return GroupingRefusal.INVALID
    selected = outermost_operations(project, operation_ids)
    try:
        group = _common_parent(project, selected)
    except GroupingError:
        return GroupingRefusal.INVALID
    if group is None:
        return GroupingRefusal.INVALID
    relink = _relink(project, dict.fromkeys(selected, project.parent_of(group)))
    if relink is None or _closes_cycle(project, relink):
        return GroupingRefusal.CYCLE
    return None


def can_ungroup_operations(
    project: Project, operation_ids: Collection[OperationId]
) -> bool:
    """Return whether ``ungroup_operations`` accepts these operations."""
    return ungroup_refusal(project, operation_ids) is None


def ungroup_operation(stack: UndoStack, group_id: OperationId) -> None:
    """Dissolve a group: remove it and lift its children one level.

    One history entry.

    The group's dependencies are transferred to its children: a
    predecessor of the group precedes each child without predecessor
    inside the group, and each child without successor inside the group
    precedes the group's successors.
    """
    project = stack.project
    if not project.is_group(group_id):
        raise GroupingError("The operation is not a group")
    parent = project.parent_of(group_id)
    children = project.children_of(group_id)
    members = set(children)
    internal = [
        (d.upstream, d.downstream)
        for d in project.dependencies
        if d.upstream in members and d.downstream in members
    ]
    sources = [c for c in children if all(down != c for _, down in internal)]
    sinks = [c for c in children if all(up != c for up, _ in internal)]
    old = list(project.dependencies_of(group_id))
    new: dict[Dependency, None] = {}  # ordered set
    for dependency in old:
        if dependency.downstream == group_id:
            for child in sources:
                new[Dependency(dependency.upstream, child)] = None
        else:
            for child in sinks:
                new[Dependency(child, dependency.downstream)] = None
    existing = set(project.dependencies)
    with stack.macro(DISSOLVE_TEXT):
        for dependency in old:
            stack.push(RemoveDependency(dependency))
        stack.push(SetParents(dict.fromkeys(children, parent)))
        for dependency in new:
            if dependency not in existing:
                stack.push(AddDependency(dependency))
        stack.push(RemoveOperation(group_id))


def _common_parent(
    project: Project, operation_ids: Collection[OperationId]
) -> OperationId | None:
    """Parent shared by the operations, or raise ``GroupingError``."""
    if not operation_ids:
        raise GroupingError("No operation given")
    parents = {project.parent_of(operation_id) for operation_id in operation_ids}
    if len(parents) != 1:
        raise GroupingError("Grouped operations must have the same parent")
    (parent,) = parents
    return parent


def _index_after(
    project: Project, operation_id: OperationId, previous: OperationId
) -> int:
    """Index moving ``operation_id`` right after ``previous`` in the order."""
    order = [o for o in project.operations if o != operation_id]
    return order.index(previous) + 1


def _top_left(
    project: Project, operation_ids: Collection[OperationId]
) -> Position | None:
    """Top-left corner of the operations' positions, None if none is placed."""
    positions = [project.positions[o] for o in operation_ids if o in project.positions]
    if not positions:
        return None
    return Position(min(p.x for p in positions), min(p.y for p in positions))


@dataclass(frozen=True, slots=True)
class _Relink:
    """Links to replace when operations change parent."""

    removed: tuple[Dependency, ...]
    """Links whose ends would no longer be siblings."""
    added: tuple[Dependency, ...]
    """Those links lifted, without duplicates nor existing links."""


def _relink(
    project: Project,
    moves: Mapping[OperationId, OperationId | None],
    new_group: tuple[OperationId, OperationId | None] | None = None,
) -> _Relink | None:
    """Lift the links broken by moving operations to new parents.

    ``moves`` maps each moved operation to its new parent; ``new_group``
    is a group about to be created, with its parent. Return None if a
    link cannot be lifted: it would link an operation and its ancestor.
    """

    def parent_of(operation_id: OperationId) -> OperationId | None:
        if operation_id in moves:
            return moves[operation_id]
        if new_group is not None and operation_id == new_group[0]:
            return new_group[1]
        return project.parent_of(operation_id)

    removed = tuple(
        d
        for d in project.dependencies
        if (d.upstream in moves or d.downstream in moves)
        and parent_of(d.upstream) != parent_of(d.downstream)
    )
    kept = set(project.dependencies).difference(removed)
    added: dict[Dependency, None] = {}  # ordered set
    for dependency in removed:
        link = lift_link(dependency.upstream, dependency.downstream, parent_of)
        if link is None:
            return None
        lifted = Dependency(*link)
        if lifted not in kept:
            added[lifted] = None
    return _Relink(removed, tuple(added))


def _closes_cycle(project: Project, relink: _Relink) -> bool:
    """Whether a lifted link closes a cycle once the links are replaced."""
    successors: dict[OperationId, list[OperationId]] = {}
    links = set(project.dependencies).difference(relink.removed)
    for dependency in (*links, *relink.added):
        successors.setdefault(dependency.upstream, []).append(dependency.downstream)
    for dependency in relink.added:
        reached: set[OperationId] = set()
        pending = [dependency.downstream]
        while pending:
            current = pending.pop()
            if current == dependency.upstream:
                return True
            if current not in reached:
                reached.add(current)
                pending.extend(successors.get(current, ()))
    return False


def _push_unlinks(stack: UndoStack, relink: _Relink) -> None:
    for dependency in relink.removed:
        stack.push(RemoveDependency(dependency))


def _push_links(stack: UndoStack, relink: _Relink) -> None:
    for dependency in relink.added:
        stack.push(AddDependency(dependency))


def _place_after(
    stack: UndoStack, operation_ids: Collection[OperationId], previous: OperationId
) -> None:
    """Place the operations right after ``previous``, in their current order."""
    project = stack.project
    for operation_id in [o for o in project.operations if o in operation_ids]:
        stack.push(
            ReorderOperation(
                operation_id, _index_after(project, operation_id, previous)
            )
        )
        previous = operation_id


def _added_to_group(
    project: Project, operation_ids: Collection[OperationId], group_id: OperationId
) -> list[OperationId]:
    """Outermost operations that are not already in the group."""
    return [
        operation_id
        for operation_id in outermost_operations(project, operation_ids)
        if group_id not in project.ancestors_of(operation_id)
    ]


def outermost_operations(
    project: Project, operation_ids: Collection[OperationId]
) -> list[OperationId]:
    """The operations that have no ancestor among ``operation_ids``.

    Those nested in another of the given operations follow it (they are
    moved, removed or copied with it).
    """
    selected = set(operation_ids)
    return [
        operation_id
        for operation_id in operation_ids
        if selected.isdisjoint(project.ancestors_of(operation_id))
    ]


def _push_as_one(
    stack: UndoStack,
    commands: Sequence[Command],
    several_text: str,
) -> None:
    if len(commands) == 1:
        stack.push(commands[0])
        return
    if not commands:
        return
    with stack.macro(several_text):
        for command in commands:
            stack.push(command)
