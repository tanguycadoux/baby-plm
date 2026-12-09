"""Tests for the side panel showing the details of the selected operation."""

from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QMenu
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    group_operations,
    set_group_collapsed,
    set_operation_duration,
    set_operation_duration_mode,
)
from baby_plm.domain import (
    FABRICATION,
    LOGISTICS,
    Dependency,
    DurationMode,
    Operation,
    OperationId,
    Position,
)
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.operation_details import OperationDetailsDock
from baby_plm.ui.strings import MENU_VIEW, OPERATION_DETAILS_TITLE
from tests.ui.test_main_window import FakePrompts
from tests.ui.test_node_editor import send_mouse

CUT = Operation(
    "Cut",
    description="Saw the tubes",
    estimated_duration=timedelta(hours=1, minutes=5),
    resource="Saw",
)
WELD = Operation("Weld", estimated_duration=timedelta(minutes=30))
PAINT = Operation("Paint")


@pytest.fixture
def document() -> Document:
    document = Document.new()
    for index, operation in enumerate((CUT, WELD, PAINT)):
        document.undo_stack.push(AddOperation(operation, Position(index * 300, 0)))
    document.undo_stack.set_clean()
    return document


@pytest.fixture
def window(qtbot: QtBot, document: Document) -> MainWindow:
    window = MainWindow(document, FakePrompts())
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    return window


@pytest.fixture
def dock(window: MainWindow) -> OperationDetailsDock:
    return window.operation_details


def select(window: MainWindow, *operation_ids: OperationId) -> None:
    window.node_scene.select_operations(list(operation_ids))


def operation(document: Document, operation_id: OperationId) -> Operation:
    return document.project.operations[operation_id]


def type_text(edit: QLineEdit, text: str) -> None:
    """Replace the text of ``edit`` as the user would, then press Enter."""
    edit.setFocus()
    edit.selectAll()
    QTest.keyClicks(edit, text)
    QTest.keyClick(edit, Qt.Key.Key_Return)


# Display


