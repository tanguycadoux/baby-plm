"""Tests for groups in the node editor: frames, collapsed nodes and their arrows."""

from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtWidgets import QGraphicsItem
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    RemoveDependency,
    add_operation_images,
    group_operations,
    move_operation_image,
    remove_operation_images,
    set_group_collapsed,
)
from baby_plm.domain import Dependency, Operation, OperationId, Position
from baby_plm.ui.node_editor import NodeScene, NodeView, style
from tests.app.test_operation_images import png
from tests.ui.test_node_editor import send_mouse

DRILL = Operation("Drill")
CUT = Operation("Cut")
WELD = Operation("Weld")
PAINT = Operation("Paint")


@pytest.fixture
def document() -> Document:
    """Drill -> [Cut -> Weld] -> Paint, the group being expanded."""
    document = Document.new()
    stack = document.undo_stack
    stack.push(AddOperation(DRILL, Position(-300, 0)))
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(300, 0)))
    stack.push(AddOperation(PAINT, Position(600, 0)))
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
    view.resize(1200, 600)
    view.show()
    return view


def collapse(document: Document, group: OperationId) -> None:
    set_group_collapsed(document.undo_stack, group, True)


# Expanded groups


def test_expanded_group_is_a_frame_around_its_children(
    scene: NodeScene, group: OperationId
) -> None:
    frame = scene.frame(group)

    assert scene.frame_count == 1
    assert scene.node_count == 4
    for child in (CUT, WELD):
        assert scene.node(child.id).parentItem() is frame
        assert frame.scene_rect().contains(scene.node(child.id).scene_rect())
    assert not frame.scene_rect().intersects(scene.node(PAINT.id).scene_rect())
    title = frame.scene_rect().top() + style.FRAME_TITLE_HEIGHT
    assert scene.node(CUT.id).scene_rect().top() > title


def test_frame_grows_with_its_children(scene: NodeScene, group: OperationId) -> None:
    frame = scene.frame(group)

    scene.node(WELD.id).setPos(300, 400)

    assert frame.scene_rect().contains(scene.node(WELD.id).scene_rect())


