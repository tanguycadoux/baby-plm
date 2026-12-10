"""Tests for the routing graph validation."""

import pytest

from baby_plm.domain import (
    CycleWarning,
    Dependency,
    IsolatedOperationWarning,
    Operation,
    OperationId,
    Project,
    UnknownOperationError,
    find_cycles,
    find_isolated_operations,
    new_operation_id,
    validate,
    would_create_cycle,
)


def make_project(count: int) -> tuple[Project, list[OperationId]]:
    """Return a project with ``count`` operations and their ids, in order."""
    project = Project("Frame")
    ids: list[OperationId] = []
    for index in range(count):
        operation = Operation(f"Op {index}")
        project.add_operation(operation)
        ids.append(operation.id)
    return project, ids


def link(project: Project, *edges: tuple[OperationId, OperationId]) -> None:
    for upstream, downstream in edges:
        project.add_dependency(Dependency(upstream, downstream))


# Empty and trivial projects


def test_empty_project_is_valid() -> None:
    project, _ = make_project(0)

    assert find_cycles(project) == []
    assert find_isolated_operations(project) == []
    assert validate(project) == []


def test_single_operation_is_not_isolated() -> None:
    project, _ = make_project(1)

    assert find_isolated_operations(project) == []
    assert validate(project) == []


# Acyclic graphs


def test_chain_is_valid() -> None:
    project, (a, b, c) = make_project(3)
    link(project, (a, b), (b, c))

    assert validate(project) == []


def test_diamond_is_valid() -> None:
    project, (a, b, c, d) = make_project(4)
    link(project, (a, b), (a, c), (b, d), (c, d))

    assert find_cycles(project) == []
    assert validate(project) == []


# Cycles


def test_two_operation_cycle() -> None:
    project, (a, b) = make_project(2)
    link(project, (a, b), (b, a))

    assert find_cycles(project) == [(a, b)]


def test_cycle_is_listed_in_cycle_order_from_first_operation() -> None:
    project, (a, b, c) = make_project(3)
    link(project, (c, b), (b, a), (a, c))

    assert find_cycles(project) == [(a, c, b)]


def test_cycle_excludes_operations_outside_it() -> None:
    project, (start, a, b, end) = make_project(4)
    link(project, (start, a), (a, b), (b, a), (b, end))

    assert find_cycles(project) == [(a, b)]


def test_multiple_cycles_are_ordered_by_first_operation() -> None:
    project, (a, b, c, d, e) = make_project(5)
    link(project, (d, e), (e, d), (a, b), (b, a), (b, c), (c, d))

    assert find_cycles(project) == [(a, b), (d, e)]


def test_cycles_sharing_operations_form_one_group() -> None:
    project, (a, b, c) = make_project(3)
    link(project, (a, b), (b, a), (b, c), (c, b))

    assert find_cycles(project) == [(a, b, c)]


def test_cycle_detection_is_deterministic() -> None:
    project, (a, b, c, d) = make_project(4)
    link(project, (a, b), (b, c), (c, d), (d, a), (b, d))

    assert find_cycles(project) == find_cycles(project) == [(a, b, c, d)]


# Isolated operations


def test_isolated_operations_in_insertion_order() -> None:
    project, (a, b, c, d) = make_project(4)
    link(project, (b, c))

    assert find_isolated_operations(project) == [a, d]


def test_operations_are_isolated_without_any_dependency() -> None:
    project, ids = make_project(2)

    assert find_isolated_operations(project) == ids


# validate


def test_validate_lists_cycles_then_isolated_operations() -> None:
    project, (lonely, a, b) = make_project(3)
    link(project, (a, b), (b, a))

    assert validate(project) == [
        CycleWarning((a, b)),
        IsolatedOperationWarning(lonely),
    ]


def test_warnings_expose_operations_to_highlight() -> None:
    project, (lonely, a, b) = make_project(3)
    link(project, (a, b), (b, a))

    assert [w.operation_ids for w in validate(project)] == [(a, b), (lonely,)]


# would_create_cycle


def test_link_in_empty_graph_creates_no_cycle() -> None:
    project, (a, b) = make_project(2)

    assert not would_create_cycle(project, Dependency(a, b))


