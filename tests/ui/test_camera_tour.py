"""Tests for the camera tour of the node view and its launch from the main window."""

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsColorizeEffect
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddDependency,
    AddOperation,
    Document,
    add_operation_images,
    group_operations,
    set_group_collapsed,
)
from baby_plm.domain import (
    Dependency,
    Operation,
    OperationId,
    Position,
    PresentationStrategy,
    presentation_order,
)
from baby_plm.ui import strings
from baby_plm.ui.camera_tour import (
    CARD_MARGIN,
    CARD_MAX_WIDTH,
    CARD_MIN_WIDTH,
    FUTURE_OPACITY,
    PAST_OPACITY,
    CameraTourWindow,
    TourState,
    camera_rect,
    card_width,
    link_state,
)
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.slideshow import SlideshowOptions
from tests.app.test_operation_images import png
from tests.ui.test_main_window import FakePrompts

Key = Qt.Key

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
    stack.push(AddOperation(PAINT, Position(700, 0)))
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


def tour(qtbot: QtBot, scene: NodeScene, document: Document) -> CameraTourWindow:
    steps = presentation_order(document.project, PresentationStrategy.BY_BRANCH)
    window = CameraTourWindow(scene, document.project, steps, duration_ms=0)
    qtbot.addWidget(window)
    window.resize(1200, 700)
    window.show()
    return window


def labels(window: CameraTourWindow, document: Document) -> list[str]:
    project = document.project
    return [project.get_operation(o).label for o in window.current_step.operation_ids]


def contains(outer: QRectF, inner: QRectF) -> bool:
    return outer.adjusted(-1, -1, 1, 1).contains(inner)


# Camera


def test_camera_rect_keeps_the_viewport_proportions_and_a_margin() -> None:
    content = QRectF(0, 0, 1000, 100)

    rect = camera_rect(content, QSizeF(1600, 900), margin=50, max_zoom=1)

    assert rect.width() / rect.height() == pytest.approx(1600 / 900)
    assert rect.center() == content.center()
    assert rect.contains(content.adjusted(-50, -50, 50, 50))


def test_camera_rect_does_not_zoom_past_the_limit() -> None:
    rect = camera_rect(QRectF(0, 0, 100, 50), QSizeF(1600, 900), max_zoom=2)

    assert rect.width() == pytest.approx(800)
    assert rect.height() == pytest.approx(450)


def test_tour_frames_the_first_step(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)

    shown = window.mapToScene(window.viewport().rect()).boundingRect()
    assert labels(window, document) == ["Drill"]
    assert contains(shown, scene.item(DRILL.id).scene_rect())
    assert not shown.intersects(scene.item(PAINT.id).scene_rect())


def test_next_step_moves_the_camera_to_it(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)

    window.last_step()

    shown = window.mapToScene(window.viewport().rect()).boundingRect()
    assert labels(window, document) == ["Paint"]
    assert contains(shown, scene.item(PAINT.id).scene_rect())
    center = window.mapFromScene(scene.item(PAINT.id).center())
    free_left = card_width(1200) + CARD_MARGIN
    assert center.x() == pytest.approx((free_left + 1200) / 2, abs=2)


