"""Tests for groups: operations nested in other operations."""

from dataclasses import replace

import pytest

from baby_plm.domain import (
    Dependency,
    DurationMode,
    HierarchyCycleError,
    NonSiblingDependencyError,
    Operation,
    OperationId,
    Position,
    Project,
    UnknownOperationError,
    new_operation_id,
)


@pytest.fixture
def project() -> Project:
    return Project("Frame")


def add(
    project: Project,
    label: str,
    parent: OperationId | None = None,
    position: Position | None = None,
) -> OperationId:
    operation = Operation(label)
    project.add_operation(operation, position, parent=parent)
    return operation.id


def state(project: Project) -> tuple[object, ...]:
    """Order-sensitive content of the project."""
    return (
        tuple(project.operations.items()),
        project.dependencies,
        dict(project.positions),
        {o: project.parent_of(o) for o in project.operations},
        project.collapsed_groups,
    )


# Duration mode


def test_duration_is_manual_by_default() -> None:
    assert Operation("Cut").duration_mode is DurationMode.MANUAL


def test_duration_mode_can_be_computed() -> None:
    operation = replace(Operation("Frame"), duration_mode=DurationMode.COMPUTED)

    assert operation.duration_mode is DurationMode.COMPUTED


# Structure


def test_operations_are_added_at_top_level(project: Project) -> None:
    cut = add(project, "Cut")

    assert project.parent_of(cut) is None
    assert not project.is_group(cut)
    assert project.children_of(None) == (cut,)


def test_add_operation_in_group(project: Project) -> None:
    frame = add(project, "Frame")
    cut = add(project, "Cut", frame)
    weld = add(project, "Weld", frame)

    assert project.parent_of(cut) == frame
    assert project.is_group(frame)
    assert project.children_of(frame) == (cut, weld)
    assert project.children_of(None) == (frame,)


def test_add_operation_in_unknown_group_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        add(project, "Cut", new_operation_id())

    assert project.operations == {}


def test_ancestors_are_listed_nearest_first(project: Project) -> None:
    root = add(project, "Root")
    middle = add(project, "Middle", root)
    leaf = add(project, "Leaf", middle)

    assert project.ancestors_of(leaf) == (middle, root)
    assert project.ancestors_of(root) == ()


def test_descendants_are_listed_in_insertion_order(project: Project) -> None:
    early = add(project, "Early")
    root = add(project, "Root")
    middle = add(project, "Middle", root)
    leaf = add(project, "Leaf", middle)
    project.set_parent(early, middle)

    assert project.descendants_of(root) == (early, middle, leaf)
    assert project.descendants_of(leaf) == ()


def test_children_follow_insertion_order(project: Project) -> None:
    first = add(project, "First")
    group = add(project, "Group")
    second = add(project, "Second", group)
    project.set_parent(first, group)

    assert project.children_of(group) == (first, second)


def test_set_parent_returns_previous_parent(project: Project) -> None:
    group = add(project, "Group")
    other = add(project, "Other")
    cut = add(project, "Cut", group)

    assert project.set_parent(cut, other) == group
    assert project.set_parent(cut, None) == other
    assert project.parent_of(cut) is None
    assert not project.is_group(group)