def test_back_link_creates_cycle() -> None:
    project, (a, b) = make_project(2)
    link(project, (a, b))

    assert would_create_cycle(project, Dependency(b, a))


def test_closing_a_chain_creates_cycle() -> None:
    project, (a, b, c) = make_project(3)
    link(project, (a, b), (b, c))

    assert would_create_cycle(project, Dependency(c, a))


def test_shortcut_in_chain_creates_no_cycle() -> None:
    project, (a, b, c) = make_project(3)
    link(project, (a, b), (b, c))

    assert not would_create_cycle(project, Dependency(a, c))


def test_link_between_branches_of_diamond_creates_no_cycle() -> None:
    project, (a, b, c, d) = make_project(4)
    link(project, (a, b), (a, c), (b, d), (c, d))

    assert not would_create_cycle(project, Dependency(b, c))


def test_self_dependency_counts_as_cycle() -> None:
    project, (a,) = make_project(1)

    assert would_create_cycle(project, Dependency(a, a))


def test_would_create_cycle_does_not_change_project() -> None:
    project, (a, b) = make_project(2)
    link(project, (a, b))

    would_create_cycle(project, Dependency(b, a))

    assert project.dependencies == (Dependency(a, b),)


def test_would_create_cycle_rejects_unknown_operation() -> None:
    project, (a,) = make_project(1)

    with pytest.raises(UnknownOperationError):
        would_create_cycle(project, Dependency(a, new_operation_id()))


# Groups


def nest(project: Project, parent: OperationId, *children: OperationId) -> None:
    for child in children:
        project.set_parent(child, parent)


def test_dependency_into_group_without_cycle_is_valid() -> None:
    project, (a, group, b, c) = make_project(4)
    nest(project, group, b, c)
    link(project, (a, group), (b, c))

    assert validate(project) == []


def test_cycle_between_groups() -> None:
    project, (a, group, b) = make_project(3)
    nest(project, group, b)
    link(project, (a, group), (group, a))

    assert find_cycles(project) == [(a, group)]


def test_cycle_inside_a_group() -> None:
    project, (group, b, c, d) = make_project(4)
    nest(project, group, b, c)
    link(project, (group, d), (b, c), (c, b))

    assert find_cycles(project) == [(b, c)]


def test_cycles_are_found_at_every_level() -> None:
    project, (outer, inner, leaf, other, a, b) = make_project(6)
    nest(project, outer, inner, a, b)
    nest(project, inner, leaf)
    link(project, (outer, other), (other, outer), (a, b), (b, a))

    assert find_cycles(project) == [(outer, other), (a, b)]


def test_order_inside_a_group_is_no_cycle() -> None:
    project, (a, group, b, c) = make_project(4)
    nest(project, group, b, c)
    link(project, (a, group), (b, c), (group, a))

    assert find_cycles(project) == [(a, group)]
    project.remove_dependency(Dependency(group, a))
    assert find_cycles(project) == []


def test_would_create_cycle_between_siblings_in_a_group() -> None:
    project, (group, b, c) = make_project(3)
    nest(project, group, b, c)
    link(project, (b, c))

    assert would_create_cycle(project, Dependency(c, b))
    assert not would_create_cycle(project, Dependency(b, c))


def test_would_create_cycle_between_groups() -> None:
    project, (group, b, c, other) = make_project(4)
    nest(project, group, b, c)
    link(project, (group, other), (b, c))

    assert would_create_cycle(project, Dependency(other, group))
    assert not would_create_cycle(project, Dependency(other, b))


def test_group_content_is_linked_through_its_group() -> None:
    project, (a, group, b, c) = make_project(4)
    nest(project, group, b, c)
    link(project, (a, group))

    assert find_isolated_operations(project) == []


def test_group_is_linked_through_its_content() -> None:
    project, (outer, inner, leaf, other, lonely) = make_project(5)
    nest(project, outer, inner, other)
    nest(project, inner, leaf, lonely)
    link(project, (leaf, lonely))

    assert find_isolated_operations(project) == [other]


def test_unlinked_group_and_content_are_isolated() -> None:
    project, (a, b, group, c) = make_project(4)
    nest(project, group, c)
    link(project, (a, b))

    assert find_isolated_operations(project) == [group, c]
