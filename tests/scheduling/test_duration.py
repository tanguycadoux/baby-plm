"""Tests for the computed duration of groups."""

from datetime import timedelta

import pytest

from baby_plm.domain import (
    Dependency,
    DurationMode,
    Operation,
    OperationId,
    Project,
    UnknownOperationError,
    new_operation_id,
)
from baby_plm.scheduling import (
    DependencyCycleError,
    effective_duration,
    group_duration,
)


@pytest.fixture
def project() -> Project:
    return Project("Frame")


def add(
    project: Project,
    label: str,
    hours: float | None = None,
    parent: OperationId | None = None,
    mode: DurationMode = DurationMode.MANUAL,
) -> OperationId:
    duration = None if hours is None else timedelta(hours=hours)
    operation = Operation(label, estimated_duration=duration, duration_mode=mode)
    project.add_operation(operation, parent=parent)
    return operation.id


def group(project: Project, hours: float | None = None) -> OperationId:
    """Top-level group whose duration is computed."""
    return add(project, "Group", hours, mode=DurationMode.COMPUTED)


def link(project: Project, upstream: OperationId, downstream: OperationId) -> None:
    project.add_dependency(Dependency(upstream, downstream))


# Group duration


def test_empty_group_lasts_zero(project: Project) -> None:
    frame = group(project, hours=5)

    assert group_duration(project, frame) == timedelta(0)


def test_chain_adds_durations(project: Project) -> None:
    frame = group(project)
    cut = add(project, "Cut", 1, frame)
    bend = add(project, "Bend", 2, frame)
    weld = add(project, "Weld", 3, frame)
    link(project, cut, bend)
    link(project, bend, weld)

    assert group_duration(project, frame) == timedelta(hours=6)


def test_parallel_branches_take_the_longest(project: Project) -> None:
    frame = group(project)
    cut = add(project, "Cut", 1, frame)
    drill = add(project, "Drill", 4, frame)
    bend = add(project, "Bend", 2, frame)
    weld = add(project, "Weld", 1, frame)
    link(project, cut, drill)
    link(project, cut, bend)
    link(project, drill, weld)
    link(project, bend, weld)

    assert group_duration(project, frame) == timedelta(hours=6)


def test_independent_children_run_in_parallel(project: Project) -> None:
    frame = group(project)
    add(project, "Cut", 1, frame)
    add(project, "Bend", 3, frame)

    assert group_duration(project, frame) == timedelta(hours=3)


def test_operation_without_duration_counts_as_zero(project: Project) -> None:
    frame = group(project)
    cut = add(project, "Cut", 2, frame)
    check = add(project, "Check", None, frame)
    weld = add(project, "Weld", 1, frame)
    link(project, cut, check)
    link(project, check, weld)

    assert group_duration(project, frame) == timedelta(hours=3)


def test_dependencies_leaving_the_group_are_ignored(project: Project) -> None:
    before = add(project, "Order", 10)
    frame = group(project)
    cut = add(project, "Cut", 1, frame)
    weld = add(project, "Weld", 2, frame)
    after = add(project, "Deliver", 10)
    link(project, before, cut)
    link(project, weld, after)
    link(project, before, frame)

    assert group_duration(project, frame) == timedelta(hours=2)


def test_computed_duration_ignores_the_group_own_estimate(project: Project) -> None:
    frame = add(project, "Frame", 9)
    add(project, "Cut", 1, frame)

    assert group_duration(project, frame) == timedelta(hours=1)


# Nested groups


def test_nested_computed_group_uses_its_computed_duration(project: Project) -> None:
    frame = group(project)
    sub = add(project, "Sub", 100, frame, DurationMode.COMPUTED)
    cut = add(project, "Cut", 1, sub)
    bend = add(project, "Bend", 2, sub)
    weld = add(project, "Weld", 1, frame)
    link(project, cut, bend)
    link(project, sub, weld)

    assert group_duration(project, sub) == timedelta(hours=3)
    assert group_duration(project, frame) == timedelta(hours=4)


def test_nested_manual_group_uses_its_estimate(project: Project) -> None:
    frame = group(project)
    sub = add(project, "Sub", 5, frame)
    add(project, "Cut", 1, sub)
    weld = add(project, "Weld", 1, frame)
    link(project, sub, weld)

    assert group_duration(project, frame) == timedelta(hours=6)


def test_dependency_between_descendants_is_projected(project: Project) -> None:
    frame = group(project)
    left = add(project, "Left", None, frame, DurationMode.COMPUTED)
    cut = add(project, "Cut", 1, left)
    right = add(project, "Right", None, frame, DurationMode.COMPUTED)
    deep = add(project, "Deep", None, right, DurationMode.COMPUTED)
    weld = add(project, "Weld", 2, deep)
    link(project, cut, weld)

    assert group_duration(project, frame) == timedelta(hours=3)


def test_dependency_inside_a_computed_child_is_kept(project: Project) -> None:
    frame = group(project)
    sub = add(project, "Sub", None, frame, DurationMode.COMPUTED)
    cut = add(project, "Cut", 1, sub)
    bend = add(project, "Bend", 2, sub)
    link(project, cut, bend)

    assert group_duration(project, frame) == timedelta(hours=3)


