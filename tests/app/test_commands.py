"""Tests for the concrete commands: each redo/undo round trip is exact."""

from dataclasses import replace
from datetime import timedelta

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Command,
    MacroCommand,
    MoveOperation,
    RemoveDependency,
    RemoveOperation,
    ReorderOperation,
    SetCollapsed,
    SetMainLink,
    SetParent,
    SetParents,
    UpdateOperation,
)
from baby_plm.domain import (
    Dependency,
    DomainError,
    DuplicateDependencyError,
    DuplicateOperationError,
    HierarchyCycleError,
    Operation,
    Position,
    Project,
    SelfDependencyError,
    UnknownDependencyError,
    UnknownOperationError,
    new_operation_id,
)
from tests.app.snapshot import snapshot

CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")


@pytest.fixture
def project() -> Project:
    """Cut -> Weld -> Paint, Paint has no position."""
    project = Project("Frame")
    project.add_operation(CUT, Position(0, 0))
    project.add_operation(WELD, Position(100, 0))
    project.add_operation(PAINT)
    project.add_dependency(Dependency(CUT.id, WELD.id))
    project.add_dependency(Dependency(WELD.id, PAINT.id))
    return project


def assert_round_trip(project: Project, command: Command) -> None:
    """Redo, undo, redo again: each step reaches the expected state."""
    before = snapshot(project)
    command.redo(project)
    after = snapshot(project)
    assert after != before

    command.undo(project)
    assert snapshot(project) == before

    command.redo(project)
    assert snapshot(project) == after

    command.undo(project)
    assert snapshot(project) == before


def assert_rejected(
    project: Project, command: Command, error: type[DomainError]
) -> None:
    before = snapshot(project)
    with pytest.raises(error):
        command.redo(project)
    assert snapshot(project) == before


# Round trips


def test_add_operation(project: Project) -> None:
    drill = Operation("Drill")
    command = AddOperation(drill)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.operations[drill.id] == drill
    assert drill.id not in project.positions


def test_add_operation_with_position(project: Project) -> None:
    drill = Operation("Drill")
    command = AddOperation(drill, Position(5, 6))

    assert_round_trip(project, command)
    command.redo(project)
    assert project.positions[drill.id] == Position(5, 6)


def test_remove_operation_restores_dependencies_and_position(
    project: Project,
) -> None:
    command = RemoveOperation(WELD.id)

    assert_round_trip(project, command)
    command.redo(project)
    assert WELD.id not in project.operations
    assert project.dependencies == ()
    assert WELD.id not in project.positions


def test_update_operation(project: Project) -> None:
    edited = replace(CUT, label="Laser cut", estimated_duration=timedelta(hours=2))
    command = UpdateOperation(edited)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.operations[CUT.id] == edited


def test_move_operation(project: Project) -> None:
    command = MoveOperation(CUT.id, Position(50, 50))

    assert_round_trip(project, command)
    command.redo(project)
    assert project.positions[CUT.id] == Position(50, 50)


def test_move_operation_without_previous_position(project: Project) -> None:
    command = MoveOperation(PAINT.id, Position(200, 0))

    assert_round_trip(project, command)
    command.redo(project)
    assert project.positions[PAINT.id] == Position(200, 0)


def test_add_dependency(project: Project) -> None:
    dependency = Dependency(CUT.id, PAINT.id)
    command = AddDependency(dependency)

    assert_round_trip(project, command)
    command.redo(project)
    assert dependency in project.dependencies


def test_remove_dependency(project: Project) -> None:
    dependency = Dependency(CUT.id, WELD.id)
    command = RemoveDependency(dependency)

    assert_round_trip(project, command)
    command.redo(project)
    assert dependency not in project.dependencies


def test_reorder_operation(project: Project) -> None:
    command = ReorderOperation(CUT.id, 2)

    assert_round_trip(project, command)
    command.redo(project)
    assert list(project.operations) == [WELD.id, PAINT.id, CUT.id]


def test_set_collapsed(project: Project) -> None:
    command = SetCollapsed(CUT.id, True)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.is_collapsed(CUT.id)

    expand = SetCollapsed(CUT.id, False)
    assert_round_trip(project, expand)


def test_set_main_link(project: Project) -> None:
    command = SetMainLink(Dependency(CUT.id, WELD.id), True)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.main_links == {Dependency(CUT.id, WELD.id)}
    assert_round_trip(project, SetMainLink(Dependency(CUT.id, WELD.id), False))


def test_set_main_link_restores_the_link_it_replaced(project: Project) -> None:
    drill = Operation("Drill")
    project.add_operation(drill)
    project.add_dependency(Dependency(drill.id, WELD.id))
    project.set_main_link(Dependency(CUT.id, WELD.id), True)

    assert_round_trip(project, SetMainLink(Dependency(drill.id, WELD.id), True))


def test_remove_dependency_restores_its_main_link(project: Project) -> None:
    project.set_main_link(Dependency(CUT.id, WELD.id), True)

    assert_round_trip(project, RemoveDependency(Dependency(CUT.id, WELD.id)))


def test_remove_operation_restores_its_main_links(project: Project) -> None:
    project.set_main_link(Dependency(CUT.id, WELD.id), True)
    project.set_main_link(Dependency(WELD.id, PAINT.id), True)

    assert_round_trip(project, RemoveOperation(WELD.id))


def test_macro_command_round_trip(project: Project) -> None:
    drill = Operation("Drill")
    command = MacroCommand(
        "Insérer",
        [AddOperation(drill), AddDependency(Dependency(drill.id, CUT.id))],
    )

    assert_round_trip(project, command)
    assert command.text == "Insérer"
    assert len(command.children) == 2


