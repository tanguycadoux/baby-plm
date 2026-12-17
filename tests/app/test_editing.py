"""Tests for multi-command editing operations."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    GroupingError,
    GroupingRefusal,
    UndoStack,
    can_group_operations,
    can_ungroup_operation,
    can_ungroup_operations,
    create_operation,
    group_operations,
    group_refusal,
    insert_operation,
    move_operations,
    remove_operations,
    set_group_collapsed,
    set_main_link,
    ungroup_operation,
    ungroup_operations,
    ungroup_refusal,
)
from baby_plm.domain import (
    ASSEMBLY,
    DEFAULT_OPERATION_TYPE_ID,
    Dependency,
    Operation,
    OperationId,
    Position,
    Project,
    UnknownDependencyError,
    UnknownOperationError,
)
from tests.app.snapshot import snapshot

CUT, WELD, PAINT = Operation("Cut"), Operation("Weld"), Operation("Paint")


@pytest.fixture
def stack() -> UndoStack:
    """Cut, Weld and Paint, not linked: groups only hold linked siblings."""
    stack = UndoStack(Project("Frame"))
    for index, operation in enumerate((CUT, WELD, PAINT)):
        stack.push(AddOperation(operation, Position(index * 100, 0)))
    stack.set_clean()
    return stack


@pytest.fixture
def linked(stack: UndoStack) -> UndoStack:
    """Cut -> Weld -> Paint."""
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    stack.push(AddDependency(Dependency(WELD.id, PAINT.id)))
    stack.set_clean()
    return stack


def test_create_operation(stack: UndoStack) -> None:
    operation = create_operation(stack, "Drill", Position(5, 6))

    assert stack.project.get_operation(operation.id).label == "Drill"
    assert stack.project.positions[operation.id] == Position(5, 6)
    assert stack.undo_text == "Ajouter l'opération"


def test_remove_one_operation(linked: UndoStack) -> None:
    stack = linked
    remove_operations(stack, [WELD.id])

    assert WELD.id not in stack.project.operations
    assert stack.project.dependencies == ()
    assert stack.undo_text == "Supprimer l'opération"


def test_remove_several_operations_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    remove_operations(stack, [CUT.id, WELD.id])

    assert list(stack.project.operations) == [PAINT.id]
    assert stack.undo_text == "Supprimer les opérations"
    stack.undo()
    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_remove_nothing_pushes_nothing(stack: UndoStack) -> None:
    remove_operations(stack, [])

    assert stack.is_clean


def test_move_several_operations_is_one_entry(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    move_operations(stack, {CUT.id: Position(1, 1), PAINT.id: Position(2, 2)})

    assert stack.project.positions[PAINT.id] == Position(2, 2)
    assert stack.undo_text == "Déplacer les opérations"
    stack.undo()
    assert snapshot(stack.project) == before


def test_move_one_operation(stack: UndoStack) -> None:
    move_operations(stack, {CUT.id: Position(1, 1)})

    assert stack.undo_text == "Déplacer l'opération"


def test_remove_group_with_its_selected_content(stack: UndoStack) -> None:
    frame = Operation("Frame")
    stack.project.add_operation(frame)
    stack.project.set_parent(WELD.id, frame.id)
    before = snapshot(stack.project)

    remove_operations(stack, [WELD.id, frame.id])

    assert list(stack.project.operations) == [CUT.id, PAINT.id]
    assert stack.undo_text == "Supprimer l'opération"
    stack.undo()
    assert snapshot(stack.project) == before


# Group


def test_group_operations(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    group = group_operations(stack, [WELD.id, CUT.id])

    project = stack.project
    assert project.get_operation(group.id) == group
    assert group.label == "Nouveau groupe"
    assert group.type_id == DEFAULT_OPERATION_TYPE_ID
    assert project.parent_of(group.id) is None
    assert project.children_of(group.id) == (CUT.id, WELD.id)
    assert list(project.operations) == [group.id, CUT.id, WELD.id, PAINT.id]
    assert project.positions[group.id] == Position(0, 0)
    assert project.dependencies == before.dependencies
    assert stack.undo_text == "Grouper les opérations"
    after = snapshot(project)
    stack.undo()
    assert snapshot(project) == before
    assert stack.is_clean
    stack.redo()
    assert snapshot(project) == after


def test_group_keeps_links_between_grouped_operations(linked: UndoStack) -> None:
    stack = linked
    before = snapshot(stack.project)

    group = group_operations(stack, [CUT.id, WELD.id, PAINT.id])

    assert stack.project.dependencies == before.dependencies
    assert stack.project.children_of(group.id) == (CUT.id, WELD.id, PAINT.id)
    stack.undo()
    assert snapshot(stack.project) == before


def test_group_lifts_links_with_the_outside(linked: UndoStack) -> None:
    stack = linked
    before = snapshot(stack.project)

    group = group_operations(stack, [CUT.id, WELD.id])

    assert stack.project.dependencies == (
        Dependency(CUT.id, WELD.id),
        Dependency(group.id, PAINT.id),
    )
    assert stack.undo_text == "Grouper les opérations"
    after = snapshot(stack.project)
    stack.undo()
    assert snapshot(stack.project) == before
    stack.redo()
    assert snapshot(stack.project) == after


def test_group_lifts_links_without_duplicates(linked: UndoStack) -> None:
    stack = linked
    stack.push(AddDependency(Dependency(CUT.id, PAINT.id)))

    group = group_operations(stack, [CUT.id, WELD.id])

    assert stack.project.dependencies == (
        Dependency(CUT.id, WELD.id),
        Dependency(group.id, PAINT.id),
    )


def test_group_refuses_a_cycle_through_the_group(linked: UndoStack) -> None:
    stack = linked

    assert group_refusal(stack.project, [CUT.id, PAINT.id]) is GroupingRefusal.CYCLE
    assert not can_group_operations(stack.project, [CUT.id, PAINT.id])
    with pytest.raises(GroupingError):
        group_operations(stack, [CUT.id, PAINT.id])
    assert stack.is_clean


def test_group_refusal_of_invalid_selections(stack: UndoStack) -> None:
    project = stack.project

    assert group_refusal(project, []) is GroupingRefusal.INVALID
    assert group_refusal(project, [Operation("Unknown").id]) is (
        GroupingRefusal.INVALID
    )
    assert group_refusal(project, [CUT.id, WELD.id]) is None


def test_ungroup_lifts_links_with_siblings_left_in_the_group(
    linked: UndoStack,
) -> None:
    stack = linked
    group = group_operations(stack, [CUT.id, WELD.id, PAINT.id])
    before = snapshot(stack.project)

    ungroup_operations(stack, [CUT.id])
    ungroup_operations(stack, [PAINT.id])

    assert stack.project.dependencies == (
        Dependency(CUT.id, group.id),
        Dependency(group.id, PAINT.id),
    )
    stack.undo()
    stack.undo()
    assert snapshot(stack.project) == before


def test_ungroup_refuses_an_operation_in_the_middle_of_a_chain(
    linked: UndoStack,
) -> None:
    stack = linked
    group_operations(stack, [CUT.id, WELD.id, PAINT.id])
    stack.set_clean()

    assert ungroup_refusal(stack.project, [WELD.id]) is GroupingRefusal.CYCLE
    assert not can_ungroup_operations(stack.project, [WELD.id])
    with pytest.raises(GroupingError):
        ungroup_operations(stack, [WELD.id])
    assert can_ungroup_operations(stack.project, [CUT.id, WELD.id, PAINT.id])
    assert ungroup_refusal(stack.project, [CUT.id]) is None
    assert stack.is_clean


def test_group_takes_the_place_of_the_first_operation(stack: UndoStack) -> None:
    stack.push(AddOperation(Operation("Drill"), Position(150, -20)))
    drill_id = list(stack.project.operations)[-1]

    group = group_operations(stack, [drill_id, WELD.id])

    assert list(stack.project.operations).index(group.id) == 1
    assert stack.project.positions[group.id] == Position(100, -20)


def test_group_unplaced_operations_has_no_position() -> None:
    stack = UndoStack(Project("Frame"))
    stack.push(AddOperation(CUT))

    group = group_operations(stack, [CUT.id])

    assert group.id not in stack.project.positions


def test_group_inside_a_group(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id, PAINT.id])

    inner = group_operations(stack, [PAINT.id, WELD.id])

    project = stack.project
    assert project.parent_of(inner.id) == outer.id
    assert project.children_of(outer.id) == (CUT.id, inner.id)
    assert project.children_of(inner.id) == (WELD.id, PAINT.id)


def test_group_rejects_operations_of_different_parents(stack: UndoStack) -> None:
    group_operations(stack, [CUT.id, WELD.id])
    before = snapshot(stack.project)
    undo_text = stack.undo_text

    with pytest.raises(GroupingError):
        group_operations(stack, [WELD.id, PAINT.id])

    assert snapshot(stack.project) == before
    assert stack.undo_text == undo_text


def test_group_rejects_nothing_and_unknown_operations(stack: UndoStack) -> None:
    unknown = Operation("Unknown").id

    with pytest.raises(GroupingError):
        group_operations(stack, [])
    with pytest.raises(UnknownOperationError):
        group_operations(stack, [CUT.id, unknown])
    assert stack.is_clean


# Ungroup


def make_group(stack: UndoStack, *children: OperationId) -> OperationId:
    """Group the operations without recording history."""
    group = Operation("Group", type_id=ASSEMBLY.id)
    stack.project.add_operation(group, Position(0, 0))
    for child in children:
        stack.project.set_parent(child, group.id)
    return group.id


def test_ungroup_lifts_children_and_transfers_dependencies() -> None:
    """Cut -> [A -> B, C] -> Paint."""
    a, b, c = Operation("A"), Operation("B"), Operation("C")
    project = Project("Frame")
    for operation in (CUT, a, b, c, PAINT):
        project.add_operation(operation)
    stack = UndoStack(project)
    group_id = make_group(stack, a.id, b.id, c.id)
    for upstream, downstream in [
        (CUT.id, group_id),
        (a.id, b.id),
        (group_id, PAINT.id),
    ]:
        project.add_dependency(Dependency(upstream, downstream))
    before = snapshot(project)

    ungroup_operation(stack, group_id)

    assert group_id not in project.operations
    assert project.children_of(None) == (CUT.id, a.id, b.id, c.id, PAINT.id)
    assert set(project.dependencies) == {
        Dependency(a.id, b.id),
        Dependency(CUT.id, a.id),
        Dependency(CUT.id, c.id),
        Dependency(b.id, PAINT.id),
        Dependency(c.id, PAINT.id),
    }
    assert len(project.dependencies) == 5
    assert stack.undo_text == "Dissoudre le groupe"
    after = snapshot(project)
    stack.undo()
    assert snapshot(project) == before
    stack.redo()
    assert snapshot(project) == after


def test_ungroup_nested_group_lifts_children_one_level(stack: UndoStack) -> None:
    outer = make_group(stack, CUT.id, WELD.id)
    inner = make_group(stack, WELD.id)
    stack.project.set_parent(inner, outer)
    before = snapshot(stack.project)

    ungroup_operation(stack, inner)

    assert stack.project.parent_of(WELD.id) == outer
    assert stack.project.children_of(outer) == (CUT.id, WELD.id)
    stack.undo()
    assert snapshot(stack.project) == before


def test_ungroup_keeps_the_content_of_subgroups() -> None:
    """Group G holds Sub (containing A) and B, with Sub -> B: only Sub is a source."""
    a, b, sub, pred = Operation("A"), Operation("B"), Operation("Sub"), Operation("P")
    project = Project("Frame")
    for operation in (pred, sub, a, b):
        project.add_operation(operation)
    stack = UndoStack(project)
    group_id = make_group(stack, sub.id, b.id)
    project.set_parent(a.id, sub.id)
    project.add_dependency(Dependency(sub.id, b.id))
    project.add_dependency(Dependency(pred.id, group_id))

    ungroup_operation(stack, group_id)

    assert project.dependencies == (
        Dependency(sub.id, b.id),
        Dependency(pred.id, sub.id),
    )
    assert project.parent_of(a.id) == sub.id


def test_ungroup_rejects_an_operation_without_children(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    with pytest.raises(GroupingError):
        ungroup_operation(stack, CUT.id)

    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_group_then_ungroup_restores_the_project(stack: UndoStack) -> None:
    before = snapshot(stack.project)

    group = group_operations(stack, [WELD.id, PAINT.id])
    ungroup_operation(stack, group.id)

    assert snapshot(stack.project) == before


def test_group_skips_operations_nested_in_grouped_ones(stack: UndoStack) -> None:
    inner = group_operations(stack, [CUT.id, WELD.id])

    outer = group_operations(stack, [inner.id, CUT.id, PAINT.id])

    project = stack.project
    assert project.children_of(outer.id) == (inner.id, PAINT.id)
    assert project.children_of(inner.id) == (CUT.id, WELD.id)


def test_can_group_operations(stack: UndoStack) -> None:
    project = stack.project
    group = group_operations(stack, [CUT.id, WELD.id])

    assert can_group_operations(project, [CUT.id, WELD.id])
    assert can_group_operations(project, [group.id, CUT.id, PAINT.id])
    assert not can_group_operations(project, [])
    assert not can_group_operations(project, [CUT.id, PAINT.id])
    assert not can_group_operations(project, [Operation("Unknown").id])


def test_can_ungroup_operation(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])

    assert can_ungroup_operation(stack.project, group.id)
    assert not can_ungroup_operation(stack.project, CUT.id)
    assert not can_ungroup_operation(stack.project, Operation("Unknown").id)


# Collapse


def test_collapse_group_places_its_node(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])
    before = snapshot(stack.project)

    set_group_collapsed(stack, group.id, True, Position(-20, -40))

    project = stack.project
    assert project.is_collapsed(group.id)
    assert project.positions[group.id] == Position(-20, -40)
    assert project.positions[CUT.id] == Position(0, 0)
    assert stack.undo_text == "Replier le groupe"
    stack.undo()
    assert snapshot(project) == before


def test_expand_group(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])
    set_group_collapsed(stack, group.id, True)
    before = snapshot(stack.project)

    set_group_collapsed(stack, group.id, False, Position(500, 500))

    assert not stack.project.is_collapsed(group.id)
    assert stack.project.positions[group.id] == Position(0, 0)
    assert stack.undo_text == "Déplier le groupe"
    stack.undo()
    assert snapshot(stack.project) == before


def test_collapse_in_current_state_records_nothing(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])
    stack.set_clean()

    set_group_collapsed(stack, group.id, False)

    assert stack.is_clean


def test_collapse_rejects_an_operation_without_children(stack: UndoStack) -> None:
    with pytest.raises(GroupingError):
        set_group_collapsed(stack, CUT.id, True)

    assert stack.is_clean


# Take out of a group


def test_ungroup_operations_lifts_them_after_their_group(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])
    before = snapshot(stack.project)

    ungroup_operations(stack, [CUT.id])

    project = stack.project
    assert project.parent_of(CUT.id) is None
    assert project.children_of(group.id) == (WELD.id,)
    assert list(project.operations) == [group.id, CUT.id, WELD.id, PAINT.id]
    assert project.dependencies == before.dependencies
    assert stack.undo_text == "Sortir du groupe"
    after = snapshot(project)
    stack.undo()
    assert snapshot(project) == before
    stack.redo()
    assert snapshot(project) == after


def test_ungroup_operations_keeps_their_order(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id, PAINT.id])

    ungroup_operations(stack, [PAINT.id, CUT.id])

    order = list(stack.project.operations)
    assert order == [group.id, CUT.id, PAINT.id, WELD.id]
    assert stack.project.children_of(group.id) == (WELD.id,)


def test_ungroup_every_child_keeps_the_group(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])

    ungroup_operations(stack, [CUT.id, WELD.id])

    project = stack.project
    assert group.id in project.operations
    assert not project.is_group(group.id)
    assert project.children_of(None) == (group.id, CUT.id, WELD.id, PAINT.id)


def test_ungroup_operations_go_to_the_parent_of_their_group(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id, PAINT.id])
    inner = group_operations(stack, [WELD.id, PAINT.id])

    ungroup_operations(stack, [PAINT.id])

    project = stack.project
    assert project.children_of(outer.id) == (CUT.id, inner.id, PAINT.id)
    assert project.children_of(inner.id) == (WELD.id,)


def test_ungroup_skips_operations_nested_in_selected_ones(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id, PAINT.id])
    inner = group_operations(stack, [WELD.id, PAINT.id])

    ungroup_operations(stack, [PAINT.id, inner.id])

    project = stack.project
    assert project.parent_of(inner.id) is None
    assert project.children_of(outer.id) == (CUT.id,)
    assert project.children_of(inner.id) == (WELD.id, PAINT.id)


def test_ungroup_operations_keeps_positions(stack: UndoStack) -> None:
    group_operations(stack, [CUT.id, WELD.id])
    positions = dict(stack.project.positions)

    ungroup_operations(stack, [CUT.id])

    assert stack.project.positions == positions


def test_ungroup_operations_rejects_invalid_selections(stack: UndoStack) -> None:
    group = group_operations(stack, [CUT.id, WELD.id])
    stack.set_clean()

    for selection in ([], [PAINT.id], [CUT.id, PAINT.id], [group.id]):
        assert not can_ungroup_operations(stack.project, selection)
        with pytest.raises(GroupingError):
            ungroup_operations(stack, selection)

    assert stack.is_clean
    assert can_ungroup_operations(stack.project, [CUT.id, WELD.id])
    assert not can_ungroup_operations(stack.project, [Operation("Unknown").id])


# Insert an operation on a dependency


def test_insert_operation_on_a_dependency(linked: UndoStack) -> None:
    stack = linked
    before = snapshot(stack.project)

    new = insert_operation(stack, Dependency(CUT.id, WELD.id), "New", Position(5, 6))

    project = stack.project
    assert project.get_operation(new.id).label == "New"
    assert project.get_operation(new.id).type_id == DEFAULT_OPERATION_TYPE_ID
    assert project.positions[new.id] == Position(5, 6)
    assert list(project.operations) == [CUT.id, new.id, WELD.id, PAINT.id]
    assert project.dependencies == (
        Dependency(WELD.id, PAINT.id),
        Dependency(CUT.id, new.id),
        Dependency(new.id, WELD.id),
    )
    assert stack.undo_text == "Insérer une opération"
    after = snapshot(project)
    stack.undo()
    assert snapshot(project) == before
    stack.redo()
    assert snapshot(project) == after


def test_insert_operation_on_a_main_link_keeps_the_row(linked: UndoStack) -> None:
    stack = linked
    set_main_link(stack, Dependency(CUT.id, WELD.id), True)

    new = insert_operation(stack, Dependency(CUT.id, WELD.id), "New", Position(0, 0))

    assert stack.project.main_links == {
        Dependency(CUT.id, new.id),
        Dependency(new.id, WELD.id),
    }
    stack.undo()
    assert stack.project.main_links == {Dependency(CUT.id, WELD.id)}


def test_set_main_link_records_nothing_when_unchanged(linked: UndoStack) -> None:
    stack = linked
    stack.set_clean()

    set_main_link(stack, Dependency(CUT.id, WELD.id), False)

    assert stack.is_clean


def test_insert_operation_in_a_group_stays_in_the_group(linked: UndoStack) -> None:
    stack = linked
    group = group_operations(stack, [CUT.id, WELD.id])

    new = insert_operation(stack, Dependency(CUT.id, WELD.id), "New", Position(0, 0))

    assert stack.project.parent_of(new.id) == group.id
    assert stack.project.children_of(group.id) == (CUT.id, new.id, WELD.id)


def test_insert_operation_on_an_unknown_dependency_is_refused(
    linked: UndoStack,
) -> None:
    with pytest.raises(UnknownDependencyError):
        insert_operation(linked, Dependency(PAINT.id, CUT.id), "New", Position(0, 0))
    assert linked.is_clean