def test_dependency_into_manual_group_maps_to_the_group(project: Project) -> None:
    frame = group(project)
    cut = add(project, "Cut", 1, frame)
    sub = add(project, "Sub", 4, frame)
    weld = add(project, "Weld", 1, sub)
    link(project, cut, weld)

    assert group_duration(project, frame) == timedelta(hours=5)


def test_dependency_inside_a_manual_child_is_ignored(project: Project) -> None:
    frame = group(project)
    sub = add(project, "Sub", 2, frame)
    cut = add(project, "Cut", 5, sub)
    bend = add(project, "Bend", 5, sub)
    link(project, cut, bend)

    assert group_duration(project, frame) == timedelta(hours=2)


def test_dependency_to_computed_group_applies_to_its_contents(
    project: Project,
) -> None:
    frame = group(project)
    cut = add(project, "Cut", 1, frame)
    sub = add(project, "Sub", None, frame, DurationMode.COMPUTED)
    drill = add(project, "Drill", 3, sub)
    bend = add(project, "Bend", 2, sub)
    weld = add(project, "Weld", 1, frame)
    link(project, drill, bend)
    link(project, cut, sub)
    link(project, sub, weld)

    assert group_duration(project, frame) == timedelta(hours=7)


def test_interleaved_computed_groups_are_scheduled(project: Project) -> None:
    frame = group(project)
    left = add(project, "Left", None, frame, DurationMode.COMPUTED)
    left_a = add(project, "Left A", 1, left)
    left_b = add(project, "Left B", 3, left)
    right = add(project, "Right", None, frame, DurationMode.COMPUTED)
    right_a = add(project, "Right A", 2, right)
    right_b = add(project, "Right B", 1, right)
    link(project, left_a, right_a)
    link(project, right_b, left_b)

    assert group_duration(project, frame) == timedelta(hours=4)


def test_interleaving_with_a_manual_group_is_scheduled(project: Project) -> None:
    frame = group(project)
    left = add(project, "Left", None, frame, DurationMode.COMPUTED)
    left_a = add(project, "Left A", 1, left)
    left_b = add(project, "Left B", 3, left)
    right = add(project, "Right", 2, frame)
    right_a = add(project, "Right A", 5, right)
    right_b = add(project, "Right B", 5, right)
    link(project, left_a, right_a)
    link(project, right_b, left_b)

    assert group_duration(project, frame) == timedelta(hours=6)


# Effective duration


def test_effective_duration_of_leaf_is_its_estimate(project: Project) -> None:
    cut = add(project, "Cut", 2)
    check = add(project, "Check")

    assert effective_duration(project, cut) == timedelta(hours=2)
    assert effective_duration(project, check) == timedelta(0)


def test_effective_duration_of_manual_group_is_its_estimate(
    project: Project,
) -> None:
    frame = add(project, "Frame", 5)
    add(project, "Cut", 1, frame)

    assert effective_duration(project, frame) == timedelta(hours=5)


def test_effective_duration_of_computed_group_is_computed(project: Project) -> None:
    frame = group(project, hours=5)
    add(project, "Cut", 1, frame)

    assert effective_duration(project, frame) == timedelta(hours=1)


def test_computed_mode_without_children_uses_the_estimate(project: Project) -> None:
    frame = group(project, hours=5)

    assert effective_duration(project, frame) == timedelta(hours=5)


def test_unknown_operation_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationError):
        effective_duration(project, new_operation_id())
    with pytest.raises(UnknownOperationError):
        group_duration(project, new_operation_id())


# Cycles


def test_cycle_between_children_is_an_error(project: Project) -> None:
    frame = group(project)
    cut = add(project, "Cut", 1, frame)
    bend = add(project, "Bend", 1, frame)
    weld = add(project, "Weld", 1, frame)
    link(project, cut, bend)
    link(project, bend, cut)
    link(project, bend, weld)

    with pytest.raises(DependencyCycleError) as error:
        group_duration(project, frame)

    assert error.value.operation_ids == (cut, bend, weld)


def test_interleaved_manual_groups_are_a_cycle(project: Project) -> None:
    frame = group(project)
    left = add(project, "Left", 1, frame)
    left_a = add(project, "Left A", 1, left)
    left_b = add(project, "Left B", 1, left)
    right = add(project, "Right", 1, frame)
    right_a = add(project, "Right A", 1, right)
    right_b = add(project, "Right B", 1, right)
    link(project, left_a, right_a)
    link(project, right_b, left_b)

    with pytest.raises(DependencyCycleError) as error:
        group_duration(project, frame)

    assert error.value.operation_ids == (left, right)


def test_cycle_in_nested_computed_group_is_an_error(project: Project) -> None:
    frame = group(project)
    sub = add(project, "Sub", None, frame, DurationMode.COMPUTED)
    cut = add(project, "Cut", 1, sub)
    bend = add(project, "Bend", 1, sub)
    link(project, cut, bend)
    link(project, bend, cut)

    with pytest.raises(DependencyCycleError):
        group_duration(project, frame)
