"""Editing operations that may span several commands."""

from collections.abc import Collection, Mapping, Sequence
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
    SetParent,
)
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Position,
    Project,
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
NEW_GROUP_LABEL = "Nouveau groupe"


class GroupingError(Exception):
    """The operations cannot be grouped or ungrouped as asked."""


class AddToGroupRefusal(Enum):
    """Why operations cannot be added to a group."""

    ALREADY_INSIDE = "already_inside"
    """Every operation is already in the group, at some depth."""
    NESTED = "nested"
    """A group cannot enter itself or its own content."""
    DEPENDENCY = "dependency"
    """An operation would become linked to one of its ancestors."""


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
    positioned at the top-left corner of their positions. Dependencies are
    kept as they are. One history entry.
    """
    project = stack.project
    selected = set(outermost_operations(project, operation_ids))
    parent = _common_parent(project, selected)
    order = list(project.operations)
    index = min(order.index(operation_id) for operation_id in selected)
    group = Operation(NEW_GROUP_LABEL)
    with stack.macro(GROUP_TEXT):
        stack.push(
            AddOperation(
                group,
                _top_left(project, selected),
                index=index,
                parent=parent,
            )
        )
        for operation_id in order:  # keep the children in insertion order
            if operation_id in selected:
                stack.push(SetParent(operation_id, group.id))
    return group


def can_group_operations(
    project: Project, operation_ids: Collection[OperationId]
) -> bool:
    """Return whether ``group_operations`` accepts these operations."""
    if not set(operation_ids) <= project.operations.keys():
        return False
    try:
        _common_parent(project, outermost_operations(project, operation_ids))
    except GroupingError:
        return False
    return True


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
    subtree = set(added)
    for operation_id in added:
        subtree.update(project.descendants_of(operation_id))
    for dependency in project.dependencies:
        ends = {dependency.upstream, dependency.downstream}
        if not ends.isdisjoint(subtree) and not ends.isdisjoint(new_ancestors):
            return AddToGroupRefusal.DEPENDENCY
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
    Dependencies are kept as they are.

    Raises ``AddToGroupRefusedError`` if ``add_to_group_refusal`` refuses
    the operations: nothing is recorded then.
    """
    project = stack.project
    reason = add_to_group_refusal(project, operation_ids, group_id)
    if reason is not None:
        raise AddToGroupRefusedError(reason)
    added = set(_added_to_group(project, operation_ids, group_id))
    with stack.macro(ADD_TO_GROUP_TEXT):
        for operation_id, position in (moves or {}).items():
            stack.push(MoveOperation(operation_id, position))
        previous = (group_id, *project.descendants_of(group_id))[-1]
        for operation_id in list(project.operations):  # keep their order
            if operation_id not in added:
                continue
            stack.push(SetParent(operation_id, group_id))
            stack.push(
                ReorderOperation(
                    operation_id, _index_after(project, operation_id, previous)
                )
            )
            previous = operation_id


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
    insertion order, in their current order. Their positions and
    dependencies are kept as they are. A group left without children is
    kept, as a plain operation.
    """
    project = stack.project
    selected = set(outermost_operations(project, operation_ids))
    group = _common_parent(project, selected)
    if group is None:
        raise GroupingError("The operations are not in a group")
    parent = project.parent_of(group)
    with stack.macro(UNGROUP_TEXT):
        previous = group
        for operation_id in list(project.operations):
            if operation_id not in selected:
                continue
            stack.push(SetParent(operation_id, parent))
            stack.push(
                ReorderOperation(
                    operation_id, _index_after(project, operation_id, previous)
                )
            )
            previous = operation_id


def can_ungroup_operations(
    project: Project, operation_ids: Collection[OperationId]
) -> bool:
    """Return whether ``ungroup_operations`` accepts these operations."""
    if not set(operation_ids) <= project.operations.keys():
        return False
    try:
        group = _common_parent(project, outermost_operations(project, operation_ids))
    except GroupingError:
        return False
    return group is not None


def ungroup_operation(stack: UndoStack, group_id: OperationId) -> None:
    """Dissolve a group: remove it and lift its children one level.

    One history entry.

    The group's dependencies are transferred to its children: a
    predecessor of the group precedes each child without predecessor
    inside the group, and each child without successor inside the group
    precedes the group's successors. Dependencies between descendants of
    two children count as dependencies between those children.
    """
    project = stack.project
    if not project.is_group(group_id):
        raise GroupingError("The operation is not a group")
    parent = project.parent_of(group_id)
    children = project.children_of(group_id)
    internal = _child_links(project, group_id)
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
        for dependency in new:
            if dependency not in existing:
                stack.push(AddDependency(dependency))
        for child in children:
            stack.push(SetParent(child, parent))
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


def _child_links(
    project: Project, group_id: OperationId
) -> set[tuple[OperationId, OperationId]]:
    """Dependencies inside the group, projected on its direct children."""
    child_of: dict[OperationId, OperationId] = {}
    for child in project.children_of(group_id):
        child_of[child] = child
        for descendant in project.descendants_of(child):
            child_of[descendant] = child
    links: set[tuple[OperationId, OperationId]] = set()
    for dependency in project.dependencies:
        upstream = child_of.get(dependency.upstream)
        downstream = child_of.get(dependency.downstream)
        if upstream is not None and downstream is not None and upstream != downstream:
            links.add((upstream, downstream))
    return links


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
