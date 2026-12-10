"""Tests for lifting dependencies to the level where their ends are siblings."""

from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Project,
    lift_dependencies,
    lift_link,
    lift_links,
)


def add(project: Project, label: str, parent: OperationId | None = None) -> OperationId:
    operation = Operation(label)
    project.add_operation(operation, parent=parent)
    return operation.id


PARENTS = {"a1": "a", "a2": "a", "b1": "b", "b2": "b", "b11": "b1"}


def parent_of(node: str) -> str | None:
    return PARENTS.get(node)


def test_siblings_are_kept() -> None:
    assert lift_link("a", "b", parent_of) == ("a", "b")
    assert lift_link("a1", "a2", parent_of) == ("a1", "a2")


def test_nested_end_is_lifted_to_its_group() -> None:
    assert lift_link("x", "a1", parent_of) == ("x", "a")
    assert lift_link("b11", "x", parent_of) == ("b", "x")


def test_both_ends_are_lifted_below_their_common_ancestor() -> None:
    assert lift_link("a1", "b11", parent_of) == ("a", "b")
    assert lift_link("b11", "b2", parent_of) == ("b1", "b2")


def test_link_with_an_ancestor_cannot_be_lifted() -> None:
    assert lift_link("b", "b11", parent_of) is None
    assert lift_link("b11", "b1", parent_of) is None
    assert lift_link("a", "a", parent_of) is None


def test_lifted_links_have_no_duplicates() -> None:
    links = [("a1", "b1"), ("x", "a"), ("a2", "b11"), ("x", "a2"), ("b", "b1")]

    assert lift_links(links, parent_of) == [("a", "b"), ("x", "a")]


def test_crossed_links_between_subgroups_become_a_cycle() -> None:
    links = [("a1", "b1"), ("b2", "a2")]

    assert lift_links(links, parent_of) == [("a", "b"), ("b", "a")]


def test_loop_in_the_hierarchy_stops_the_walk() -> None:
    loop = {"p": "q", "q": "p"}

    assert lift_link("p", "x", loop.get) == ("q", "x")


def test_lift_dependencies_follows_the_project_hierarchy() -> None:
    project = Project("Frame")
    group = add(project, "Group")
    cut = add(project, "Cut", group)
    paint = add(project, "Paint")

    lifted = lift_dependencies(
        project, [Dependency(cut, paint), Dependency(group, paint)]
    )

    assert lifted == [Dependency(group, paint)]