def test_update_operation_keeps_the_hierarchy(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut", group)

    project.update_operation(replace(project.get_operation(cut), label="Laser cut"))

    assert project.parent_of(cut) == group


def test_unknown_operations_are_rejected(project: Project) -> None:
    unknown = new_operation_id()
    cut = add(project, "Cut")

    for query in (
        project.parent_of,
        project.children_of,
        project.ancestors_of,
        project.descendants_of,
        project.is_group,
    ):
        with pytest.raises(UnknownOperationError):
            query(unknown)
    with pytest.raises(UnknownOperationError):
        project.set_parent(unknown, None)
    with pytest.raises(UnknownOperationError):
        project.set_parent(cut, unknown)


# Membership cycles


def test_operation_cannot_be_its_own_parent(project: Project) -> None:
    cut = add(project, "Cut")

    with pytest.raises(HierarchyCycleError):
        project.set_parent(cut, cut)


def test_group_cannot_be_nested_in_a_descendant(project: Project) -> None:
    root = add(project, "Root")
    middle = add(project, "Middle", root)
    leaf = add(project, "Leaf", middle)
    before = state(project)

    with pytest.raises(HierarchyCycleError):
        project.set_parent(root, leaf)
    assert state(project) == before


# Dependencies across levels


def test_dependency_between_siblings_is_allowed(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut", group)
    weld = add(project, "Weld", group)
    paint = add(project, "Paint")

    project.add_dependency(Dependency(cut, weld))
    project.add_dependency(Dependency(group, paint))

    assert project.successors(cut) == (weld,)
    assert project.successors(group) == (paint,)


def test_dependency_between_levels_is_rejected(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut", group)
    other = add(project, "Other")
    paint = add(project, "Paint", other)

    for dependency in (
        Dependency(cut, other),
        Dependency(other, cut),
        Dependency(cut, paint),
    ):
        with pytest.raises(NonSiblingDependencyError):
            project.add_dependency(dependency)
    assert project.dependencies == ()


def test_dependency_between_group_and_descendant_is_rejected(
    project: Project,
) -> None:
    root = add(project, "Root")
    middle = add(project, "Middle", root)
    leaf = add(project, "Leaf", middle)

    for dependency in (Dependency(root, leaf), Dependency(leaf, root)):
        with pytest.raises(NonSiblingDependencyError):
            project.add_dependency(dependency)
    assert project.dependencies == ()


def test_nesting_under_a_linked_operation_is_rejected(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut")
    project.add_dependency(Dependency(cut, group))

    with pytest.raises(NonSiblingDependencyError):
        project.set_parent(cut, group)
    assert project.parent_of(cut) is None


def test_leaving_a_linked_sibling_is_rejected(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut", group)
    weld = add(project, "Weld", group)
    project.add_dependency(Dependency(cut, weld))

    with pytest.raises(NonSiblingDependencyError):
        project.set_parent(weld, None)
    assert project.parent_of(weld) == group


def test_linked_siblings_move_together(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut")
    weld = add(project, "Weld")
    project.add_dependency(Dependency(cut, weld))

    previous = project.set_parents({cut: group, weld: group})

    assert previous == {cut: None, weld: None}
    assert project.children_of(group) == (cut, weld)


def test_set_parents_changes_nothing_on_error(project: Project) -> None:
    group = add(project, "Group")
    cut = add(project, "Cut")
    weld = add(project, "Weld")
    paint = add(project, "Paint")
    project.add_dependency(Dependency(weld, paint))

    with pytest.raises(NonSiblingDependencyError):
        project.set_parents({cut: group, weld: group})
    assert project.children_of(group) == ()


def test_set_parents_rejects_a_hierarchy_cycle(project: Project) -> None:
    first = add(project, "First")
    second = add(project, "Second")

    with pytest.raises(HierarchyCycleError):
        project.set_parents({first: second, second: first})
    assert project.parent_of(first) is None
    assert project.parent_of(second) is None


# Collapsed state


def test_groups_are_expanded_by_default(project: Project) -> None:
    group = add(project, "Group")
    add(project, "Child", group)

    assert not project.is_collapsed(group)
    assert project.collapsed_groups == frozenset()


def test_set_collapsed_returns_previous_state(project: Project) -> None:
    group = add(project, "Group")

    assert project.set_collapsed(group, True) is False
    assert project.set_collapsed(group, True) is True
    assert project.collapsed_groups == {group}
    assert project.set_collapsed(group, False) is True
    assert not project.is_collapsed(group)


def test_collapsed_state_needs_a_known_operation(project: Project) -> None:
    unknown = new_operation_id()

    with pytest.raises(UnknownOperationError):
        project.set_collapsed(unknown, True)
    with pytest.raises(UnknownOperationError):
        project.is_collapsed(unknown)


def test_collapsed_state_survives_losing_children(project: Project) -> None:
    group = add(project, "Group")
    child = add(project, "Child", group)
    project.set_collapsed(group, True)

    project.set_parent(child, None)

    assert project.is_collapsed(group)


# Removal and exact restoration


@pytest.fixture
def nested(project: Project) -> dict[str, OperationId]:
    """Interleaved operations: a group, its content and outside operations.

    ``early`` is added before its group and moved in afterwards.
    """
    ids: dict[str, OperationId] = {}
    ids["before"] = add(project, "Before", position=Position(0, 0))
    ids["early"] = add(project, "Early", position=Position(1, 1))
    ids["group"] = add(project, "Group", position=Position(2, 2))
    ids["outside"] = add(project, "Outside")
    ids["inner"] = add(project, "Inner", ids["group"])
    ids["leaf"] = add(project, "Leaf", ids["inner"], Position(3, 3))
    project.set_parent(ids["early"], ids["inner"])
    project.set_collapsed(ids["group"], True)
    project.set_collapsed(ids["inner"], True)
    for upstream, downstream in (
        ("before", "group"),
        ("before", "outside"),
        ("early", "leaf"),
        ("group", "outside"),
        ("outside", "before"),
    ):
        project.add_dependency(Dependency(ids[upstream], ids[downstream]))
    return ids


def test_remove_group_removes_its_subtree(
    project: Project, nested: dict[str, OperationId]
) -> None:
    removed = project.remove_operation(nested["group"])

    assert list(project.operations) == [nested["before"], nested["outside"]]
    assert project.dependencies == (
        Dependency(nested["before"], nested["outside"]),
        Dependency(nested["outside"], nested["before"]),
    )
    assert project.positions == {nested["before"]: Position(0, 0)}
    assert project.collapsed_groups == frozenset()
    assert removed.collapsed
    assert [n.operation.id for n in removed.descendants] == [
        nested["early"],
        nested["inner"],
        nested["leaf"],
    ]
    assert removed.dependency_indices == (0, 2, 3)


def test_restore_group_is_exact(
    project: Project, nested: dict[str, OperationId]
) -> None:
    before = state(project)

    project.restore_operation(project.remove_operation(nested["group"]))

    assert state(project) == before


def test_restore_nested_group_is_exact(
    project: Project, nested: dict[str, OperationId]
) -> None:
    before = state(project)

    removed = project.remove_operation(nested["inner"])
    assert project.children_of(nested["group"]) == ()
    project.restore_operation(removed)

    assert state(project) == before


def test_restore_needs_the_parent(
    project: Project, nested: dict[str, OperationId]
) -> None:
    removed_inner = project.remove_operation(nested["inner"])
    project.remove_operation(nested["group"])

    with pytest.raises(UnknownOperationError):
        project.restore_operation(removed_inner)
    assert nested["inner"] not in project.operations
