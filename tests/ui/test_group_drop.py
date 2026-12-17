"""Tests for dropping operations into a group in the node editor."""

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    RemoveDependency,
    group_operations,
    set_group_collapsed,
)
from baby_plm.domain import Dependency, Operation, OperationId, Position
from baby_plm.ui.node_editor import NodeScene, NodeView
from baby_plm.ui.node_editor.operation_item import LinkHighlight
from tests.ui.test_node_editor import send_mouse

DRILL = Operation("Drill")
CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")

INSIDE_FRAME = QPointF(240, 32)
"""Empty point of the group's frame, between Cut and Weld."""


@pytest.fixture
def document() -> Document:
    """Drill, [Cut, Weld] -> Paint: the group is expanded."""
    document = Document.new()
    stack = document.undo_stack
    stack.push(AddOperation(DRILL, Position(-300, 200)))
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(300, 0)))
    stack.push(AddOperation(PAINT, Position(600, 200)))
    group = group_operations(stack, [CUT.id, WELD.id])
    stack.push(AddDependency(Dependency(group.id, PAINT.id)))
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
def view(qtbot: QtBot, scene: NodeScene) -> NodeView:
    view = NodeView(scene)
    qtbot.addWidget(view)
    view.resize(1400, 800)
    view.show()
    view.reset_zoom()
    view.centerOn(QPointF(150, 100))
    return view


def press_and_move(
    view: NodeView, scene: NodeScene, operation: OperationId, to: QPointF
) -> None:
    """Press on the operation's item and drag the mouse to ``to``."""
    start = view.mapFromScene(scene.item(operation).center())
    viewport = view.viewport()
    send_mouse(viewport, QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    send_mouse(
        viewport, QEvent.Type.MouseMove, view.mapFromScene(to), Qt.MouseButton.NoButton
    )


def release(view: NodeView, at: QPointF) -> None:
    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonRelease,
        view.mapFromScene(at),
        Qt.MouseButton.LeftButton,
    )


def test_dragging_over_a_group_outlines_it_in_green(
    view: NodeView, scene: NodeScene, group: OperationId
) -> None:
    press_and_move(view, scene, DRILL.id, INSIDE_FRAME)

    assert scene.frame(group).highlight is LinkHighlight.VALID
    assert scene.drop_group == group
    assert scene.drop_message == ""


