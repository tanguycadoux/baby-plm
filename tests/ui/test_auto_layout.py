"""Tests for the automatic layout in the node editor."""

import pytest
from PySide6.QtWidgets import QGraphicsItem, QMenu
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Alignment,
    Document,
    RemoveDependency,
    group_operations,
)
from baby_plm.domain import Dependency, LayoutMode, Operation, Position
from baby_plm.ui import strings
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.node_editor.scene import LAYOUT_METRICS
from baby_plm.ui.node_editor.style import NODE_WIDTH

CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")


@pytest.fixture
def document() -> Document:
    """Cut -> Weld -> Paint, placed backwards by hand."""
    document = Document.new()
    stack = document.undo_stack
    stack.push(AddOperation(CUT, Position(800, 300)))
    stack.push(AddOperation(WELD, Position(400, 0)))
    stack.push(AddOperation(PAINT, Position(0, 200)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    stack.push(AddDependency(Dependency(WELD.id, PAINT.id)))
    stack.set_clean()
    return document


@pytest.fixture
def scene(qtbot: QtBot, document: Document) -> NodeScene:
    scene = NodeScene()
    scene.set_document(document)
    return scene


def xs(scene: NodeScene, *operations: Operation) -> list[float]:
    return [scene.item(o.id).scenePos().x() for o in operations]


def column_step() -> float:
    return NODE_WIDTH + LAYOUT_METRICS.column_gap


def test_organize_lays_out_once_as_one_entry(
    scene: NodeScene, document: Document
) -> None:
    scene.organize()

    assert xs(scene, CUT, WELD, PAINT) == [0, column_step(), 2 * column_step()]
    assert document.project.positions[WELD.id] == Position(column_step(), 0)
    assert document.undo_stack.undo_text == strings.ACTION_ORGANIZE.replace("&", "")
    document.undo_stack.undo()
    assert xs(scene, CUT, WELD, PAINT) == [800, 400, 0]


def test_automatic_layout_follows_every_change(
    scene: NodeScene, document: Document
) -> None:
    scene.set_automatic_layout(True)

    assert document.project.layout_mode is LayoutMode.AUTOMATIC
    assert xs(scene, CUT, WELD, PAINT) == [0, column_step(), 2 * column_step()]
    assert document.project.positions[CUT.id] == Position(800, 300)  # kept

    document.undo_stack.push(AddDependency(Dependency(CUT.id, PAINT.id)))
    document.undo_stack.push(AddOperation(Operation("Drill")))
    assert scene.node_count == 4
    assert xs(scene, CUT, WELD, PAINT) == [0, column_step(), 2 * column_step()]


def test_nodes_cannot_be_moved_by_hand_in_automatic_layout(
    scene: NodeScene,
) -> None:
    flag = QGraphicsItem.GraphicsItemFlag.ItemIsMovable
    assert scene.item(CUT.id).flags() & flag

    scene.set_automatic_layout(True)

    assert not scene.item(CUT.id).flags() & flag
    scene.select_operations([CUT.id, WELD.id])
    assert not scene.can_align_selection()
    assert not scene.can_organize()


def test_leaving_automatic_layout_keeps_the_computed_positions(
    scene: NodeScene, document: Document
) -> None:
    scene.set_automatic_layout(True)
    shown = xs(scene, CUT, WELD, PAINT)

    scene.set_automatic_layout(False)

    assert document.project.layout_mode is LayoutMode.MANUAL
    assert xs(scene, CUT, WELD, PAINT) == shown
    assert document.project.positions[PAINT.id].x == shown[2]
    assert scene.item(CUT.id).flags() & QGraphicsItem.GraphicsItemFlag.ItemIsMovable
    document.undo_stack.undo()
    assert document.project.layout_mode.value == "automatic"
    assert document.project.positions[PAINT.id] == Position(0, 200)


def test_frame_encloses_its_laid_out_content(
    scene: NodeScene, document: Document
) -> None:
    stack = document.undo_stack
    stack.push(RemoveDependency(Dependency(CUT.id, WELD.id)))
    group = group_operations(stack, [WELD.id, PAINT.id]).id
    stack.push(AddDependency(Dependency(CUT.id, group)))
    scene.set_automatic_layout(True)

    frame = scene.item(group).sceneBoundingRect()
    weld = scene.item(WELD.id).sceneBoundingRect()
    paint = scene.item(PAINT.id).sceneBoundingRect()
    cut = scene.item(CUT.id).sceneBoundingRect()
    assert frame.contains(weld) and frame.contains(paint)
    assert frame.left() == pytest.approx(cut.right() + LAYOUT_METRICS.column_gap)
    assert weld.top() == paint.top()
    assert frame.center().y() == pytest.approx(cut.center().y())


def test_arrange_menu_has_the_layout_mode_and_organize(scene: NodeScene) -> None:
    menu = QMenu()
    scene.fill_arrange_menu(menu)
    actions = {a.text(): a for a in menu.actions() if not a.isSeparator()}

    automatic = actions[strings.ACTION_AUTOMATIC_LAYOUT]
    assert automatic.isCheckable() and not automatic.isChecked()
    assert actions[strings.ACTION_ORGANIZE].isEnabled()

    automatic.trigger()

    assert scene.is_manual_layout is False
    menu = QMenu()
    scene.fill_arrange_menu(menu)
    actions = {a.text(): a for a in menu.actions() if not a.isSeparator()}
    assert actions[strings.ACTION_AUTOMATIC_LAYOUT].isChecked()
    assert not actions[strings.ACTION_ORGANIZE].isEnabled()
    assert not actions[Alignment.LEFT.text].isEnabled()
