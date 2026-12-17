"""Tests for copy, cut, paste and duplicate in the node editor."""

import pytest
from PySide6.QtCore import QMimeData, QPointF
from PySide6.QtGui import QGuiApplication
from pytestqt.qtbot import QtBot

from baby_plm.app import AddDependency, AddOperation, Document, group_operations
from baby_plm.domain import Dependency, Operation, OperationId, Position
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.node_editor.scene import CLIPBOARD_MIME_TYPE
from baby_plm.ui.prompts import SaveChoice
from tests.ui.test_main_window import FakePrompts

DRILL = Operation("Drill")
CUT = Operation("Cut")
WELD = Operation("Weld")


@pytest.fixture(autouse=True)
def empty_clipboard(qtbot: QtBot) -> None:
    QGuiApplication.clipboard().clear()


@pytest.fixture
def document() -> Document:
    """Drill -> [Cut -> Weld]; the group is expanded."""
    document = Document.new()
    stack = document.undo_stack
    stack.push(AddOperation(DRILL, Position(-300, 200)))
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(300, 0)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    group = group_operations(stack, [CUT.id, WELD.id])
    stack.push(AddDependency(Dependency(DRILL.id, group.id)))
    stack.set_clean()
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
def window(qtbot: QtBot, document: Document) -> MainWindow:
    window = MainWindow(document, FakePrompts(SaveChoice.DISCARD))
    qtbot.addWidget(window)
    return window


def labels(document: Document, ids: list[OperationId]) -> list[str]:
    return [document.project.operations[o].label for o in ids]


def test_copy_puts_operations_on_the_clipboard(
    scene: NodeScene, document: Document
) -> None:
    assert not scene.can_paste()
    scene.select_operations([DRILL.id])

    assert scene.copy_selection()

    assert scene.can_paste()
    assert document.undo_stack.is_clean


def test_copy_without_operations_does_nothing(scene: NodeScene) -> None:
    assert not scene.can_copy_selection()
    assert not scene.copy_selection()
    assert not scene.can_paste()


def test_paste_at_a_position_selects_the_copies(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    scene.select_operations([group])
    scene.copy_selection()
    scene.clearSelection()

    roots = scene.paste(QPointF(1000, 500))

    (group_copy,) = roots
    project = document.project
    assert project.parent_of(group_copy) is None
    assert scene.selected_operation_ids() == [group_copy]
    cut_copy, weld_copy = project.children_of(group_copy)
    # Cut and Weld span 480 x 64, centered on the mouse.
    assert project.positions[cut_copy] == Position(1000 - 240, 500 - 32)
    assert project.positions[weld_copy] == Position(1300 - 240, 500 - 32)
    assert scene.frame(group_copy).isSelected()
    assert document.undo_stack.undo_text == "Coller"


def test_paste_goes_in_the_single_selected_group(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    scene.select_operations([DRILL.id])
    scene.copy_selection()
    scene.select_operations([group])

    (drill_copy,) = scene.paste()

    assert document.project.parent_of(drill_copy) == group
    assert document.project.positions[drill_copy] == Position(-270, 230)


def test_paste_ignores_other_clipboard_content(
    scene: NodeScene, document: Document
) -> None:
    mime = QMimeData()
    mime.setData(CLIPBOARD_MIME_TYPE, b"garbage")
    QGuiApplication.clipboard().setMimeData(mime)

    assert scene.paste() == []
    assert document.undo_stack.is_clean


def test_cut_removes_and_paste_brings_back(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    scene.select_operations([group])

    scene.cut_selection()

    assert set(document.project.operations) == {DRILL.id}
    assert document.undo_stack.undo_text == "Couper"
    (group_copy,) = scene.paste()
    assert labels(document, list(document.project.children_of(group_copy))) == [
        "Cut",
        "Weld",
    ]


def test_duplicate_selects_the_copies(scene: NodeScene, document: Document) -> None:
    scene.select_operations([CUT.id])

    (cut_copy,) = scene.duplicate_selection()

    assert scene.selected_operation_ids() == [cut_copy]
    assert labels(document, [cut_copy]) == ["Cut"]
    assert not scene.can_paste()  # the clipboard is left alone


def test_paste_in_another_window(qtbot: QtBot, window: MainWindow) -> None:
    window.node_scene.select_operations([CUT.id, WELD.id])
    window.copy_action.trigger()
    other = MainWindow(prompts=FakePrompts(SaveChoice.DISCARD))
    qtbot.addWidget(other)

    assert other.paste_action.isEnabled()
    other.paste_action.trigger()

    project = other.document.project
    assert sorted(o.label for o in project.operations.values()) == ["Cut", "Weld"]
    assert len(project.dependencies) == 1


def test_actions_follow_selection_and_clipboard(window: MainWindow) -> None:
    scene = window.node_scene
    clipboard_actions = (window.cut_action, window.copy_action, window.duplicate_action)
    assert not any(a.isEnabled() for a in clipboard_actions)
    assert not window.paste_action.isEnabled()

    scene.select_operations([DRILL.id])
    assert all(a.isEnabled() for a in clipboard_actions)

    window.copy_action.trigger()
    assert window.paste_action.isEnabled()

    window.duplicate_action.trigger()
    assert labels(window.document, scene.selected_operation_ids()) == ["Drill"]
    assert len(window.document.project.operations) == 5