def test_camera_move_is_animated(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    steps = presentation_order(document.project, PresentationStrategy.BY_BRANCH)
    window = CameraTourWindow(scene, document.project, steps, duration_ms=200)
    qtbot.addWidget(window)
    window.resize(1200, 700)
    window.show()
    start = window.mapToScene(window.viewport().rect()).boundingRect()

    window.last_step()

    shown = window.mapToScene(window.viewport().rect()).boundingRect()
    assert shown.center().x() == pytest.approx(start.center().x(), abs=10)

    def arrived() -> None:
        shown = window.mapToScene(window.viewport().rect()).boundingRect()
        assert shown.center().x() == pytest.approx(
            window.camera_target.center().x(), abs=1
        )

    qtbot.waitUntil(arrived, timeout=2000)


def test_card_width_follows_the_screen_within_limits() -> None:
    assert card_width(800) == CARD_MIN_WIDTH
    assert card_width(1200) == pytest.approx(360)
    assert card_width(4000) == CARD_MAX_WIDTH


def test_camera_keeps_the_step_clear_of_the_card(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)

    for index in range(window.step_count):
        window.go_to(index)
        for operation_id in window.current_step.operation_ids:
            if scene.is_shown(operation_id):
                rect = window.mapFromScene(scene.item(operation_id).scene_rect())
                left = rect.boundingRect().left()
                assert left > card_width(1200) + CARD_MARGIN


def test_card_shows_the_cover_image(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    add_operation_images(document, DRILL.id, [png(255)])
    steps = presentation_order(document.project, PresentationStrategy.BY_BRANCH)
    window = CameraTourWindow(
        scene, document.project, steps, duration_ms=0, images=document.images
    )
    qtbot.addWidget(window)
    window.resize(1200, 700)
    window.show()

    picture = window.grab().toImage()

    center = picture.pixelColor(int(CARD_MARGIN + card_width(1200) / 2), 400)
    assert center.red() > 200 and center.green() < 80


# States


def test_presented_operations_are_greyed_and_next_ones_dimmed(
    qtbot: QtBot, scene: NodeScene, document: Document, group: OperationId
) -> None:
    window = tour(qtbot, scene, document)

    window.go_to(2)  # Drill, group, Cut

    assert labels(window, document) == ["Cut"]
    assert window.state(DRILL.id) is TourState.PAST
    assert window.state(group) is TourState.CONTEXT
    assert window.state(CUT.id) is TourState.CURRENT
    assert window.state(WELD.id) is TourState.FUTURE
    assert scene.item(DRILL.id).opacity() == PAST_OPACITY
    assert isinstance(scene.item(DRILL.id).graphicsEffect(), QGraphicsColorizeEffect)
    assert scene.item(CUT.id).opacity() == 1
    assert scene.item(CUT.id).graphicsEffect() is None
    assert scene.item(WELD.id).opacity() == FUTURE_OPACITY
    assert scene.item(group).opacity() == 1


def test_group_introduction_frames_the_whole_group(
    qtbot: QtBot, scene: NodeScene, document: Document, group: OperationId
) -> None:
    window = tour(qtbot, scene, document)

    window.next_step()

    assert window.state(group) is TourState.CURRENT
    assert window.state(CUT.id) is TourState.FUTURE
    shown = window.mapToScene(window.viewport().rect()).boundingRect()
    assert contains(shown, scene.item(group).scene_rect())


def test_content_of_a_presented_group_is_greyed_with_its_frame(
    qtbot: QtBot, scene: NodeScene, document: Document, group: OperationId
) -> None:
    window = tour(qtbot, scene, document)

    window.last_step()

    assert window.state(group) is TourState.PAST
    assert isinstance(scene.item(group).graphicsEffect(), QGraphicsColorizeEffect)
    assert scene.item(CUT.id).graphicsEffect() is None  # not greyed twice


def test_collapsed_group_stands_for_its_content(
    qtbot: QtBot, document: Document, group: OperationId
) -> None:
    set_group_collapsed(document.undo_stack, group, True)
    scene = NodeScene()
    scene.set_document(document)
    window = tour(qtbot, scene, document)

    window.go_to(2)  # Cut, hidden in the collapsed group

    assert window.state(group) is TourState.CURRENT
    window.go_to(4)
    assert window.state(group) is TourState.PAST


def test_link_state_follows_its_ends() -> None:
    assert link_state([TourState.PAST, TourState.CURRENT]) is TourState.CURRENT
    assert link_state([TourState.CURRENT, TourState.FUTURE]) is TourState.FUTURE
    assert link_state([TourState.PAST, TourState.PAST]) is TourState.PAST


# Navigation


def test_keys_move_through_the_steps(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)

    QTest.keyClick(window, Key.Key_Right)
    QTest.keyClick(window, Key.Key_Space)
    assert window.index == 2
    QTest.keyClick(window, Key.Key_Left)
    assert window.index == 1
    QTest.keyClick(window, Key.Key_End)
    assert window.index == window.step_count - 1
    QTest.keyClick(window, Key.Key_PageDown)
    assert window.index == window.step_count - 1
    QTest.keyClick(window, Key.Key_Home)
    assert window.index == 0


def test_mouse_moves_through_the_steps(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)
    viewport = window.viewport()

    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton)
    QTest.mouseClick(viewport, Qt.MouseButton.LeftButton)
    QTest.mouseClick(viewport, Qt.MouseButton.RightButton)
    assert window.index == 1

    center = QPointF(viewport.rect().center())
    for delta in (-120, -120, 120):
        event = QWheelEvent(
            center,
            window.mapToGlobal(center),
            QPoint(),
            QPoint(0, delta),
            Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(viewport, event)
    assert window.index == 2


def test_escape_closes_the_tour(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)

    QTest.keyClick(window, Key.Key_Escape)

    assert not window.isVisible()


# Read only


def test_clicks_do_not_change_the_project(
    qtbot: QtBot, scene: NodeScene, document: Document
) -> None:
    window = tour(qtbot, scene, document)
    viewport = window.viewport()
    target = window.mapFromScene(scene.item(DRILL.id).center())

    QTest.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=target)
    QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=target)
    QTest.mouseMove(viewport, target + QPoint(200, 100))
    QTest.mouseRelease(
        viewport, Qt.MouseButton.LeftButton, pos=target + QPoint(200, 100)
    )
    QTest.keyClick(window, Key.Key_Delete)

    assert document.undo_stack.is_clean
    assert not scene.selectedItems()
    assert len(document.project.operations) == 5


