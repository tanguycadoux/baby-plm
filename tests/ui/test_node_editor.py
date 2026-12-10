"""Tests for the node editor scene and view."""

from dataclasses import replace
from datetime import timedelta

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    RemoveDependency,
    RemoveOperation,
    UpdateOperation,
)
from baby_plm.domain import ASSEMBLY, Dependency, Operation, Position
from baby_plm.ui.node_editor import NodeScene, NodeView
from baby_plm.ui.node_editor.scene import default_position
from baby_plm.ui.node_editor.view import MAX_ZOOM, MIN_ZOOM

CUT = Operation("Cut", estimated_duration=timedelta(hours=1), resource="Saw")
WELD = Operation("Weld")


@pytest.fixture
def document() -> Document:
    document = Document.new()
    document.undo_stack.push(AddOperation(CUT, Position(0, 0)))
    document.undo_stack.push(AddOperation(WELD, Position(300, 0)))
    document.undo_stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    document.undo_stack.set_clean()
    return document


@pytest.fixture
def scene(qtbot: QtBot, document: Document) -> NodeScene:
    scene = NodeScene()
    scene.set_document(document)
    return scene


@pytest.fixture
def view(qtbot: QtBot, scene: NodeScene) -> NodeView:
    view = NodeView(scene)
    qtbot.addWidget(view)
    view.resize(800, 600)
    view.show()
    return view


def node_position(scene: NodeScene, operation: Operation) -> tuple[float, float]:
    pos = scene.node(operation.id).pos()
    return pos.x(), pos.y()


# Synchronization with the document


def test_scene_shows_operations_and_dependencies(scene: NodeScene) -> None:
    assert scene.node_count == 2
    assert scene.edge_count == 1
    assert node_position(scene, WELD) == (300, 0)
    edge = scene.edge(Dependency(CUT.id, WELD.id))
    assert edge.source is scene.node(CUT.id)
    assert edge.target is scene.node(WELD.id)


def test_operation_without_position_is_placed_on_a_grid(
    scene: NodeScene, document: Document
) -> None:
    paint = Operation("Paint")
    document.undo_stack.push(AddOperation(paint))

    expected = default_position(2)
    assert node_position(scene, paint) == (expected.x, expected.y)
    assert paint.id not in document.project.positions


def test_scene_follows_commands_and_undo(scene: NodeScene, document: Document) -> None:
    document.undo_stack.push(RemoveOperation(CUT.id))

    assert scene.node_count == 1
    assert scene.edge_count == 0

    document.undo_stack.undo()

    assert scene.node_count == 2
    assert scene.edge_count == 1


def test_scene_follows_dependency_changes(scene: NodeScene, document: Document) -> None:
    document.undo_stack.push(RemoveDependency(Dependency(CUT.id, WELD.id)))

    assert scene.edge_count == 0


def test_node_shows_updated_operation(scene: NodeScene, document: Document) -> None:
    renamed = Operation("Laser cut", id=CUT.id)

    document.undo_stack.push(UpdateOperation(renamed))

    assert scene.node(CUT.id).operation.label == "Laser cut"


def test_new_document_replaces_items(scene: NodeScene) -> None:
    scene.set_document(Document.new())

    assert scene.node_count == 0
    assert scene.edge_count == 0
    assert scene.items() == []


def test_detached_scene_ignores_old_document(
    scene: NodeScene, document: Document
) -> None:
    scene.set_document(Document.new())

    document.undo_stack.push(AddOperation(Operation("Paint")))

    assert scene.node_count == 0


# Moves


def test_moving_a_node_pushes_one_command(scene: NodeScene, document: Document) -> None:
    scene.node(CUT.id).setPos(50, 80)
    scene.commit_moves()

    assert document.project.positions[CUT.id] == Position(50, 80)
    assert document.undo_stack.undo_text == "Déplacer l'opération"
    assert document.is_modified


def test_moving_several_nodes_is_one_history_entry(
    scene: NodeScene, document: Document
) -> None:
    scene.node(CUT.id).setPos(10, 10)
    scene.node(WELD.id).setPos(400, 10)
    scene.commit_moves()

    assert document.undo_stack.undo_text == "Déplacer les opérations"
    document.undo_stack.undo()
    assert node_position(scene, CUT) == (0, 0)
    assert node_position(scene, WELD) == (300, 0)
    assert not document.is_modified


