"""Tests for linking and unlinking operations with the mouse in the node editor."""

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QCursor, QKeyEvent, QMouseEvent, QPainterPath
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    RemoveDependency,
    group_operations,
    move_operations,
    set_group_collapsed,
)
from baby_plm.domain import Dependency, Operation, OperationId, Position
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.node_editor import NodeScene, NodeView, style
from baby_plm.ui.node_editor.edge_item import MAX_BEND_WIDTH, arrow_head, link_path
from baby_plm.ui.node_editor.operation_item import (
    LinkHighlight,
    OperationItem,
    PortSide,
)
from baby_plm.ui.prompts import SaveChoice
from tests.ui.test_main_window import FakePrompts
from tests.ui.test_node_editor import send_mouse

DRILL = Operation("Drill")
CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")

Press = QEvent.Type.MouseButtonPress
Move = QEvent.Type.MouseMove
Release = QEvent.Type.MouseButtonRelease
Left = Qt.MouseButton.LeftButton


@pytest.fixture
def document() -> Document:
    """Drill -> [Cut -> Weld] -> Paint, the group being expanded."""
    document = Document.new()
    stack = document.undo_stack
    stack.push(AddOperation(DRILL, Position(-300, 0)))
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(300, 0)))
    stack.push(AddOperation(PAINT, Position(600, 200)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    group = group_operations(stack, [CUT.id, WELD.id])
    for upstream, downstream in ((DRILL.id, group.id), (group.id, PAINT.id)):
        stack.push(AddDependency(Dependency(upstream, downstream)))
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
    view.resize(1400, 700)
    view.show()
    view.fit_all()
    return view


def port_point(
    view: NodeView, item: OperationItem, side: PortSide = PortSide.OUTPUT
) -> QPoint:
    return view.mapFromScene(item.port(side).scenePos())


def hover(view: NodeView, point: QPoint) -> None:
    """Move the mouse without any button pressed."""
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(point),
        QPointF(point),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), event)


def center_point(view: NodeView, item: OperationItem) -> QPoint:
    return view.mapFromScene(item.center())


def start_link(
    view: NodeView,
    source: OperationItem,
    to: QPoint,
    side: PortSide = PortSide.OUTPUT,
) -> None:
    """Hover ``source``, press on its port and move to ``to``, without releasing."""
    viewport = view.viewport()
    hover(view, center_point(view, source))
    start = port_point(view, source, side)
    hover(view, start)
    send_mouse(viewport, Press, start, Left)
    send_mouse(viewport, Move, start + QPoint(0, 20), Qt.MouseButton.NoButton)
    send_mouse(viewport, Move, to, Qt.MouseButton.NoButton)


def drag_link(
    view: NodeView,
    source: OperationItem,
    to: QPoint,
    side: PortSide = PortSide.OUTPUT,
) -> None:
    start_link(view, source, to, side)
    send_mouse(view.viewport(), Release, to, Left)


# Linking


