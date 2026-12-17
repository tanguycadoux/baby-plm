"""Tests for the links deduced between a group's ports and its children."""

from baby_plm.app import group_port_links
from baby_plm.domain import Dependency, Operation, OperationId, Project


def add(project: Project, label: str, parent: OperationId | None = None) -> OperationId:
    operation = Operation(label)
    project.add_operation(operation, parent=parent)
    return operation.id


def test_chain_enters_at_its_first_child_and_leaves_at_its_last() -> None:
    project = Project("Frame")
    group = add(project, "Group")
    cut, weld, paint = (
        add(project, label, group) for label in ("Cut", "Weld", "Paint")
    )
    project.add_dependency(Dependency(cut, weld))
    project.add_dependency(Dependency(weld, paint))

    assert group_port_links(project, group) == ((cut,), (paint,))


def test_parallel_branches_all_touch_the_ports() -> None:
    project = Project("Frame")
    group = add(project, "Group")
    cut, bend, weld = (add(project, label, group) for label in ("Cut", "Bend", "Weld"))
    project.add_dependency(Dependency(cut, weld))
    project.add_dependency(Dependency(bend, weld))

    assert group_port_links(project, group) == ((cut, bend), (weld,))


def test_lone_child_is_both_an_entry_and_an_exit() -> None:
    project = Project("Frame")
    group = add(project, "Group")
    cut = add(project, "Cut", group)
    other = add(project, "Other")
    project.add_dependency(Dependency(other, group))

    assert group_port_links(project, group) == ((cut,), (cut,))


def test_operation_without_children_has_no_port_link() -> None:
    project = Project("Frame")
    cut = add(project, "Cut")

    assert group_port_links(project, cut) == ((), ())