def test_moving_a_frame_moves_its_content_in_one_entry(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    group_position = document.project.positions[group]
    scene.frame(group).setPos(10, 50)
    scene.commit_moves()

    positions = document.project.positions
    assert positions[CUT.id] == Position(10, 50)
    assert positions[WELD.id] == Position(310, 50)
    assert positions[group] == Position(group_position.x + 10, group_position.y + 50)
    assert positions[PAINT.id] == Position(600, 0)
    assert document.undo_stack.undo_text == "Déplacer les opérations"
    assert scene.frame(group).pos() == QPointF(0, 0)
    assert scene.node(CUT.id).scenePos() == QPointF(10, 50)

    document.undo_stack.undo()
    assert scene.node(CUT.id).scenePos() == QPointF(0, 0)


def test_dragging_a_frame_with_the_mouse(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    view.reset_zoom()
    frame = scene.frame(group)
    title = frame.mapToScene(frame.title_rect().center())
    start = view.mapFromScene(title)
    end = start + (view.mapFromScene(QPointF(40, 30)) - view.mapFromScene(QPointF()))
    viewport = view.viewport()

    send_mouse(viewport, QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton)
    send_mouse(viewport, QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton)
    send_mouse(viewport, QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton)

    assert document.project.positions[CUT.id] == Position(40, 30)
    assert document.project.positions[WELD.id] == Position(340, 30)


# Collapsing and expanding


def test_collapsed_group_is_a_node_hiding_its_content(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    frame_corner = scene.frame(group).scene_rect().topLeft()

    scene.toggle_collapsed(group)

    assert document.project.is_collapsed(group)
    assert document.is_modified
    assert document.undo_stack.undo_text == "Replier le groupe"
    assert scene.frame_count == 0
    node = scene.node(group)
    assert node.group_size == 2
    assert node.scenePos() == frame_corner
    assert not scene.is_shown(CUT.id)
    assert not scene.is_shown(WELD.id)
    assert scene.node_count == 3


def test_expand_and_undo_restore_the_frame(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    scene.toggle_collapsed(group)
    scene.toggle_collapsed(group)

    assert not document.project.is_collapsed(group)
    assert document.undo_stack.undo_text == "Déplier le groupe"
    assert scene.node(CUT.id).parentItem() is scene.frame(group)

    document.undo_stack.undo()
    assert scene.node(group).group_size == 2
    document.undo_stack.undo()
    assert scene.frame(group) is not None
    assert not document.is_modified


def test_selection_follows_the_collapsed_group(
    scene: NodeScene, group: OperationId
) -> None:
    scene.frame(group).setSelected(True)

    scene.toggle_collapsed(group)

    assert scene.selected_operation_ids() == [group]


def test_toggle_on_an_operation_does_nothing(
    scene: NodeScene, document: Document
) -> None:
    scene.toggle_collapsed(PAINT.id)

    assert not document.is_modified


def test_collapse_and_expand_buttons(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    frame = scene.frame(group)
    button = view.mapFromScene(frame.mapToScene(frame.toggle_rect().center()))

    send_mouse(
        view.viewport(), QEvent.Type.MouseButtonPress, button, Qt.MouseButton.LeftButton
    )

    assert document.project.is_collapsed(group)
    node = scene.node(group)
    button = view.mapFromScene(node.mapToScene(node.toggle_rect().center()))
    send_mouse(
        view.viewport(), QEvent.Type.MouseButtonPress, button, Qt.MouseButton.LeftButton
    )

    assert not document.project.is_collapsed(group)


def test_double_click_on_a_group_title_does_not_toggle_it(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    frame = scene.frame(group)
    title = frame.title_rect()
    point = view.mapFromScene(frame.mapToScene(title.left() + 20, title.center().y()))

    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        point,
        Qt.MouseButton.LeftButton,
    )

    assert not document.project.is_collapsed(group)
    collapse(document, group)
    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        view.mapFromScene(scene.node(group).mapToScene(20, 15)),
        Qt.MouseButton.LeftButton,
    )
    assert document.project.is_collapsed(group)


def test_double_click_inside_a_frame_does_nothing(
    view: NodeView, scene: NodeScene, document: Document, group: OperationId
) -> None:
    frame = scene.frame(group)
    inside = frame.scene_rect().bottomLeft() + QPointF(5, -5)

    send_mouse(
        view.viewport(),
        QEvent.Type.MouseButtonDblClick,
        view.mapFromScene(inside),
        Qt.MouseButton.LeftButton,
    )

    assert not document.is_modified


def test_moving_a_collapsed_group_moves_its_content(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    collapse(document, group)
    start = scene.node(group).pos()

    scene.node(group).setPos(start + QPointF(0, 100))
    scene.commit_moves()

    assert document.project.positions[CUT.id] == Position(0, 100)
    assert document.project.positions[WELD.id] == Position(300, 100)
    set_group_collapsed(document.undo_stack, group, False)
    assert scene.node(CUT.id).scenePos() == QPointF(0, 100)


def test_collapsed_state_is_saved_with_the_project(
    qtbot: QtBot, document: Document, group: OperationId, tmp_path: Path
) -> None:
    collapse(document, group)
    document.save_as(tmp_path / "groups.bplm")

    scene = NodeScene()
    scene.set_document(Document.open(tmp_path / "groups.bplm"))

    assert scene.node(group).group_size == 2
    assert not scene.is_shown(CUT.id)


def test_nested_collapsed_groups_show_the_outermost(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    outer = group_operations(document.undo_stack, [DRILL.id, group, PAINT.id])
    collapse(document, group)

    assert scene.node(group).parentItem() is scene.frame(outer.id)
    assert scene.frame(outer.id).scene_rect().contains(scene.node(group).scene_rect())

    collapse(document, outer.id)

    assert not scene.is_shown(group)
    assert scene.node(outer.id).group_size == 5
    assert scene.edge_count == 0


# Arrows between levels


def test_arrows_attach_to_the_collapsed_group(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    collapse(document, group)
    node = scene.node(group)

    assert scene.edge_count == 2
    assert scene.edge(Dependency(DRILL.id, group)).target is node
    assert scene.edge(Dependency(group, PAINT.id)).source is node
    with pytest.raises(KeyError):
        scene.edge(Dependency(CUT.id, WELD.id))


def test_arrow_to_an_expanded_group_ends_on_its_frame(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    edge = scene.edge(Dependency(group, PAINT.id))
    frame = scene.frame(group)
    assert edge.source is frame
    start = edge.path().elementAt(0)
    assert start.x == pytest.approx(frame.scene_rect().right(), abs=0.5)


def test_arrows_follow_a_moved_frame(scene: NodeScene, group: OperationId) -> None:
    edge = scene.edge(Dependency(group, PAINT.id))
    before = edge.path().boundingRect()

    scene.frame(group).setPos(0, 200)

    assert edge.path().boundingRect() != before


# Grouping


def unlink(document: Document) -> None:
    """Remove Cut -> Weld, so that they can leave their group one by one."""
    document.undo_stack.push(RemoveDependency(Dependency(CUT.id, WELD.id)))
    document.undo_stack.set_clean()


def select(scene: NodeScene, *operation_ids: OperationId) -> None:
    scene.clearSelection()
    for operation_id in operation_ids:
        scene.item(operation_id).setSelected(True)


def test_group_selection_selects_the_new_frame(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    select(scene, DRILL.id, group, PAINT.id)
    assert scene.can_group_selection()

    scene.group_selection()

    new_group = document.project.parent_of(DRILL.id)
    assert new_group is not None
    assert scene.selected_operation_ids() == [new_group]
    assert scene.node(DRILL.id).parentItem() is scene.frame(new_group)


def test_operations_of_different_groups_cannot_be_grouped(
    scene: NodeScene, document: Document
) -> None:
    select(scene, CUT.id, PAINT.id)
    assert not scene.can_group_selection()

    scene.group_selection()

    assert not document.is_modified


def test_ungroup_selection_keeps_the_operation_in_place(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    unlink(document)
    select(scene, group)
    assert not scene.can_ungroup_selection()  # the group is at top level
    select(scene, CUT.id)
    assert scene.can_ungroup_selection()
    node = scene.node(CUT.id)
    before = node.scene_rect()

    scene.ungroup_selection()

    project = document.project
    assert project.parent_of(CUT.id) is None
    assert project.children_of(group) == (WELD.id,)
    assert node.parentItem() is None
    assert node.scene_rect() == before
    assert not scene.frame(group).scene_rect().contains(before)
    assert scene.selected_operation_ids() == [CUT.id]
    assert document.undo_stack.undo_text == "Sortir du groupe"

    document.undo_stack.undo()
    assert node.parentItem() is scene.frame(group)
    assert node.scene_rect() == before
    assert not document.is_modified


def test_ungroup_all_children_keeps_their_places(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    select(scene, CUT.id, WELD.id)
    cut, weld = scene.node(CUT.id).scene_rect(), scene.node(WELD.id).scene_rect()

    scene.ungroup_selection()

    assert scene.node(CUT.id).scene_rect() == cut
    assert scene.node(WELD.id).scene_rect() == weld
    assert scene.frame_count == 0  # the group has no child left
    assert scene.node(group).group_size is None


def test_ungroup_a_subgroup_moves_its_content(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    unlink(document)
    inner = group_operations(document.undo_stack, [WELD.id])
    select(scene, inner.id)
    before = scene.frame(inner.id).scene_rect()

    scene.ungroup_selection()

    project = document.project
    assert project.parent_of(inner.id) is None
    after = scene.frame(inner.id).scene_rect()
    assert after.size() == before.size()
    assert scene.node(WELD.id).parentItem() is scene.frame(inner.id)
    assert not scene.frame(group).scene_rect().intersects(after)


def test_dissolve_group_selects_its_children(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    assert not scene.can_dissolve_group(CUT.id)
    assert scene.can_dissolve_group(group)

    scene.dissolve_group(group)

    assert group not in document.project.operations
    assert scene.frame_count == 0
    assert scene.node(CUT.id).parentItem() is None
    assert scene.selected_operation_ids() == [CUT.id, WELD.id]
    assert document.undo_stack.undo_text == "Dissoudre le groupe"

    document.undo_stack.undo()
    assert scene.node(CUT.id).parentItem() is scene.frame(group)


# Cover images


def test_nodes_show_their_first_image(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    assert scene.node(DRILL.id).cover is None

    first, second = add_operation_images(document, DRILL.id, [png(1), png(2)])
    cover = scene.node(DRILL.id).cover
    assert cover is not None and not cover.isNull()

    move_operation_image(document, DRILL.id, second, 0)
    reordered = scene.node(DRILL.id).cover
    assert reordered is not None
    assert reordered.cacheKey() != cover.cacheKey()

    remove_operation_images(document, DRILL.id, [first, second])
    assert scene.node(DRILL.id).cover is None


def test_group_frame_and_collapsed_node_show_a_cover(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    assert scene.frame(group).cover is None

    add_operation_images(document, WELD.id, [png(3)])  # no image of its own
    assert scene.frame(group).cover is not None

    set_group_collapsed(document.undo_stack, group, True)
    assert scene.node(group).cover is not None

    add_operation_images(document, group, [png(4)])
    own = scene.node(group).cover
    assert own is not None
    document.undo_stack.undo()
    inherited = scene.node(group).cover
    assert inherited is not None
    assert inherited.cacheKey() != own.cacheKey()


# Links lifted to the group


def test_ungroup_lifts_the_links_to_the_group(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    select(scene, WELD.id)
    assert scene.can_ungroup_selection()

    scene.ungroup_selection()

    assert Dependency(group, WELD.id) in document.project.dependencies
    assert scene.edge(Dependency(group, WELD.id)).source is scene.frame(group)


def test_ungroup_refused_in_the_middle_of_a_chain_says_why(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    bend = Operation("Bend")
    stack = document.undo_stack
    stack.push(AddOperation(bend, Position(600, 0), parent=group))
    stack.push(AddDependency(Dependency(WELD.id, bend.id)))

    assert not scene.can_ungroup([WELD.id])
    assert scene.ungroup_action_text([WELD.id]) == (
        "&Dégrouper (opération au milieu d'une chaîne du groupe : créerait une boucle)"
    )
    assert scene.ungroup_action_text([CUT.id]) == "&Dégrouper"


def test_group_refused_for_a_loop_says_why(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    assert not scene.can_group([DRILL.id, PAINT.id])
    assert scene.group_action_text([DRILL.id, PAINT.id]) == (
        "&Grouper (ses liaisons, remontées au groupe, créeraient une boucle)"
    )


# Links deduced from the group's ports


def port_link_ends(scene: NodeScene, group: OperationId) -> set[tuple[str, str]]:
    """(source, target) labels of the dashed links of the group."""
    return {
        (link.source.operation.label, link.target.operation.label)
        for link in scene.port_links(group)
    }


def test_expanded_group_shows_dashed_links_to_its_ports(
    scene: NodeScene, group: OperationId
) -> None:
    frame = scene.frame(group)

    assert port_link_ends(scene, group) == {
        ("Nouveau groupe", "Cut"),
        ("Weld", "Nouveau groupe"),
    }
    (entry,) = [link for link in scene.port_links(group) if link.source is frame]
    start = entry.path().elementAt(0)
    assert start.x > frame.input_port.scenePos().x()  # inner side of the frame
    end = entry.path().elementAt(entry.path().elementCount() - 1)
    port = scene.node(CUT.id).input_port.scenePos()
    assert QPointF(end.x, end.y) == port - QPointF(style.PORT_RADIUS, 0)


def test_port_links_are_not_selectable(
    view: NodeView, scene: NodeScene, group: OperationId
) -> None:
    for link in scene.port_links(group):
        assert not link.flags() & QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
        assert link.acceptedMouseButtons() == Qt.MouseButton.NoButton
        point = link.path().pointAtPercent(0.5)
        assert link not in scene.items(point)


def test_port_links_follow_changes_and_undo(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    stack = document.undo_stack
    stack.push(RemoveDependency(Dependency(CUT.id, WELD.id)))

    assert port_link_ends(scene, group) == {
        ("Nouveau groupe", "Cut"),
        ("Nouveau groupe", "Weld"),
        ("Cut", "Nouveau groupe"),
        ("Weld", "Nouveau groupe"),
    }
    stack.undo()
    assert port_link_ends(scene, group) == {
        ("Nouveau groupe", "Cut"),
        ("Weld", "Nouveau groupe"),
    }
    collapse(document, group)
    assert scene.port_links(group) == []


def test_port_links_follow_a_moved_child(
    scene: NodeScene, document: Document, group: OperationId
) -> None:
    (entry,) = [
        link for link in scene.port_links(group) if link.target is scene.node(CUT.id)
    ]
    before = entry.path().boundingRect()

    scene.node(CUT.id).setPos(0, 150)

    assert entry.path().boundingRect() != before


def test_one_arrow_per_dependency(scene: NodeScene, group: OperationId) -> None:
    assert scene.edge_count == 3
    assert scene.edge(Dependency(CUT.id, WELD.id)).dependency == Dependency(
        CUT.id, WELD.id
    )