def test_panel_is_on_the_right_and_can_be_hidden_from_the_view_menu(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    assert window.dockWidgetArea(dock) == Qt.DockWidgetArea.RightDockWidgetArea
    view_menu = next(
        m for m in window.menuBar().findChildren(QMenu) if m.title() == MENU_VIEW
    )
    toggle = dock.toggleViewAction()
    assert toggle in view_menu.actions()
    assert toggle.text() == OPERATION_DETAILS_TITLE

    toggle.trigger()

    assert dock.isHidden()


def test_placeholder_without_selection(dock: OperationDetailsDock) -> None:
    assert dock.operation_id is None
    assert dock.placeholder.isVisible()
    assert dock.placeholder.text() == "Aucune opération sélectionnée"


def test_placeholder_with_several_operations(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id, WELD.id)

    assert dock.operation_id is None
    assert dock.placeholder.text() == "2 opérations sélectionnées"


def test_fields_show_the_selected_operation(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id)

    assert dock.operation_id == CUT.id
    assert not dock.placeholder.isVisible()
    assert dock.label_edit.text() == "Cut"
    assert dock.duration_edit.text() == "1 h 05 min"
    assert dock.description_edit.toPlainText() == "Saw the tubes"
    assert dock.type_combo.currentText() == "Fabrication (OP)"
    assert dock.type_combo.count() == 3
    assert not dock.mode_combo.isVisible()  # not a group
    assert dock.duration_help.isVisible()


def test_resource_is_not_shown(window: MainWindow, dock: OperationDetailsDock) -> None:
    select(window, CUT.id)

    texts = [w.text() for w in dock.findChildren(QLineEdit)]
    assert "Saw" not in texts
    assert not hasattr(dock, "resource_edit")


def test_duration_help_gives_examples_and_conventions(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id)

    help_text = dock.duration_help.text()
    assert "1 sem 2 j" in help_text
    assert "1 j = 8 h, 1 sem = 5 j, 1 mois = 20 j" in help_text
    assert "1 mois = 20 j" in dock.duration_edit.toolTip()


def test_empty_duration_shows_nothing(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, PAINT.id)

    assert dock.duration_edit.text() == ""
    assert not dock.duration_edit.isReadOnly()


def test_fields_follow_the_selection(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id)
    select(window, WELD.id)

    assert dock.label_edit.text() == "Weld"
    assert dock.duration_edit.text() == "30 min"


# Edits


def test_label_is_committed_on_enter_as_one_entry(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)

    type_text(dock.label_edit, "Saw tubes")

    assert operation(document, CUT.id).label == "Saw tubes"
    assert document.undo_stack.undo_text == "Modifier le libellé"
    document.undo_stack.undo()
    assert operation(document, CUT.id).label == "Cut"
    assert document.undo_stack.is_clean


def test_typing_without_finishing_commits_nothing(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    dock.label_edit.setFocus()

    QTest.keyClicks(dock.label_edit, "ter")

    assert operation(document, CUT.id).label == "Cut"
    assert not document.is_modified


def test_label_is_committed_when_the_field_loses_the_focus(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    dock.label_edit.setFocus()
    QTest.keyClicks(dock.label_edit, "ter")

    dock.duration_edit.setFocus()

    assert operation(document, CUT.id).label == "Cutter"


def test_blank_label_is_refused_and_restored(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)

    type_text(dock.label_edit, "   ")

    assert operation(document, CUT.id).label == "Cut"
    assert dock.label_edit.text() == "Cut"
    assert not document.is_modified


def test_description_is_committed_when_it_loses_the_focus(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    dock.description_edit.setFocus()
    QTest.keyClick(dock.description_edit, Qt.Key.Key_End)
    QTest.keyClick(dock.description_edit, Qt.Key.Key_Return)
    QTest.keyClicks(dock.description_edit, "Deburr")
    assert operation(document, CUT.id).description == "Saw the tubes"

    dock.label_edit.setFocus()

    assert operation(document, CUT.id).description == "Saw the tubes\nDeburr"
    assert document.undo_stack.undo_text == "Modifier la description"


def test_duration_is_parsed_and_shown_formatted(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, PAINT.id)

    type_text(dock.duration_edit, "1,5 h")

    assert operation(document, PAINT.id).estimated_duration == timedelta(minutes=90)
    assert dock.duration_edit.text() == "1 h 30 min"
    assert document.undo_stack.undo_text == "Modifier la durée"


@pytest.mark.parametrize(
    ("text", "shown", "hours"),
    [
        ("5j", "1 sem", 40),
        ("10 j", "2 sem", 80),
        ("1 sem 2 j", "1 sem 2 j", 56),
        ("2,5 j", "2 j 4 h", 20),
        ("1 mois", "1 mois", 160),
    ],
)
def test_duration_in_days_weeks_and_months(
    window: MainWindow,
    dock: OperationDetailsDock,
    document: Document,
    text: str,
    shown: str,
    hours: int,
) -> None:
    select(window, PAINT.id)

    type_text(dock.duration_edit, text)

    assert operation(document, PAINT.id).estimated_duration == timedelta(hours=hours)
    assert dock.duration_edit.text() == shown


def test_empty_duration_clears_it(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    dock.duration_edit.setFocus()
    dock.duration_edit.selectAll()
    QTest.keyClick(dock.duration_edit, Qt.Key.Key_Delete)
    QTest.keyClick(dock.duration_edit, Qt.Key.Key_Return)

    assert operation(document, CUT.id).estimated_duration is None


def test_invalid_duration_is_flagged_and_not_committed(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)

    type_text(dock.duration_edit, "soon")

    assert dock.has_duration_error
    assert dock.duration_edit.styleSheet()
    assert dock.duration_edit.text() == "soon"
    assert not document.is_modified

    type_text(dock.duration_edit, "20")

    assert not dock.has_duration_error
    assert operation(document, CUT.id).estimated_duration == timedelta(minutes=20)


def test_invalid_duration_is_flagged_while_typing(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id)
    dock.duration_edit.setFocus()
    dock.duration_edit.selectAll()

    QTest.keyClicks(dock.duration_edit, "1 h x")

    assert dock.has_duration_error


def test_type_is_committed_when_chosen(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    index = dock.type_combo.findData(LOGISTICS.id)

    dock.type_combo.activated.emit(index)

    assert operation(document, CUT.id).type_id == LOGISTICS.id
    assert dock.type_combo.currentText() == "Logistique (LOG)"
    assert document.undo_stack.undo_text == "Changer le type"


# Groups


@pytest.fixture
def group(document: Document) -> OperationId:
    """Group of Cut then Weld, in computed mode."""
    stack = document.undo_stack
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    new_group = group_operations(stack, [CUT.id, WELD.id])
    set_operation_duration_mode(stack, new_group.id, DurationMode.COMPUTED)
    return new_group.id


def test_computed_group_duration_is_read_only(
    window: MainWindow, dock: OperationDetailsDock, group: OperationId
) -> None:
    select(window, group)

    assert dock.mode_combo.isVisible()
    assert dock.mode_combo.currentData() is DurationMode.COMPUTED
    assert dock.duration_edit.isReadOnly()
    assert dock.duration_edit.text() == "1 h 35 min"
    assert dock.type_combo.currentData() == FABRICATION.id
    assert not dock.duration_help.isVisible()


def test_computed_duration_follows_the_content(
    window: MainWindow, dock: OperationDetailsDock, group: OperationId
) -> None:
    select(window, group)
    set_operation_duration(window.document.undo_stack, WELD.id, timedelta(hours=1))

    assert dock.duration_edit.text() == "2 h 05 min"


def test_switching_a_group_to_manual_duration(
    window: MainWindow,
    dock: OperationDetailsDock,
    document: Document,
    group: OperationId,
) -> None:
    select(window, group)
    index = dock.mode_combo.findData(DurationMode.MANUAL)

    dock.mode_combo.activated.emit(index)

    assert operation(document, group).duration_mode is DurationMode.MANUAL
    assert not dock.duration_edit.isReadOnly()
    assert dock.duration_edit.text() == ""
    type_text(dock.duration_edit, "3 h")
    assert operation(document, group).estimated_duration == timedelta(hours=3)


# Selection in the operation list


def test_list_selection_of_a_hidden_operation_shows_it(
    window: MainWindow,
    dock: OperationDetailsDock,
    document: Document,
    group: OperationId,
) -> None:
    set_group_collapsed(document.undo_stack, group, True)

    window.operation_tree.select_operations([CUT.id])

    assert window.node_scene.selected_operation_ids() == [group]
    assert dock.operation_id == CUT.id
    assert dock.label_edit.text() == "Cut"


def test_hidden_operation_stays_shown_after_editing_it(
    window: MainWindow,
    dock: OperationDetailsDock,
    document: Document,
    group: OperationId,
) -> None:
    set_group_collapsed(document.undo_stack, group, True)
    window.operation_tree.select_operations([CUT.id])

    type_text(dock.label_edit, "Saw")

    assert operation(document, CUT.id).label == "Saw"
    assert dock.operation_id == CUT.id


def test_editor_selection_after_the_list_is_followed(
    window: MainWindow,
    dock: OperationDetailsDock,
    document: Document,
    group: OperationId,
) -> None:
    set_group_collapsed(document.undo_stack, group, True)
    window.operation_tree.select_operations([CUT.id])

    select(window, PAINT.id)

    assert dock.operation_id == PAINT.id
    window.operation_tree.select_operations([WELD.id])
    assert dock.operation_id == WELD.id
    window.node_scene.clearSelection()
    assert dock.operation_id is None


def test_several_operations_selected_in_the_list(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    window.operation_tree.select_operations([CUT.id, PAINT.id])

    assert dock.operation_id is None
    assert dock.placeholder.text() == "2 opérations sélectionnées"


# Document changes


def test_undo_and_redo_refresh_the_fields(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    type_text(dock.duration_edit, "2 j")
    window.node_view.setFocus()

    window.undo_action.trigger()
    assert dock.duration_edit.text() == "1 h 05 min"
    window.redo_action.trigger()
    assert dock.duration_edit.text() == "2 j"


def test_external_change_keeps_the_text_being_typed(
    window: MainWindow, dock: OperationDetailsDock, document: Document
) -> None:
    select(window, CUT.id)
    dock.label_edit.setFocus()
    QTest.keyClicks(dock.label_edit, "ter")
    set_operation_duration(document.undo_stack, CUT.id, timedelta(hours=8))

    assert dock.label_edit.text() == "Cutter"
    assert dock.duration_edit.text() == "1 j"


def test_removing_the_operation_shows_the_placeholder(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id)

    window.node_scene.delete_selection()

    assert dock.operation_id is None
    assert dock.placeholder.isVisible()


def test_new_document_shows_the_placeholder(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, CUT.id)

    window.new_document()

    assert dock.operation_id is None


# Double-click


def test_double_click_on_a_node_edits_its_label(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    select(window, WELD.id)
    dock.hide()
    view = window.node_view
    point = view.mapFromScene(window.node_scene.node(CUT.id).center())

    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        point,
        Qt.MouseButton.LeftButton,
    )

    assert dock.isVisible()
    assert dock.operation_id == CUT.id
    assert window.node_scene.selected_operation_ids() == [CUT.id]
    assert QApplication.focusWidget() is dock.label_edit
    assert dock.label_edit.selectedText() == "Cut"


def test_double_click_on_the_background_does_not_open_details(
    window: MainWindow, dock: OperationDetailsDock
) -> None:
    activated: list[OperationId] = []
    window.node_scene.operation_activated.connect(activated.append)
    view = window.node_view

    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        view.mapFromScene(QPointF(2000, 2000)),
        Qt.MouseButton.LeftButton,
    )

    assert activated == []