def test_closing_restores_the_look_and_the_selection(
    qtbot: QtBot, scene: NodeScene, document: Document, group: OperationId
) -> None:
    scene.item(DRILL.id).setSelected(True)
    window = tour(qtbot, scene, document)
    window.go_to(2)
    assert not scene.selectedItems()

    window.close()

    for item in [*scene.operation_items().values(), *scene.links()]:
        assert item.opacity() == 1
        assert item.graphicsEffect() is None
    assert scene.selectedItems() == [scene.item(DRILL.id)]


# Launch from the main window


def launch(qtbot: QtBot, document: Document) -> tuple[MainWindow, FakePrompts]:
    prompts = FakePrompts(camera_tour_options=SlideshowOptions())
    window = MainWindow(document, prompts=prompts)
    qtbot.addWidget(window)
    return window, prompts


def test_presentation_menu_starts_the_tour(qtbot: QtBot, document: Document) -> None:
    window, _ = launch(qtbot, document)

    window.camera_tour_action.trigger()

    tour_window = window.camera_tour
    assert tour_window is not None
    assert tour_window.isVisible()
    assert tour_window.scene() is window.node_scene
    assert tour_window.step_count == 5
    tour_window.close()


def test_tour_from_the_menu_shows_the_images_on_its_card(
    qtbot: QtBot, document: Document
) -> None:
    add_operation_images(document, DRILL.id, [png(255)])
    window, _ = launch(qtbot, document)

    window.camera_tour_action.trigger()

    tour_window = window.camera_tour
    assert tour_window is not None
    assert tour_window.card_image(DRILL.id) is not None
    tour_window.close()


def test_cancelled_options_start_nothing(qtbot: QtBot, document: Document) -> None:
    window, prompts = launch(qtbot, document)
    prompts.camera_tour_options = None

    window.start_camera_tour()

    assert window.camera_tour is None


def test_empty_project_shows_an_error(qtbot: QtBot) -> None:
    window, prompts = launch(qtbot, Document.new())

    window.start_camera_tour()

    assert window.camera_tour is None
    assert prompts.errors == [strings.CAMERA_TOUR_ERROR_TITLE]