def test_drag_from_port_to_node_links_operations(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    drag_link(view, scene.node(DRILL.id), center_point(view, scene.node(PAINT.id)))

    assert document.project.dependencies[-1] == Dependency(DRILL.id, PAINT.id)
    assert document.undo_stack.undo_text == "Relier les opérations"
    assert not scene.is_linking
    assert scene.edge(Dependency(DRILL.id, PAINT.id)) is not None


def test_link_is_one_undo_entry(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    before = document.project.dependencies

    drag_link(view, scene.node(DRILL.id), center_point(view, scene.node(PAINT.id)))
    document.undo_stack.undo()

    assert document.project.dependencies == before
    assert document.is_modified is False


def test_drag_from_port_does_not_move_or_select(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    drill = scene.node(DRILL.id)
    position = drill.pos()

    drag_link(view, drill, view.mapFromScene(QPointF(-300, 400)))

    assert drill.pos() == position
    assert not drill.isSelected()
    assert not document.is_modified


def test_drop_on_empty_space_does_nothing(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    drag_link(view, scene.node(DRILL.id), view.mapFromScene(QPointF(-300, 400)))

    assert not document.is_modified
    assert not scene.is_linking


def test_valid_target_is_outlined_in_green(view: NodeView, scene: NodeScene) -> None:
    paint = scene.node(PAINT.id)

    start_link(view, scene.node(DRILL.id), center_point(view, paint))

    assert scene.is_linking
    assert paint.highlight is LinkHighlight.VALID
    send_mouse(view.viewport(), Move, view.mapFromScene(QPointF(-300, 400)), Left)
    assert paint.highlight is None


def test_cycle_is_outlined_in_red_and_refused(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    drill = scene.node(DRILL.id)
    target = center_point(view, drill)

    start_link(view, scene.node(PAINT.id), target)

    assert drill.highlight is LinkHighlight.INVALID
    send_mouse(view.viewport(), Release, target, Left)
    assert not document.is_modified
    assert drill.highlight is None


def test_duplicate_is_refused(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    weld = scene.node(WELD.id)

    start_link(view, scene.node(CUT.id), center_point(view, weld))

    assert weld.highlight is LinkHighlight.INVALID
    send_mouse(view.viewport(), Release, center_point(view, weld), Left)
    assert not document.is_modified


def test_source_itself_is_not_outlined(view: NodeView, scene: NodeScene) -> None:
    drill = scene.node(DRILL.id)

    start_link(view, drill, center_point(view, drill))

    assert drill.highlight is None


def test_escape_cancels_the_link(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    paint = scene.node(PAINT.id)
    start_link(view, scene.node(DRILL.id), center_point(view, paint))

    QApplication.sendEvent(
        view.viewport(),
        QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier
        ),
    )
    send_mouse(view.viewport(), Release, center_point(view, paint), Left)

    assert not scene.is_linking
    assert paint.highlight is None
    assert not document.is_modified


def test_drag_from_input_port_links_the_other_way(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    saw = Operation("Saw")
    document.undo_stack.push(AddOperation(saw, Position(-300, 300)))

    drag_link(
        view,
        scene.node(DRILL.id),
        center_point(view, scene.node(saw.id)),
        PortSide.INPUT,
    )

    assert document.project.dependencies[-1] == Dependency(saw.id, DRILL.id)
    assert document.undo_stack.undo_text == "Relier les opérations"


def test_reverse_drag_refuses_a_cycle(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    paint = scene.node(PAINT.id)

    # Paint -> Drill would close Drill -> Cut -> Weld -> Paint.
    start_link(view, scene.node(DRILL.id), center_point(view, paint), PortSide.INPUT)

    assert paint.highlight is LinkHighlight.INVALID
    send_mouse(view.viewport(), Release, center_point(view, paint), Left)
    assert not document.is_modified


def test_preview_snaps_to_the_input_port_of_a_valid_target(
    view: NodeView, scene: NodeScene
) -> None:
    paint = scene.node(PAINT.id)

    start_link(view, scene.node(DRILL.id), center_point(view, paint))

    preview = scene.link_preview
    assert preview is not None
    start, end = curve_ends(preview.path())
    assert start == scene.node(DRILL.id).output_port.scenePos()
    assert end == paint.input_port.scenePos()


# Links and groups


def test_link_to_an_expanded_group_links_the_group(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    frame = scene.frame(group)
    title = view.mapFromScene(frame.mapToScene(frame.title_rect().center()))

    drag_link(view, scene.node(PAINT.id), title)

    # Paint follows the group: a cycle.
    assert not document.is_modified
    document.undo_stack.push(RemoveDependency(Dependency(DRILL.id, group)))
    drag_link(view, scene.node(DRILL.id), title)
    assert document.project.dependencies[-1] == Dependency(DRILL.id, group)


def test_link_from_a_group_to_its_content_is_refused(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    cut = scene.node(CUT.id)

    start_link(view, scene.frame(group), center_point(view, cut))

    assert cut.highlight is LinkHighlight.INVALID
    send_mouse(view.viewport(), Release, center_point(view, cut), Left)
    assert not document.is_modified


def test_link_across_levels_is_refused(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    weld = scene.node(WELD.id)
    target = center_point(view, weld)

    start_link(view, scene.node(DRILL.id), target)

    assert weld.highlight is LinkHighlight.INVALID
    assert scene.link_message() == "Relier plutôt le groupe « Nouveau groupe »"
    send_mouse(view.viewport(), Release, target, Left)
    assert not document.is_modified


def test_link_from_a_collapsed_group(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    set_group_collapsed(document.undo_stack, group, True, Position(0, 0))
    drill = Operation("Drill again")
    document.undo_stack.push(AddOperation(drill, Position(300, 300)))

    drag_link(view, scene.node(group), center_point(view, scene.node(drill.id)))

    assert document.project.dependencies[-1] == Dependency(group, drill.id)


# Port visibility


def ports_visible(item: OperationItem) -> bool:
    return item.input_port.isVisible() and item.output_port.isVisible()


def test_ports_are_hidden_until_the_item_is_hovered(
    view: NodeView, scene: NodeScene
) -> None:
    drill, paint = scene.node(DRILL.id), scene.node(PAINT.id)
    assert not ports_visible(drill)

    hover(view, center_point(view, drill))

    assert ports_visible(drill)
    assert not ports_visible(paint)
    hover(view, center_point(view, paint))
    assert not ports_visible(drill)


def test_hidden_port_is_not_clickable(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    hover(view, view.mapFromScene(QPointF(-300, 400)))
    drill = scene.node(DRILL.id)
    outside = view.mapFromScene(drill.output_port.scenePos() + QPointF(6, 0))

    send_mouse(view.viewport(), Press, outside, Left)

    assert not scene.is_linking
    send_mouse(view.viewport(), Release, outside, Left)


def test_all_ports_are_shown_while_linking(
    view: NodeView, scene: NodeScene, group: OperationId
) -> None:
    paint = scene.node(PAINT.id)

    start_link(view, scene.node(DRILL.id), center_point(view, paint))

    for item in (scene.node(CUT.id), scene.frame(group), paint):
        assert ports_visible(item)
    assert paint.input_port.is_emphasized
    send_mouse(view.viewport(), Release, view.mapFromScene(QPointF(-300, 400)), Left)
    assert not ports_visible(scene.node(CUT.id))
    assert not paint.input_port.is_emphasized


def test_reverse_drag_emphasizes_the_output_port(
    view: NodeView, scene: NodeScene, document: Document
) -> None:
    saw = Operation("Saw")
    document.undo_stack.push(AddOperation(saw, Position(-300, 300)))
    node = scene.node(saw.id)

    start_link(view, scene.node(DRILL.id), center_point(view, node), PortSide.INPUT)

    assert node.output_port.is_emphasized
    assert not node.input_port.is_emphasized


# Ports and arrow geometry


def test_every_item_has_an_input_and_an_output_port(
    scene: NodeScene, group: OperationId
) -> None:
    for item in (scene.node(DRILL.id), scene.frame(group)):
        rect = item.scene_rect()
        assert item.input_port.scenePos() == QPointF(rect.left(), rect.center().y())
        assert item.output_port.scenePos() == QPointF(rect.right(), rect.center().y())


def test_collapsed_group_has_ports(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    set_group_collapsed(document.undo_stack, group, True)
    node = scene.node(group)
    rect = node.scene_rect()

    assert node.input_port.scenePos() == QPointF(rect.left(), rect.center().y())
    assert node.output_port.scenePos() == QPointF(rect.right(), rect.center().y())


def test_frame_ports_follow_its_size(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    move_operations(document.undo_stack, {WELD.id: Position(300, 300)})
    frame = scene.frame(group)
    rect = frame.scene_rect()

    assert frame.output_port.scenePos() == QPointF(rect.right(), rect.center().y())


def curve_ends(path: QPainterPath) -> tuple[QPointF, QPointF]:
    """Start and end of the Bézier curve of an arrow (before its head)."""
    start = path.elementAt(0)
    end = path.elementAt(path.elementCount() - 1)
    return QPointF(start.x, start.y), QPointF(end.x, end.y)


def test_arrow_goes_from_output_port_to_input_port(
    scene: NodeScene, group: OperationId
) -> None:
    for dependency in (Dependency(CUT.id, WELD.id), Dependency(DRILL.id, group)):
        edge = scene.edge(dependency)
        start, end = curve_ends(edge.path())
        assert start == edge.source.output_port.scenePos()
        assert end == edge.target.input_port.scenePos()


def test_arrow_follows_a_moved_node(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    move_operations(document.undo_stack, {PAINT.id: Position(-600, 400)})
    edge = scene.edge(Dependency(group, PAINT.id))

    start, end = curve_ends(edge.path())

    assert end == scene.node(PAINT.id).input_port.scenePos()
    assert end.x() < start.x()  # going backwards


def test_arrow_head_points_into_the_input_port() -> None:
    head = arrow_head(QPointF(-200, 100))
    points = [head.at(i) for i in range(head.size())]

    tip = QPointF(-200 - style.PORT_RADIUS, 100)
    assert tip in points
    assert all(p.x() <= tip.x() + 0.01 for p in points)


# Selecting and deleting arrows


def edge_point(view: NodeView, scene: NodeScene, dependency: Dependency) -> QPoint:
    path = scene.edge(dependency).path()
    return view.mapFromScene(path.pointAtPercent(0.3))


def test_click_selects_an_arrow(
    view: NodeView, scene: NodeScene, group: OperationId
) -> None:
    dependency = Dependency(group, PAINT.id)
    point = edge_point(view, scene, dependency)

    send_mouse(view.viewport(), Press, point, Left)
    send_mouse(view.viewport(), Release, point, Left)

    assert scene.edge(dependency).isSelected()
    assert scene.selected_dependencies() == [dependency]
    assert scene.selected_operation_ids() == []
    assert scene.has_selection()


def test_click_near_an_arrow_selects_it(
    view: NodeView, scene: NodeScene, group: OperationId
) -> None:
    dependency = Dependency(group, PAINT.id)
    point = edge_point(view, scene, dependency) + QPoint(0, 4)

    send_mouse(view.viewport(), Press, point, Left)

    assert scene.edge(dependency).isSelected()


def test_rubber_band_selects_nodes_but_not_arrows(
    view: NodeView, scene: NodeScene
) -> None:
    hover(view, view.mapFromScene(QPointF(-400, -200)))
    corner = view.mapFromScene(QPointF(-400, -200))
    end = view.mapFromScene(QPointF(1000, 500))

    send_mouse(view.viewport(), Press, corner, Left)
    send_mouse(view.viewport(), Move, end, Qt.MouseButton.NoButton)
    send_mouse(view.viewport(), Release, end, Left)

    assert DRILL.id in scene.selected_operation_ids()
    assert scene.selected_dependencies() == []


def test_set_selected_cannot_select_an_arrow(
    scene: NodeScene, group: OperationId
) -> None:
    edge = scene.edge(Dependency(group, PAINT.id))

    edge.setSelected(True)

    assert not edge.isSelected()
    edge.select()
    assert edge.isSelected()


def test_delete_selected_arrow(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    dependency = Dependency(group, PAINT.id)
    scene.edge(dependency).select()

    scene.delete_selection()

    assert dependency not in document.project.dependencies
    assert document.undo_stack.undo_text == "Délier les opérations"
    document.undo_stack.undo()
    assert dependency in document.project.dependencies


def test_delete_arrows_and_operations_together(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    before = document.project.dependencies
    scene.edge(Dependency(group, PAINT.id)).select()
    scene.node(DRILL.id).setSelected(True)

    scene.delete_selection()

    assert DRILL.id not in document.project.operations
    assert document.project.dependencies == (Dependency(CUT.id, WELD.id),)
    document.undo_stack.undo()
    assert document.project.dependencies == before
    assert DRILL.id in document.project.operations


def test_delete_action_follows_arrow_selection(qtbot: QtBot) -> None:
    window = MainWindow(prompts=FakePrompts(save_choice=SaveChoice.DISCARD))
    qtbot.addWidget(window)
    stack = window.document.undo_stack
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(300, 0)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    assert not window.delete_action.isEnabled()

    window.node_scene.edge(Dependency(CUT.id, WELD.id)).select()

    assert window.delete_action.isEnabled()
    window.delete_action.trigger()
    assert window.document.project.dependencies == ()


def test_long_link_goes_straight_along_its_row_before_bending() -> None:
    start, end = QPointF(0, 100), QPointF(3 * MAX_BEND_WIDTH, 0)

    path = link_path(start, end)

    bend_start = QPointF(end.x() - MAX_BEND_WIDTH, start.y())
    assert path.pointAtPercent(0.1).y() == pytest.approx(start.y())
    assert path.elementAt(1).x == pytest.approx(bend_start.x())
    assert path.elementAt(1).y == pytest.approx(bend_start.y())
    assert path.currentPosition() == end


# Inserting an operation on an arrow


def inserted(
    document: Document, upstream: OperationId, downstream: OperationId
) -> OperationId:
    """The operation inserted between ``upstream`` and ``downstream``."""
    project = document.project
    assert Dependency(upstream, downstream) not in project.dependencies
    (new,) = set(project.successors(upstream)) & set(project.predecessors(downstream))
    return new


def test_double_click_on_an_arrow_inserts_an_operation(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    point = edge_point(view, scene, Dependency(group, PAINT.id))
    center = view.mapToScene(point)

    send_mouse(view.viewport(), QEvent.Type.MouseButtonDblClick, point, Left)

    new = inserted(document, group, PAINT.id)
    assert document.project.parent_of(new) is None
    assert scene.selected_operation_ids() == [new]
    assert scene.node(new).center() == center
    assert document.undo_stack.undo_text == "Insérer une opération"
    document.undo_stack.undo()
    assert Dependency(group, PAINT.id) in document.project.dependencies
    assert not document.is_modified


def test_double_click_on_an_arrow_in_a_group_inserts_in_the_group(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    point = edge_point(view, scene, Dependency(CUT.id, WELD.id))

    send_mouse(view.viewport(), QEvent.Type.MouseButtonDblClick, point, Left)

    new = inserted(document, CUT.id, WELD.id)
    assert document.project.parent_of(new) == group
    assert scene.node(new).parentItem() is scene.frame(group)


def test_arrow_menu_inserts_an_operation(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    edge = scene.edge(Dependency(group, PAINT.id))
    position = edge.path().pointAtPercent(0.4)
    menu = QMenu()

    scene.fill_edge_menu(menu, edge, position)
    actions = [a for a in menu.actions() if not a.isSeparator()]
    assert [a.text() for a in actions] == [
        "&Insérer une opération",
        "&Lien principal",
        "&Supprimer",
    ]
    actions[0].trigger()

    new = inserted(document, group, PAINT.id)
    assert scene.node(new).center() == position


@pytest.fixture
def window(qtbot: QtBot) -> MainWindow:
    """Cut -> Weld, far apart, in a shown window."""
    window = MainWindow(prompts=FakePrompts(save_choice=SaveChoice.DISCARD))
    qtbot.addWidget(window)
    stack = window.document.undo_stack
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(600, 0)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    window.resize(1200, 700)
    window.show()
    window.node_view.fit_all()
    return window


def put_mouse(monkeypatch: pytest.MonkeyPatch, window: MainWindow, at: QPoint) -> None:
    viewport = window.node_view.viewport()
    monkeypatch.setattr(QCursor, "pos", lambda: viewport.mapToGlobal(at))


def test_insert_key_over_an_arrow_inserts_under_the_mouse(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = window.node_scene
    point = edge_point(window.node_view, scene, Dependency(CUT.id, WELD.id))
    put_mouse(monkeypatch, window, point)

    window.new_operation_action.trigger()

    new = inserted(window.document, CUT.id, WELD.id)
    assert scene.node(new).center() == window.node_view.mapToScene(point)


def test_insert_key_with_a_selected_arrow_inserts_in_its_middle(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = window.node_scene
    edge = scene.edge(Dependency(CUT.id, WELD.id))
    middle = edge.path().pointAtPercent(0.5)
    edge.select()
    put_mouse(monkeypatch, window, QPoint(-50, -50))  # outside the view

    window.new_operation_action.trigger()

    new = inserted(window.document, CUT.id, WELD.id)
    assert scene.node(new).center() == middle
    assert scene.selected_operation_ids() == [new]


def test_insert_key_elsewhere_creates_an_unlinked_operation(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    put_mouse(monkeypatch, window, QPoint(5, 5))

    window.new_operation_action.trigger()

    project = window.document.project
    assert len(project.operations) == 3
    assert project.dependencies == (Dependency(CUT.id, WELD.id),)


def test_arrow_menu_marks_the_main_link(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    dependency = Dependency(group, PAINT.id)
    edge = scene.edge(dependency)
    menu = QMenu()
    scene.fill_edge_menu(menu, edge, edge.path().pointAtPercent(0.5))
    main = next(a for a in menu.actions() if a.text() == "&Lien principal")
    assert not main.isChecked()

    main.trigger()

    assert document.project.is_main_link(dependency)
    assert edge.is_main
    assert document.undo_stack.undo_text == "Définir le lien principal"
    document.undo_stack.undo()
    assert not scene.edge(dependency).is_main
