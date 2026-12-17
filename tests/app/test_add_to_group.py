"""Tests for adding operations to an existing group."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    AddToGroupRefusal,
    AddToGroupRefusedError,
    GroupingError,
    UndoStack,
    add_to_group,
    add_to_group_refusal,
    group_operations,
)
from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Position,
    Project,
    UnknownOperationError,
)
from tests.app.snapshot import snapshot

CUT, WELD, PAINT, DRILL = (
    Operation("Cut"),
    Operation("Weld"),
    Operation("Paint"),
    Operation("Drill"),
)


@pytest.fixture
def stack() -> UndoStack:
    """Cut, [Weld], Paint, Drill: the group holds Weld."""
    stack = UndoStack(Project("Frame"))
    for index, operation in enumerate((CUT, WELD, PAINT, DRILL)):
        stack.push(AddOperation(operation, Position(index * 100, 0)))
    stack.set_clean()
    return stack


@pytest.fixture
def group(stack: UndoStack) -> OperationId:
    group = group_operations(stack, [WELD.id]).id
    stack.set_clean()
    return group


def test_add_to_group(stack: UndoStack, group: OperationId) -> None:
    before = snapshot(stack.project)

    add_to_group(stack, [PAINT.id, CUT.id], group)

    project = stack.project
    assert project.children_of(group) == (WELD.id, CUT.id, PAINT.id)
    assert list(project.operations) == [group, WELD.id, CUT.id, PAINT.id, DRILL.id]
    assert project.positions[CUT.id] == Position(0, 0)
    assert stack.undo_text == "Ajouter au groupe"
    after = snapshot(project)
    stack.undo()
    assert snapshot(project) == before
    assert stack.is_clean
    stack.redo()
    assert snapshot(project) == after


def test_add_to_group_moves_nodes_in_the_same_entry(
    stack: UndoStack, group: OperationId
) -> None:
    before = snapshot(stack.project)

    add_to_group(
        stack,
        [CUT.id],
        group,
        {CUT.id: Position(110, 50), DRILL.id: Position(7, 8)},
    )

    project = stack.project
    assert project.parent_of(CUT.id) == group
    assert project.positions[CUT.id] == Position(110, 50)
    assert project.positions[DRILL.id] == Position(7, 8)
    stack.undo()
    assert snapshot(project) == before


def test_add_to_group_goes_after_its_last_descendant(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id]).id
    inner = group_operations(stack, [WELD.id]).id

    add_to_group(stack, [DRILL.id], outer)

    project = stack.project
    assert project.children_of(outer) == (CUT.id, inner, DRILL.id)
    order = list(project.operations)
    assert order.index(DRILL.id) == order.index(WELD.id) + 1


def test_add_a_group_with_its_content(stack: UndoStack, group: OperationId) -> None:
    other = group_operations(stack, [PAINT.id, DRILL.id]).id

    add_to_group(stack, [other, PAINT.id], group)

    project = stack.project
    assert project.children_of(group) == (WELD.id, other)
    assert project.children_of(other) == (PAINT.id, DRILL.id)


def test_add_to_a_collapsed_group(stack: UndoStack, group: OperationId) -> None:
    stack.project.set_collapsed(group, True)

    add_to_group(stack, [CUT.id], group, {CUT.id: Position(5, 5)})

    assert stack.project.parent_of(CUT.id) == group
    assert stack.project.positions[CUT.id] == Position(5, 5)


def test_add_to_group_leaves_its_content_in_place(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id]).id
    inner = group_operations(stack, [WELD.id]).id

    add_to_group(stack, [WELD.id, PAINT.id], outer)

    project = stack.project
    assert project.parent_of(WELD.id) == inner
    assert project.parent_of(PAINT.id) == outer


def test_add_to_group_takes_operations_out_of_their_group(
    stack: UndoStack, group: OperationId
) -> None:
    other = group_operations(stack, [PAINT.id, DRILL.id]).id

    add_to_group(stack, [PAINT.id], group)

    assert stack.project.parent_of(PAINT.id) == group
    assert stack.project.children_of(other) == (DRILL.id,)


def test_refusal_of_a_valid_addition(stack: UndoStack, group: OperationId) -> None:
    assert add_to_group_refusal(stack.project, [CUT.id, PAINT.id], group) is None


def test_adding_to_an_operation_without_children_makes_it_a_group(
    stack: UndoStack,
) -> None:
    stack.push(AddDependency(Dependency(PAINT.id, DRILL.id)))
    stack.set_clean()
    before = snapshot(stack.project)

    add_to_group(stack, [CUT.id], PAINT.id, {CUT.id: Position(200, 50)})

    project = stack.project
    assert project.is_group(PAINT.id)
    assert project.children_of(PAINT.id) == (CUT.id,)
    assert list(project.operations) == [WELD.id, PAINT.id, CUT.id, DRILL.id]
    assert project.operations[PAINT.id].label == "Paint"
    assert project.dependencies == (Dependency(PAINT.id, DRILL.id),)
    assert project.positions[CUT.id] == Position(200, 50)
    stack.undo()
    assert snapshot(stack.project) == before
    assert stack.is_clean


def test_refuses_linking_an_operation_to_its_future_parent(stack: UndoStack) -> None:
    stack.push(AddDependency(Dependency(CUT.id, PAINT.id)))

    refusal = add_to_group_refusal(stack.project, [CUT.id], PAINT.id)

    assert refusal is AddToGroupRefusal.DEPENDENCY


def test_refuses_operations_already_inside(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id]).id
    group_operations(stack, [WELD.id])

    for selection in ([CUT.id], [WELD.id], [CUT.id, WELD.id], []):
        refusal = add_to_group_refusal(stack.project, selection, outer)
        assert refusal is AddToGroupRefusal.ALREADY_INSIDE


def test_refuses_a_group_inside_itself(stack: UndoStack) -> None:
    outer = group_operations(stack, [CUT.id, WELD.id]).id
    inner = group_operations(stack, [WELD.id]).id
    project = stack.project

    assert add_to_group_refusal(project, [inner], inner) is AddToGroupRefusal.NESTED
    assert add_to_group_refusal(project, [outer], inner) is AddToGroupRefusal.NESTED


def test_refuses_a_dependency_with_a_new_ancestor(stack: UndoStack) -> None:
    outer = group_operations(stack, [WELD.id, PAINT.id]).id
    inner = group_operations(stack, [WELD.id]).id
    stack.push(AddDependency(Dependency(CUT.id, outer)))
    project = stack.project

    assert add_to_group_refusal(project, [CUT.id], outer) is (
        AddToGroupRefusal.DEPENDENCY
    )
    assert add_to_group_refusal(project, [CUT.id], inner) is (
        AddToGroupRefusal.DEPENDENCY
    )
    assert add_to_group_refusal(project, [DRILL.id], inner) is None


def test_refuses_an_operation_linked_to_the_group(
    stack: UndoStack, group: OperationId
) -> None:
    other = group_operations(stack, [PAINT.id]).id
    stack.push(AddDependency(Dependency(other, group)))

    assert add_to_group_refusal(stack.project, [other], group) is (
        AddToGroupRefusal.DEPENDENCY
    )


def test_links_with_former_siblings_are_lifted_to_the_group(
    stack: UndoStack, group: OperationId
) -> None:
    stack.push(AddDependency(Dependency(CUT.id, PAINT.id)))
    stack.push(AddDependency(Dependency(PAINT.id, DRILL.id)))
    stack.set_clean()
    before = snapshot(stack.project)

    add_to_group(stack, [PAINT.id], group)

    assert stack.project.dependencies == (
        Dependency(CUT.id, group),
        Dependency(group, DRILL.id),
    )
    assert stack.undo_text == "Ajouter au groupe"
    stack.undo()
    assert snapshot(stack.project) == before


def test_lifted_links_are_not_duplicated(stack: UndoStack, group: OperationId) -> None:
    stack.push(AddDependency(Dependency(CUT.id, group)))
    stack.push(AddDependency(Dependency(CUT.id, PAINT.id)))

    add_to_group(stack, [PAINT.id], group)

    assert stack.project.dependencies == (Dependency(CUT.id, group),)


def test_refuses_links_lifted_into_a_cycle(
    stack: UndoStack, group: OperationId
) -> None:
    stack.push(AddDependency(Dependency(CUT.id, PAINT.id)))
    stack.push(AddDependency(Dependency(PAINT.id, DRILL.id)))
    stack.set_clean()

    assert add_to_group_refusal(stack.project, [CUT.id, DRILL.id], group) is (
        AddToGroupRefusal.CYCLE
    )
    with pytest.raises(AddToGroupRefusedError):
        add_to_group(stack, [CUT.id, DRILL.id], group)
    assert stack.is_clean


def test_refusal_rejects_unknown_operations(
    stack: UndoStack, group: OperationId
) -> None:
    unknown = Operation("Unknown").id

    with pytest.raises(UnknownOperationError):
        add_to_group_refusal(stack.project, [unknown], group)
    with pytest.raises(UnknownOperationError):
        add_to_group_refusal(stack.project, [CUT.id], unknown)


def test_add_to_group_raises_when_refused(stack: UndoStack, group: OperationId) -> None:
    stack.push(AddDependency(Dependency(CUT.id, group)))
    stack.set_clean()

    with pytest.raises(AddToGroupRefusedError) as error:
        add_to_group(stack, [CUT.id], group, {CUT.id: Position(1, 1)})

    assert error.value.reason is AddToGroupRefusal.DEPENDENCY
    assert isinstance(error.value, GroupingError)
    assert stack.is_clean
    assert stack.project.positions[CUT.id] == Position(0, 0)
