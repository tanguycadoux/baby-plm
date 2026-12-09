"""Tests for the ordered tree of operations."""

from baby_plm.app import OperationTreeNode, operation_tree, ordered_children
from baby_plm.domain import ASSEMBLY, LOGISTICS, Operation, Project

CUT = Operation("Cut")
WELD = Operation("Weld")
FRAME = Operation("Frame", type_id=ASSEMBLY.id)
BODY = Operation("Body", type_id=ASSEMBLY.id)
SHIP = Operation("Ship", type_id=LOGISTICS.id)


def nested_project() -> Project:
    """Body[Frame[Cut, Weld]], Ship; Ship added before the groups' content."""
    project = Project("Bike")
    project.add_operation(BODY)
    project.add_operation(SHIP)
    project.add_operation(FRAME, parent=BODY.id)
    project.add_operation(CUT, parent=FRAME.id)
    project.add_operation(WELD, parent=FRAME.id)
    return project


def test_empty_project_has_an_empty_tree() -> None:
    assert operation_tree(Project("Empty")) == ()


def test_tree_nests_groups_and_gives_prefixes_and_labels() -> None:
    assert operation_tree(nested_project()) == (
        OperationTreeNode(
            BODY.id,
            "ASM",
            "Body",
            (
                OperationTreeNode(
                    FRAME.id,
                    "ASM",
                    "Frame",
                    (
                        OperationTreeNode(CUT.id, "OP", "Cut"),
                        OperationTreeNode(WELD.id, "OP", "Weld"),
                    ),
                ),
            ),
        ),
        OperationTreeNode(SHIP.id, "LOG", "Ship"),
    )


def test_order_follows_the_project_order_at_each_level() -> None:
    project = nested_project()
    project.reorder_operation(WELD.id, 0)

    assert ordered_children(project, None) == (BODY.id, SHIP.id)
    assert ordered_children(project, FRAME.id) == (WELD.id, CUT.id)
    assert [n.id for n in operation_tree(project)[0].children[0].children] == [
        WELD.id,
        CUT.id,
    ]