def test_click_without_move_pushes_nothing(
    scene: NodeScene, document: Document
) -> None:
    scene.commit_moves()

    assert not document.is_modified
    assert document.undo_stack.undo_text == "Relier les opérations"


def test_undo_move_puts_node_back(scene: NodeScene, document: Document) -> None:
    scene.node(CUT.id).setPos(50, 80)
    scene.commit_moves()

    document.undo_stack.undo()

    assert node_position(scene, CUT) == (0, 0)


def test_edge_follows_moved_node(scene: NodeScene) -> None:
    edge = scene.edge(Dependency(CUT.id, WELD.id))
    before = edge.path().boundingRect()

    scene.node(WELD.id).setPos(300, 400)

    assert edge.path().boundingRect() != before


def test_drag_with_the_mouse_moves_the_node(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    view.reset_zoom()
    start = view.mapFromScene(scene.node(CUT.id).center())
    end = start + QPoint(40, 30)
    viewport = view.viewport()

    send_mouse(viewport, QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    send_mouse(viewport, QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton)
    send_mouse(viewport, QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton)

    assert document.project.positions[CUT.id] == Position(40, 30)


def drag_by(view: NodeView, start: QPoint, offset: QPoint) -> None:
    """Press at ``start``, move by ``offset`` and release there."""
    viewport = view.viewport()
    end = start + offset
    send_mouse(viewport, QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    send_mouse(viewport, QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton)
    send_mouse(viewport, QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton)


def test_drag_right_after_a_double_click_is_recorded(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    view.reset_zoom()
    start = view.mapFromScene(scene.node(CUT.id).center())
    end = start + QPoint(40, 30)
    viewport = view.viewport()
    left = Qt.MouseButton.LeftButton

    send_mouse(viewport, QEvent.Type.MouseButtonPress, start, left)
    send_mouse(viewport, QEvent.Type.MouseButtonRelease, start, left)
    send_mouse(viewport, QEvent.Type.MouseButtonDblClick, start, left)
    send_mouse(viewport, QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton)
    send_mouse(viewport, QEvent.Type.MouseButtonRelease, end, left)

    assert document.project.positions[CUT.id] == Position(40, 30)
    document.undo_stack.push(UpdateOperation(replace(WELD, label="Welding")))
    assert node_position(scene, CUT) == (40, 30)


def test_interrupted_drag_does_not_make_the_next_one_jump(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    view.reset_zoom()
    viewport = view.viewport()
    start = view.mapFromScene(scene.node(CUT.id).center())
    send_mouse(viewport, QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    send_mouse(
        viewport, QEvent.Type.MouseMove, start + QPoint(10, 10), Qt.MouseButton.NoButton
    )
    scene.node(CUT.id).ungrabMouse()  # the release never reaches it

    drag_by(view, view.mapFromScene(scene.node(WELD.id).center()), QPoint(40, 30))

    assert document.project.positions[WELD.id] == Position(340, 30)


def send_mouse(
    widget: object, kind: QEvent.Type, pos: QPoint, button: Qt.MouseButton
) -> None:
    buttons = (
        Qt.MouseButton.LeftButton
        if kind != QEvent.Type.MouseButtonRelease
        else Qt.MouseButton.NoButton
    )
    event = QMouseEvent(
        kind,
        QPointF(pos),
        QPointF(pos),
        button,
        buttons,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)  # type: ignore[arg-type]


# Geometry


# View


def test_zoom_in_and_out(view: NodeView) -> None:
    view.zoom_in()
    assert view.zoom > 1

    view.reset_zoom()
    view.zoom_out()
    assert view.zoom < 1


def test_zoom_is_clamped(view: NodeView) -> None:
    for _ in range(50):
        view.zoom_in()
    assert view.zoom == pytest.approx(MAX_ZOOM)

    for _ in range(100):
        view.zoom_out()
    assert view.zoom == pytest.approx(MIN_ZOOM)


def test_fit_all_shows_every_node(view: NodeView, scene: NodeScene) -> None:
    view.fit_all()

    visible = view.mapToScene(view.viewport().rect()).boundingRect()
    for operation in (CUT, WELD):
        assert visible.contains(scene.node(operation.id).scene_rect())
    assert view.zoom <= 1


def test_narrowing_the_view_keeps_the_scene_in_place(view: NodeView) -> None:
    """A side panel growing must not shift the nodes under the mouse."""
    corner = view.mapToScene(QPoint(0, 0))

    view.resize(view.width() - 100, view.height())

    assert view.mapToScene(QPoint(0, 0)) == corner


def test_fit_all_on_empty_scene_resets_zoom(view: NodeView, scene: NodeScene) -> None:
    scene.set_document(Document.new())
    view.zoom_in()

    view.fit_all()

    assert view.zoom == pytest.approx(1)


# Creation and deletion


def test_create_operation_at_centers_and_selects_it(
    scene: NodeScene, document: Document
) -> None:
    scene.node(CUT.id).setSelected(True)

    operation_id = scene.create_operation_at(QPointF(500, 500))

    assert operation_id is not None
    operation = document.project.get_operation(operation_id)
    assert operation.label == "Nouvelle opération"
    assert scene.node(operation_id).center() == QPointF(500, 500)
    assert scene.selected_operation_ids() == [operation_id]
    assert document.undo_stack.undo_text == "Ajouter l'opération"


def test_double_click_on_background_creates_an_operation(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    point = view.mapFromScene(QPointF(1000, 1000))

    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        point,
        Qt.MouseButton.LeftButton,
    )

    assert len(document.project.operations) == 3


def test_double_click_on_a_node_creates_nothing(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    point = view.mapFromScene(scene.node(CUT.id).center())

    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        point,
        Qt.MouseButton.LeftButton,
    )

    assert len(document.project.operations) == 2


def test_delete_selection_removes_operations_and_dependencies(
    scene: NodeScene, document: Document
) -> None:
    scene.node(CUT.id).setSelected(True)
    scene.node(WELD.id).setSelected(True)

    scene.delete_selection()

    assert document.project.operations == {}
    assert scene.node_count == 0
    assert scene.edge_count == 0
    assert document.undo_stack.undo_text == "Supprimer les opérations"

    document.undo_stack.undo()

    assert scene.node_count == 2
    assert scene.edge_count == 1
    assert not document.is_modified


def test_delete_without_selection_does_nothing(
    scene: NodeScene, document: Document
) -> None:
    scene.delete_selection()

    assert not document.is_modified


# Operation type


def test_type_menu_lists_types_and_checks_the_common_one(scene: NodeScene) -> None:
    scene.node(CUT.id).setSelected(True)
    scene.node(WELD.id).setSelected(True)

    context_menu = QMenu()
    menu = scene.add_type_menu(context_menu)

    actions = menu.actions()
    assert [a.text() for a in actions] == [
        "Fabrication (OP)",
        "Assemblage (ASM)",
        "Logistique (LOG)",
    ]
    assert [a.isChecked() for a in actions] == [True, False, False]


def test_type_menu_sets_the_type_of_the_selection(
    scene: NodeScene, document: Document
) -> None:
    scene.node(CUT.id).setSelected(True)
    scene.node(WELD.id).setSelected(True)
    context_menu = QMenu()
    menu = scene.add_type_menu(context_menu)

    menu.actions()[1].trigger()

    operations = document.project.operations
    assert operations[CUT.id].type_id == ASSEMBLY.id
    assert operations[WELD.id].type_id == ASSEMBLY.id
    assert document.undo_stack.undo_text == "Changer le type"
    document.undo_stack.undo()
    assert not document.is_modified


def test_node_shows_the_duration_but_not_the_resource(scene: NodeScene) -> None:
    assert scene.node(CUT.id).details_text() == "1 h"
    assert scene.node(WELD.id).details_text() == ""


def test_node_shows_long_durations_in_working_days(
    scene: NodeScene, document: Document
) -> None:
    longer = replace(CUT, estimated_duration=timedelta(hours=52))
    document.undo_stack.push(UpdateOperation(longer))

    assert scene.node(CUT.id).details_text() == "1 sem 1 j 4 h"


def test_make_group_selects_the_new_child(scene: NodeScene, document: Document) -> None:
    scene.make_group(CUT.id)

    project = document.project
    (child,) = project.children_of(CUT.id)
    assert scene.frame(CUT.id).isVisible()
    assert scene.selected_operation_ids() == [child]
    assert project.operations[child].label == "Nouvelle opération"


def test_operation_menu_offers_make_group(scene: NodeScene, document: Document) -> None:
    menu = QMenu()
    scene.fill_operation_menu(menu, CUT.id, [CUT.id])

    action = next(a for a in menu.actions() if a.text() == "&Transformer en groupe")
    action.trigger()

    assert document.project.is_group(CUT.id)