# Failing commands leave the project unchanged


def test_failing_commands_leave_project_unchanged(project: Project) -> None:
    unknown = new_operation_id()

    assert_rejected(project, AddOperation(CUT), DuplicateOperationError)
    assert_rejected(project, RemoveOperation(unknown), UnknownOperationError)
    assert_rejected(project, UpdateOperation(Operation("X")), UnknownOperationError)
    assert_rejected(
        project, MoveOperation(unknown, Position(0, 0)), UnknownOperationError
    )
    assert_rejected(
        project, AddDependency(Dependency(CUT.id, WELD.id)), DuplicateDependencyError
    )
    assert_rejected(
        project, AddDependency(Dependency(CUT.id, CUT.id)), SelfDependencyError
    )
    assert_rejected(
        project, RemoveDependency(Dependency(CUT.id, PAINT.id)), UnknownDependencyError
    )
    assert_rejected(project, SetParent(CUT.id, CUT.id), HierarchyCycleError)
    assert_rejected(project, SetParent(unknown, None), UnknownOperationError)
    assert_rejected(project, SetCollapsed(unknown, True), UnknownOperationError)


# Merging


def test_moves_of_same_operation_merge(project: Project) -> None:
    before = snapshot(project)
    first = MoveOperation(CUT.id, Position(10, 10))
    second = MoveOperation(CUT.id, Position(20, 20))
    first.redo(project)
    second.redo(project)

    assert first.merge_with(second)
    first.undo(project)
    assert snapshot(project) == before
    first.redo(project)
    assert project.positions[CUT.id] == Position(20, 20)


def test_moves_of_different_operations_do_not_merge() -> None:
    first = MoveOperation(CUT.id, Position(10, 10))

    assert not first.merge_with(MoveOperation(WELD.id, Position(20, 20)))
    assert not first.merge_with(RemoveOperation(CUT.id))


def test_other_commands_do_not_merge() -> None:
    command = AddDependency(Dependency(CUT.id, WELD.id))

    assert not command.merge_with(AddDependency(Dependency(WELD.id, PAINT.id)))


# Texts


@pytest.mark.parametrize(
    ("command", "text"),
    [
        (AddOperation(Operation("X")), "Ajouter l'opération"),
        (RemoveOperation(CUT.id), "Supprimer l'opération"),
        (UpdateOperation(CUT), "Modifier l'opération"),
        (MoveOperation(CUT.id, Position(0, 0)), "Déplacer l'opération"),
        (AddDependency(Dependency(CUT.id, WELD.id)), "Relier les opérations"),
        (RemoveDependency(Dependency(CUT.id, WELD.id)), "Délier les opérations"),
        (SetParent(CUT.id, None), "Changer le groupe de l'opération"),
        (ReorderOperation(CUT.id, 0), "Réordonner l'opération"),
        (SetCollapsed(CUT.id, True), "Replier le groupe"),
        (SetCollapsed(CUT.id, False), "Déplier le groupe"),
    ],
)
def test_texts(command: Command, text: str) -> None:
    assert command.text == text


# Groups


def test_remove_nested_group_restores_the_subtree(project: Project) -> None:
    """Frame contains Bend (moved in) and Sub, which contains Drill."""
    bend, frame = Operation("Bend"), Operation("Frame")
    sub, drill = Operation("Sub"), Operation("Drill")
    project.add_operation(bend, index=1)
    project.add_operation(frame, Position(0, 100))
    project.add_operation(sub, parent=frame.id)
    project.add_operation(drill, Position(50, 100), parent=sub.id)
    project.set_parent(bend.id, frame.id)
    project.add_dependency(Dependency(sub.id, bend.id))
    project.add_dependency(Dependency(frame.id, PAINT.id))
    project.add_dependency(Dependency(CUT.id, frame.id))
    command = RemoveOperation(frame.id)

    assert_round_trip(project, command)
    command.redo(project)
    assert list(project.operations) == [CUT.id, WELD.id, PAINT.id]
    assert project.dependencies == (
        Dependency(CUT.id, WELD.id),
        Dependency(WELD.id, PAINT.id),
    )


def test_add_operation_at_index_in_a_group(project: Project) -> None:
    drill = Operation("Drill")
    command = AddOperation(drill, Position(1, 2), index=1, parent=CUT.id)

    assert_round_trip(project, command)
    command.redo(project)
    assert list(project.operations) == [CUT.id, drill.id, WELD.id, PAINT.id]
    assert project.parent_of(drill.id) == CUT.id


def test_set_parent(project: Project) -> None:
    frame, drill = Operation("Frame"), Operation("Drill")
    project.add_operation(frame)
    project.add_operation(drill)
    command = SetParent(drill.id, frame.id)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.parent_of(drill.id) == frame.id


def test_set_parent_to_top_level(project: Project) -> None:
    frame, drill = Operation("Frame"), Operation("Drill")
    project.add_operation(frame)
    project.add_operation(drill, parent=frame.id)
    command = SetParent(drill.id, None)

    assert_round_trip(project, command)
    command.redo(project)
    assert project.parent_of(drill.id) is None


def test_set_parents_moves_linked_siblings_together(project: Project) -> None:
    frame = Operation("Frame")
    project.add_operation(frame)
    command = SetParents(dict.fromkeys((CUT.id, WELD.id, PAINT.id), frame.id))

    assert_round_trip(project, command)
    command.redo(project)
    assert project.children_of(frame.id) == (CUT.id, WELD.id, PAINT.id)
