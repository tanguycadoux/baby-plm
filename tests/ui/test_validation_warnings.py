"""Tests for the validation warnings: highlighted items and side panel."""

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMenu
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    group_operations,
    set_group_collapsed,
)
from baby_plm.domain import Dependency, Operation, OperationId, Position, Project
from baby_plm.ui import strings
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.node_editor import NodeScene, style
from baby_plm.ui.prompts import SaveChoice
from baby_plm.ui.strings import MENU_VIEW
from baby_plm.ui.validation_warnings import ValidationWarningsDock
from tests.ui.test_main_window import FakePrompts

CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")
SHIP = Operation("Ship")


@pytest.fixture
def document() -> Document:
    """Cut -> Weld -> Paint, and Ship alone (isolated)."""
    document = Document.new()
    stack = document.undo_stack
    for index, operation in enumerate((CUT, WELD, PAINT, SHIP)):
        stack.push(AddOperation(operation, Position(index * 300, 0)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    stack.push(AddDependency(Dependency(WELD.id, PAINT.id)))
    return document


def cycle_document() -> Document:
    """Cut <-> Weld, a cycle (only possible from a file), and Paint alone."""
    project = Project("Loop")
    for operation in (CUT, WELD, PAINT):
        project.add_operation(operation)
    project.add_dependency(Dependency(CUT.id, WELD.id))
    project.add_dependency(Dependency(WELD.id, CUT.id))
    return Document(project)


@pytest.fixture
def scene(qtbot: QtBot, document: Document) -> NodeScene:
    scene = NodeScene()
    scene.set_document(document)
    return scene


@pytest.fixture
def dock(qtbot: QtBot, document: Document) -> ValidationWarningsDock:
    dock = ValidationWarningsDock()
    qtbot.addWidget(dock)
    dock.set_document(document)
    return dock


@pytest.fixture
def window(qtbot: QtBot, document: Document) -> MainWindow:
    window = MainWindow(document, prompts=FakePrompts(SaveChoice.DISCARD))
    qtbot.addWidget(window)
    return window


def rows(dock: ValidationWarningsDock) -> list[str]:
    items = (dock.list.item(i) for i in range(dock.list.count()))
    return [item.text() for item in items if item is not None]


ISOLATED_SHIP = "Opération isolée : OP Ship"


# Highlighted items


def test_item_of_isolated_operation_is_outlined_with_its_warning(
    scene: NodeScene,
) -> None:
    ship = scene.item(SHIP.id)
    assert ship.warnings == (ISOLATED_SHIP,)
    assert ship.toolTip() == ISOLATED_SHIP
    assert ship.border_pen().color() == style.WARNING_BORDER
    assert not scene.item(CUT.id).has_warning
    assert scene.item(CUT.id).border_pen().color() == style.NODE_BORDER


def test_selection_outline_wins_over_the_warning(scene: NodeScene) -> None:
    scene.item(SHIP.id).setSelected(True)
    assert scene.item(SHIP.id).border_pen().color() == style.NODE_BORDER_SELECTED


def test_warning_follows_changes_and_undo(scene: NodeScene, document: Document) -> None:
    document.undo_stack.push(AddDependency(Dependency(PAINT.id, SHIP.id)))
    assert not scene.item(SHIP.id).has_warning
    document.undo_stack.undo()
    assert scene.item(SHIP.id).has_warning


def test_cycle_outlines_each_of_its_operations(qtbot: QtBot) -> None:
    scene = NodeScene()
    scene.set_document(cycle_document())
    text = "Boucle de dépendances : OP Cut, OP Weld"
    assert scene.item(CUT.id).warnings == (text,)
    assert scene.item(WELD.id).warnings == (text,)


def test_collapsed_group_carries_the_warnings_of_its_content(
    scene: NodeScene, document: Document
) -> None:
    group = group_operations(document.undo_stack, [CUT.id, WELD.id, PAINT.id, SHIP.id])
    assert not scene.frame(group.id).has_warning  # expanded: its child is outlined
    assert scene.item(SHIP.id).has_warning
    set_group_collapsed(document.undo_stack, group.id, True)
    assert scene.node(group.id).warnings == (ISOLATED_SHIP,)


# Panel


def test_panel_lists_the_warnings_with_their_number(
    dock: ValidationWarningsDock,
) -> None:
    assert rows(dock) == [ISOLATED_SHIP]
    assert dock.windowTitle() == "Avertissements (1)"


def test_panel_follows_changes(
    dock: ValidationWarningsDock, document: Document
) -> None:
    document.undo_stack.push(AddDependency(Dependency(PAINT.id, SHIP.id)))
    assert rows(dock) == [strings.NO_WARNINGS]
    assert dock.windowTitle() == strings.WARNINGS_TITLE
    placeholder = dock.list.item(0)
    assert placeholder is not None
    assert not placeholder.flags() & Qt.ItemFlag.ItemIsSelectable
    document.undo_stack.undo()
    assert rows(dock) == [ISOLATED_SHIP]


def test_clicking_a_warning_emits_its_operations(
    qtbot: QtBot, dock: ValidationWarningsDock
) -> None:
    item = dock.list.item(0)
    assert item is not None
    with qtbot.waitSignal(dock.warning_activated) as signal:
        dock.list.itemClicked.emit(item)
    assert signal.args == [[SHIP.id]]


def test_placeholder_emits_nothing(
    qtbot: QtBot, dock: ValidationWarningsDock, document: Document
) -> None:
    document.undo_stack.push(AddDependency(Dependency(PAINT.id, SHIP.id)))
    item = dock.list.item(0)
    assert item is not None
    with qtbot.assertNotEmitted(dock.warning_activated):
        dock.list.itemClicked.emit(item)


# Main window


def selected(window: MainWindow) -> list[OperationId]:
    return window.node_scene.selected_operation_ids()


def click_row(qtbot: QtBot, dock: ValidationWarningsDock, row: int) -> None:
    rect = dock.list.visualItemRect(dock.list.item(row))
    QTest.mouseClick(dock.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())


def test_clicking_a_warning_selects_its_operations(qtbot: QtBot) -> None:
    window = MainWindow(cycle_document(), prompts=FakePrompts(SaveChoice.DISCARD))
    qtbot.addWidget(window)
    window.show()
    click_row(qtbot, window.validation_warnings, 0)
    assert selected(window) == [CUT.id, WELD.id]
    assert window.operation_tree.selected_operation_ids() == [CUT.id, WELD.id]
    click_row(qtbot, window.validation_warnings, 1)
    assert selected(window) == [PAINT.id]
    assert window.operation_details.operation_id == PAINT.id


def test_warning_of_hidden_operation_selects_its_collapsed_group(
    window: MainWindow, document: Document
) -> None:
    group = group_operations(document.undo_stack, [CUT.id, WELD.id, PAINT.id, SHIP.id])
    set_group_collapsed(document.undo_stack, group.id, True)
    window.show_operations([SHIP.id])
    assert selected(window) == [group.id]
    assert window.operation_details.operation_id == SHIP.id


def test_warnings_panel_can_be_hidden_from_the_view_menu(window: MainWindow) -> None:
    window.show()
    toggle = window.validation_warnings.toggleViewAction()
    view_menu = next(m for m in window.findChildren(QMenu) if m.title() == MENU_VIEW)
    assert toggle in view_menu.actions()
    assert window.validation_warnings.isVisible()
    toggle.trigger()
    assert not window.validation_warnings.isVisible()
