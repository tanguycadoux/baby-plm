"""Tests for the side panel listing the operations."""

import pytest
from PySide6.QtWidgets import QMenu, QTreeWidgetItem
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddOperation,
    Document,
    UpdateOperation,
    group_operations,
    set_group_collapsed,
)
from baby_plm.domain import Operation, OperationId, Position
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.operation_tree import LABEL_COLUMN, TYPE_COLUMN, OperationTreeDock
from baby_plm.ui.prompts import SaveChoice
from baby_plm.ui.strings import MENU_VIEW
from tests.ui.test_main_window import FakePrompts

DRILL = Operation("Drill")
CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")


@pytest.fixture
def document() -> Document:
    """Drill, [Cut, Weld], Paint: the group is expanded in the node editor."""
    document = Document.new()
    stack = document.undo_stack
    for index, operation in enumerate((DRILL, CUT, WELD, PAINT)):
        stack.push(AddOperation(operation, Position(index * 300, 0)))
    group_operations(stack, [CUT.id, WELD.id])
    return document


@pytest.fixture
def group(document: Document) -> OperationId:
    return document.project.parent_of(CUT.id) or pytest.fail("no group")


@pytest.fixture
def scene(qtbot: QtBot, document: Document) -> NodeScene:
    scene = NodeScene()
    scene.set_document(document)
    return scene


@pytest.fixture
def dock(qtbot: QtBot, scene: NodeScene, document: Document) -> OperationTreeDock:
    dock = OperationTreeDock(scene)
    qtbot.addWidget(dock)
    dock.set_document(document)
    return dock


def child_labels(row: QTreeWidgetItem) -> list[str]:
    children = (row.child(i) for i in range(row.childCount()))
    return [child.text(LABEL_COLUMN) for child in children if child is not None]


def labels(dock: OperationTreeDock) -> list[str]:
    """Labels of the top-level rows."""
    return child_labels(dock.tree.invisibleRootItem())


# Content


def test_rows_show_type_and_label_with_groups_nesting_their_content(
    dock: OperationTreeDock, group: OperationId
) -> None:
    assert labels(dock) == ["Drill", "Nouveau groupe", "Paint"]
    row = dock.item(group)
    assert row.text(TYPE_COLUMN) == "OP"
    assert child_labels(row) == ["Cut", "Weld"]
    assert dock.item(CUT.id).text(TYPE_COLUMN) == "OP"
    assert row.isExpanded()


def test_nested_groups_are_indented_at_each_level(
    dock: OperationTreeDock, document: Document, group: OperationId
) -> None:
    outer = group_operations(document.undo_stack, [DRILL.id, group])

    assert labels(dock) == ["Nouveau groupe", "Paint"]
    assert dock.item(DRILL.id).parent() is dock.item(outer.id)
    assert dock.item(CUT.id).parent() is dock.item(group)
    assert dock.item(group).parent() is dock.item(outer.id)


def test_tree_follows_changes_undo_and_redo(
    dock: OperationTreeDock, document: Document
) -> None:
    stack = document.undo_stack
    stack.push(UpdateOperation(Operation("Sand", id=PAINT.id)))
    assert labels(dock)[-1] == "Sand"

    stack.undo()
    assert labels(dock)[-1] == "Paint"
    stack.undo()  # the grouping
    assert labels(dock) == ["Drill", "Cut", "Weld", "Paint"]
    stack.redo()
    assert labels(dock) == ["Drill", "Nouveau groupe", "Paint"]


def test_folded_rows_stay_folded_and_do_not_collapse_the_group(
    dock: OperationTreeDock, document: Document, scene: NodeScene, group: OperationId
) -> None:
    dock.item(group).setExpanded(False)
    document.undo_stack.push(UpdateOperation(Operation("Sand", id=PAINT.id)))

    assert not dock.item(group).isExpanded()
    assert not document.project.is_collapsed(group)
    assert scene.frame(group) is not None


def test_collapsing_the_group_in_the_editor_keeps_its_rows(
    dock: OperationTreeDock, document: Document, group: OperationId
) -> None:
    set_group_collapsed(document.undo_stack, group, True)

    assert dock.item(group).childCount() == 2
    assert dock.item(group).isExpanded()


# Selection


def test_selecting_rows_selects_the_nodes(
    dock: OperationTreeDock, scene: NodeScene
) -> None:
    dock.select_operations([DRILL.id, WELD.id])

    assert scene.selected_operation_ids() == [DRILL.id, WELD.id]


def test_selecting_in_the_editor_selects_the_rows(
    dock: OperationTreeDock, scene: NodeScene, group: OperationId
) -> None:
    scene.node(PAINT.id).setSelected(True)
    scene.frame(group).setSelected(True)

    assert dock.selected_operation_ids() == [group, PAINT.id]
    scene.clearSelection()
    assert dock.selected_operation_ids() == []


def test_hidden_operation_selects_its_collapsed_group_in_the_editor(
    dock: OperationTreeDock, scene: NodeScene, document: Document, group: OperationId
) -> None:
    set_group_collapsed(document.undo_stack, group, True)

    dock.select_operations([WELD.id])

    assert scene.selected_operation_ids() == [group]
    assert dock.selected_operation_ids() == [WELD.id]  # no feedback loop
    assert document.project.is_collapsed(group)


def test_selection_is_kept_after_a_change(
    dock: OperationTreeDock, document: Document, scene: NodeScene
) -> None:
    dock.select_operations([CUT.id])
    document.undo_stack.push(UpdateOperation(Operation("Sand", id=PAINT.id)))

    assert dock.selected_operation_ids() == [CUT.id]
    assert scene.selected_operation_ids() == [CUT.id]


def test_grouping_in_the_editor_selects_the_new_group_row(
    dock: OperationTreeDock, scene: NodeScene, document: Document
) -> None:
    scene.select_operations([DRILL.id, PAINT.id])
    scene.group_selection()

    selected = dock.selected_operation_ids()
    assert len(selected) == 1
    assert document.project.children_of(selected[0]) == (DRILL.id, PAINT.id)


# Main window


def test_main_window_panel_can_be_hidden_from_the_view_menu(qtbot: QtBot) -> None:
    window = MainWindow(prompts=FakePrompts(SaveChoice.DISCARD))
    qtbot.addWidget(window)
    window.show()
    toggle = window.operation_tree.toggleViewAction()
    view_menu = next(m for m in window.findChildren(QMenu) if m.title() == MENU_VIEW)

    assert toggle in view_menu.actions()
    assert window.operation_tree.isVisible()
    toggle.trigger()
    assert not window.operation_tree.isVisible()


def test_main_window_panel_follows_the_document(qtbot: QtBot) -> None:
    window = MainWindow(prompts=FakePrompts(SaveChoice.DISCARD))
    qtbot.addWidget(window)
    window.node_scene.create_operation_at(window.node_view.sceneRect().center())

    assert labels(window.operation_tree) == ["Nouvelle opération"]
    assert window.operation_tree.selected_operation_ids() == list(
        window.document.project.operations
    )


def test_user_selection_is_signaled_but_not_the_followed_one(
    dock: OperationTreeDock, scene: NodeScene
) -> None:
    signaled: list[list[OperationId]] = []
    dock.operations_selected.connect(signaled.append)

    scene.select_operations([DRILL.id])
    assert signaled == []  # following the node editor

    dock.select_operations([CUT.id])
    assert signaled[-1] == [CUT.id]