def test_dropping_into_an_expanded_group(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    press_and_move(view, scene, DRILL.id, INSIDE_FRAME)
    dropped = scene.node(DRILL.id).scenePos()

    release(view, INSIDE_FRAME)

    project = document.project
    assert project.parent_of(DRILL.id) == group
    assert project.positions[DRILL.id] == Position(dropped.x(), dropped.y())
    frame = scene.frame(group)
    node = scene.node(DRILL.id)
    assert node.parentItem() is frame
    assert node.scenePos() == dropped
    assert frame.scene_rect().contains(node.scene_rect())
    assert frame.highlight is None
    assert document.undo_stack.undo_text == "Ajouter au groupe"
    document.undo_stack.undo()
    assert project.parent_of(DRILL.id) is None
    assert project.positions[DRILL.id] == Position(-300, 200)
    assert document.undo_stack.is_clean


def test_dropping_into_a_collapsed_group_hides_the_operation(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    set_group_collapsed(document.undo_stack, group, True, Position(0, 0))
    target = scene.node(group).center()

    press_and_move(view, scene, DRILL.id, target)
    assert scene.node(group).highlight is LinkHighlight.VALID
    dropped = scene.node(DRILL.id).scenePos()
    release(view, target)

    assert document.project.parent_of(DRILL.id) == group
    assert not scene.is_shown(DRILL.id)
    assert document.project.positions[DRILL.id] == Position(dropped.x(), dropped.y())


def test_refused_group_is_outlined_in_red_and_only_moves(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    press_and_move(view, scene, PAINT.id, INSIDE_FRAME)

    assert scene.frame(group).highlight is LinkHighlight.INVALID
    assert scene.drop_group is None
    assert scene.drop_message
    release(view, INSIDE_FRAME)

    assert document.project.parent_of(PAINT.id) is None
    assert document.project.positions[PAINT.id] != Position(600, 200)
    assert scene.frame(group).highlight is None
    assert scene.drop_message == ""


def test_moving_inside_its_own_group_is_a_plain_move(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    to = scene.node(CUT.id).center() + QPointF(0, 60)

    press_and_move(view, scene, CUT.id, to)
    assert scene.frame(group).highlight is None
    release(view, to)

    assert document.project.parent_of(CUT.id) == group
    assert document.undo_stack.undo_text == "Déplacer l'opération"


def test_dropping_into_a_nested_group(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    inner = group_operations(document.undo_stack, [WELD.id]).id
    to = scene.frame(inner).scene_rect().topLeft() + QPointF(20, 10)

    press_and_move(view, scene, CUT.id, to)
    assert scene.frame(inner).highlight is LinkHighlight.VALID
    assert scene.frame(group).highlight is None
    release(view, to)

    assert document.project.parent_of(CUT.id) == inner
    assert document.project.parent_of(inner) == group


def test_dropping_several_operations_is_one_history_entry(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    other = Operation("Other")
    document.undo_stack.push(AddOperation(other, Position(-300, 400)))
    document.undo_stack.set_clean()
    scene.node(other.id).setSelected(True)
    scene.node(DRILL.id).setSelected(True)

    press_and_move(view, scene, DRILL.id, INSIDE_FRAME)
    release(view, INSIDE_FRAME)

    project = document.project
    assert project.children_of(group) == (CUT.id, WELD.id, DRILL.id, other.id)
    document.undo_stack.undo()
    assert document.undo_stack.is_clean


def unlink_paint(document: Document, group: OperationId) -> None:
    """Remove Group -> Paint, so that Paint can enter another group alone."""
    document.undo_stack.push(RemoveDependency(Dependency(group, PAINT.id)))
    document.undo_stack.set_clean()


def test_dragging_over_an_operation_outlines_it_in_green(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    unlink_paint(document, group)
    press_and_move(view, scene, PAINT.id, scene.node(DRILL.id).center())

    assert scene.node(DRILL.id).highlight is LinkHighlight.VALID
    assert scene.drop_group == DRILL.id


def test_dropping_on_an_operation_makes_it_a_group(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    unlink_paint(document, group)
    target = scene.node(DRILL.id).center()

    press_and_move(view, scene, PAINT.id, target)
    dropped = scene.node(PAINT.id).scenePos()
    release(view, target)

    project = document.project
    assert project.children_of(DRILL.id) == (PAINT.id,)
    frame = scene.frame(DRILL.id)
    node = scene.node(PAINT.id)
    assert node.parentItem() is frame
    assert node.scenePos() == dropped
    assert document.undo_stack.undo_text == "Ajouter au groupe"
    document.undo_stack.undo()
    assert not project.is_group(DRILL.id)
    assert scene.node(DRILL.id).highlight is None
    assert document.undo_stack.is_clean


def test_operation_linked_to_the_target_is_refused(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    document.undo_stack.push(AddDependency(Dependency(DRILL.id, PAINT.id)))
    target = scene.node(PAINT.id).center()

    press_and_move(view, scene, DRILL.id, target)

    assert scene.node(PAINT.id).highlight is LinkHighlight.INVALID
    assert scene.drop_group is None
    assert scene.drop_message


def test_dropping_a_linked_operation_lifts_its_links(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    target = scene.node(DRILL.id).center()

    press_and_move(view, scene, PAINT.id, target)
    assert scene.node(DRILL.id).highlight is LinkHighlight.VALID
    release(view, target)

    assert document.project.children_of(DRILL.id) == (PAINT.id,)
    assert document.project.dependencies == (Dependency(group, DRILL.id),)
    assert scene.edge(Dependency(group, DRILL.id)).target is scene.frame(DRILL.id)
