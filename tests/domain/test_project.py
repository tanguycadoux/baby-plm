"""Tests for the project aggregate."""

from dataclasses import replace

import pytest

from baby_plm.domain import (
    Dependency,
    DuplicateDependencyError,
    DuplicateOperationError,
    Operation,
    Position,
    Project,
    SelfDependencyError,
    UnknownDependencyError,
    UnknownOperationError,
    new_operation_id,
)


@pytest.fixture
def project() -> Project:
    return Project("Frame")


def add(project: Project, label: str, position: Position | None = None) -> Operation:
    operation = Operation(label)
    project.add_operation(operation, position)
    return operation


# Operations


def test_new_project_is_empty(project: Project) -> None:
    assert project.operations == {}
    assert project.dependencies == ()
    assert project.positions == {}


def test_add_operation_keeps_insertion_order(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")

    assert list(project.operations.values()) == [cut, weld]


def test_add_operation_with_position(project: Project) -> None:
    cut = add(project, "Cut", Position(10, 20))

    assert project.positions[cut.id] == Position(10, 20)


def test_add_operation_twice_is_rejected(project: Project) -> None:
    cut = add(project, "Cut")

    with pytest.raises(DuplicateOperationError):
        project.add_operation(cut)


def test_operations_view_is_read_only(project: Project) -> None:
    with pytest.raises(TypeError):
        project.operations[new_operation_id()] = Operation("Cut")  # type: ignore[index]


def test_get_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        project.get_operation(new_operation_id())


def test_update_operation_returns_previous_value(project: Project) -> None:
    cut = add(project, "Cut")
    edited = replace(cut, label="Laser cut")

    previous = project.update_operation(edited)

    assert previous == cut
    assert project.get_operation(cut.id) == edited


def test_update_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        project.update_operation(Operation("Cut"))


def test_remove_operation_removes_its_dependencies_and_position(
    project: Project,
) -> None:
    cut = add(project, "Cut", Position(0, 0))
    weld = add(project, "Weld")
    paint = add(project, "Paint")
    project.add_dependency(Dependency(cut.id, weld.id))
    project.add_dependency(Dependency(weld.id, paint.id))

    removed = project.remove_operation(weld.id)

    assert weld.id not in project.operations
    assert project.dependencies == ()
    assert removed.operation == weld
    assert set(removed.dependencies) == {
        Dependency(cut.id, weld.id),
        Dependency(weld.id, paint.id),
    }
    assert removed.position is None
    assert project.positions == {cut.id: Position(0, 0)}


def test_restore_operation_undoes_removal(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld", Position(5, 5))
    project.add_dependency(Dependency(cut.id, weld.id))

    project.restore_operation(project.remove_operation(weld.id))

    assert project.get_operation(weld.id) == weld
    assert project.dependencies == (Dependency(cut.id, weld.id),)
    assert project.positions[weld.id] == Position(5, 5)


def test_remove_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        project.remove_operation(new_operation_id())


# Dependencies


def test_add_dependency(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")

    project.add_dependency(Dependency(cut.id, weld.id))

    assert project.dependencies == (Dependency(cut.id, weld.id),)
    assert project.predecessors(weld.id) == (cut.id,)
    assert project.successors(cut.id) == (weld.id,)
    assert project.predecessors(cut.id) == ()


def test_dependency_on_unknown_operation_is_rejected(project: Project) -> None:
    cut = add(project, "Cut")

    with pytest.raises(UnknownOperationError):
        project.add_dependency(Dependency(cut.id, new_operation_id()))
    with pytest.raises(UnknownOperationError):
        project.add_dependency(Dependency(new_operation_id(), cut.id))


def test_self_dependency_is_rejected(project: Project) -> None:
    cut = add(project, "Cut")

    with pytest.raises(SelfDependencyError):
        project.add_dependency(Dependency(cut.id, cut.id))


def test_duplicate_dependency_is_rejected(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")
    project.add_dependency(Dependency(cut.id, weld.id))

    with pytest.raises(DuplicateDependencyError):
        project.add_dependency(Dependency(cut.id, weld.id))


def test_remove_dependency(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")
    project.add_dependency(Dependency(cut.id, weld.id))

    project.remove_dependency(Dependency(cut.id, weld.id))

    assert project.dependencies == ()


def test_main_link_replaces_those_sharing_an_end(project: Project) -> None:
    a, b, c, d = (add(project, x) for x in "ABCD")
    links = [Dependency(a.id, b.id), Dependency(c.id, b.id), Dependency(a.id, d.id)]
    for link in links:
        project.add_dependency(link)
    project.set_main_link(links[1], True)
    project.set_main_link(links[2], True)

    replaced = project.set_main_link(links[0], True)

    assert replaced == (links[1], links[2])
    assert project.main_links == {links[0]}
    assert project.set_main_link(links[0], False) == ()
    assert project.main_links == frozenset()


def test_removing_a_dependency_drops_its_main_link(project: Project) -> None:
    a, b = add(project, "A"), add(project, "B")
    link = Dependency(a.id, b.id)
    project.add_dependency(link)
    project.set_main_link(link, True)

    project.remove_dependency(link)
    project.add_dependency(link)

    assert not project.is_main_link(link)


def test_restoring_an_operation_restores_its_main_links(project: Project) -> None:
    a, b = add(project, "A"), add(project, "B")
    link = Dependency(a.id, b.id)
    project.add_dependency(link)
    project.set_main_link(link, True)

    removed = project.remove_operation(b.id)
    assert project.main_links == frozenset()
    project.restore_operation(removed)

    assert project.is_main_link(link)


def test_main_link_of_unknown_dependency_is_rejected(project: Project) -> None:
    a, b = add(project, "A"), add(project, "B")

    with pytest.raises(UnknownDependencyError):
        project.set_main_link(Dependency(a.id, b.id), True)


def test_remove_unknown_dependency_is_rejected(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")

    with pytest.raises(UnknownDependencyError):
        project.remove_dependency(Dependency(cut.id, weld.id))


# Layout


def test_move_operation_returns_previous_position(project: Project) -> None:
    cut = add(project, "Cut")

    assert project.move_operation(cut.id, Position(1, 2)) is None
    assert project.move_operation(cut.id, Position(3, 4)) == Position(1, 2)
    assert project.positions[cut.id] == Position(3, 4)


def test_move_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        project.move_operation(new_operation_id(), Position(0, 0))


# Exact restoration (undo support)


def test_restore_operation_keeps_insertion_order(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")
    paint = add(project, "Paint")
    deps = [
        Dependency(cut.id, paint.id),
        Dependency(cut.id, weld.id),
        Dependency(weld.id, paint.id),
    ]
    for dependency in deps:
        project.add_dependency(dependency)

    project.restore_operation(project.remove_operation(weld.id))

    assert list(project.operations) == [cut.id, weld.id, paint.id]
    assert project.dependencies == tuple(deps)


def test_add_operation_at_index(project: Project) -> None:
    cut = add(project, "Cut")
    paint = add(project, "Paint")
    weld = Operation("Weld")

    project.add_operation(weld, index=1)

    assert list(project.operations) == [cut.id, weld.id, paint.id]


def test_reorder_operation(project: Project) -> None:
    cut, weld, paint = add(project, "Cut"), add(project, "Weld"), add(project, "Paint")

    previous = project.reorder_operation(cut.id, 2)

    assert previous == 0
    assert list(project.operations) == [weld.id, paint.id, cut.id]
    project.reorder_operation(cut.id, previous)
    assert list(project.operations) == [cut.id, weld.id, paint.id]


def test_reorder_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        project.reorder_operation(Operation("X").id, 0)


def test_remove_dependency_returns_its_index(project: Project) -> None:
    cut = add(project, "Cut")
    weld = add(project, "Weld")
    paint = add(project, "Paint")
    first, second = Dependency(cut.id, weld.id), Dependency(weld.id, paint.id)
    project.add_dependency(first)
    project.add_dependency(second)

    index = project.remove_dependency(first)
    project.add_dependency(first, index)

    assert index == 0
    assert project.dependencies == (first, second)


def test_clear_position(project: Project) -> None:
    cut = add(project, "Cut", Position(1, 2))

    assert project.clear_position(cut.id) == Position(1, 2)
    assert project.clear_position(cut.id) is None
    assert project.positions == {}
    assert list(project.operations) == [cut.id]


def test_clear_position_of_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        project.clear_position(new_operation_id())
