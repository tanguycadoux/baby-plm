"""Tests for the fullscreen slideshow and its launch from the main window."""

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel
from pytestqt.qtbot import QtBot

from baby_plm.app import Document
from baby_plm.domain import (
    ASSEMBLY,
    Dependency,
    ImageRef,
    Operation,
    OperationId,
    Position,
    PresentationStep,
    PresentationStrategy,
    Project,
    presentation_order,
)
from baby_plm.ui import strings
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.slideshow import (
    FittedImage,
    SlideshowOptions,
    SlideshowOptionsDialog,
    SlideshowWindow,
)
from tests.app.test_operation_images import png
from tests.ui.test_main_window import FakePrompts

Key = Qt.Key


def chain(count: int = 3) -> tuple[Project, list[OperationId]]:
    """A project ``Op 0 -> Op 1 -> ...``, placed left to right."""
    project = Project("Frame")
    ids: list[OperationId] = []
    for index in range(count):
        operation = Operation(f"Op {index}", description=f"Step {index}")
        project.add_operation(operation, Position(index * 100, 0))
        if ids:
            project.add_dependency(Dependency(ids[-1], operation.id))
        ids.append(operation.id)
    return project, ids


def slideshow(
    qtbot: QtBot,
    project: Project,
    images: dict[ImageRef, bytes] | None = None,
    strategy: PresentationStrategy = PresentationStrategy.BY_BRANCH,
) -> SlideshowWindow:
    steps = presentation_order(project, strategy)
    window = SlideshowWindow(project, images or {}, steps, transitions=False)
    qtbot.addWidget(window)
    window.show()
    return window


def texts(window: SlideshowWindow) -> list[str]:
    return [label.text() for label in window.findChildren(QLabel) if label.text()]


# Display


def test_first_step_shows_title_description_and_progress(qtbot: QtBot) -> None:
    project, _ = chain()

    window = slideshow(qtbot, project)

    assert "Op 0" in texts(window)
    assert "Step 0" in texts(window)
    assert window.progress.text() == "1 / 3"


def test_step_shows_the_images_of_the_operation(qtbot: QtBot) -> None:
    project = Project("Frame")
    ref = ImageRef("photo.png")
    project.add_operation(Operation("Cut", images=(ref, ImageRef("missing.png"))))

    window = slideshow(qtbot, project, {ref: png(1)})

    assert len(window.findChildren(FittedImage)) == 1


def test_step_of_several_operations_shows_them_all(qtbot: QtBot) -> None:
    project = Project("Frame")
    project.add_operation(Operation("Left"), Position(0, 0))
    project.add_operation(Operation("Right"), Position(0, 100))

    window = slideshow(qtbot, project, strategy=PresentationStrategy.BY_LEVEL)

    assert {"Left", "Right"} <= set(texts(window))
    assert window.progress.text() == "1 / 1"


def test_group_step_introduces_the_group_and_its_content_shows_it(
    qtbot: QtBot,
) -> None:
    project = Project("Frame")
    group = Operation("Body", type_id=ASSEMBLY.id)
    project.add_operation(group)
    project.add_operation(Operation("Weld"), parent=group.id)

    window = slideshow(qtbot, project)

    assert strings.slideshow_group_kind(ASSEMBLY.name, 1) in texts(window)
    assert window.breadcrumb.text() == ""
    window.next_step()
    assert "Weld" in texts(window)
    assert window.breadcrumb.text() == "Body"


# Navigation


def test_keyboard_navigation(qtbot: QtBot) -> None:
    project, ids = chain(4)
    window = slideshow(qtbot, project)

    QTest.keyClick(window, Key.Key_Right)
    QTest.keyClick(window, Key.Key_Space)
    assert window.index == 2
    QTest.keyClick(window, Key.Key_Left)
    assert window.current_step == PresentationStep((ids[1],))
    QTest.keyClick(window, Key.Key_End)
    assert window.index == 3
    assert window.progress.text() == "4 / 4"
    QTest.keyClick(window, Key.Key_Home)
    assert window.index == 0


def test_navigation_stops_at_both_ends(qtbot: QtBot) -> None:
    project, _ = chain(2)
    window = slideshow(qtbot, project)

    window.previous_step()
    assert window.index == 0
    window.last_step()
    window.next_step()
    assert window.index == 1


def test_mouse_navigation(qtbot: QtBot) -> None:
    project, _ = chain(3)
    window = slideshow(qtbot, project)

    QTest.mouseClick(window, Qt.MouseButton.LeftButton)
    QTest.mouseClick(window, Qt.MouseButton.LeftButton)
    QTest.mouseClick(window, Qt.MouseButton.RightButton)
    assert window.index == 1
    wheel_down = QWheelEvent(
        QPointF(10, 10),
        QPointF(10, 10),
        QPoint(0, 0),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(window, wheel_down)
    assert window.index == 2


def test_escape_closes_the_slideshow(qtbot: QtBot) -> None:
    project, _ = chain(2)
    window = slideshow(qtbot, project)

    QTest.keyClick(window, Key.Key_Escape)

    assert not window.isVisible()


def test_transitions_fade_the_step_in(qtbot: QtBot) -> None:
    project, _ = chain(2)
    steps = presentation_order(project, PresentationStrategy.BY_BRANCH)
    window = SlideshowWindow(project, {}, steps, transitions=True)
    qtbot.addWidget(window)

    window.next_step()

    assert window._slide.graphicsEffect() is not None
    window.transitions = False
    window.previous_step()
    assert window._slide.graphicsEffect() is None


# Options dialog


def test_options_dialog_starts_from_the_current_options(qtbot: QtBot) -> None:
    current = SlideshowOptions(PresentationStrategy.BY_LEVEL, transitions=False)
    dialog = SlideshowOptionsDialog(current, None)
    qtbot.addWidget(dialog)

    assert dialog.options() == current
    dialog.by_branch.setChecked(True)
    dialog.transitions.setChecked(True)
    assert dialog.options() == SlideshowOptions()


# Launch from the main window


def main_window(qtbot: QtBot, prompts: FakePrompts, project: Project) -> MainWindow:
    window = MainWindow(Document(project), prompts)
    qtbot.addWidget(window)
    return window


def test_slideshow_starts_with_the_chosen_options(qtbot: QtBot) -> None:
    project, _ = chain(3)
    options = SlideshowOptions(PresentationStrategy.BY_LEVEL, transitions=False)
    prompts = FakePrompts(slideshow_options=options)
    window = main_window(qtbot, prompts, project)

    window.slideshow_action.trigger()

    assert window.slideshow is not None
    assert window.slideshow.step_count == 3
    assert window.slideshow.isModal()
    window.slideshow.close()
    window.slideshow_action.trigger()
    assert prompts.slideshow_questions[-1] == options


def test_cancelled_options_start_nothing(qtbot: QtBot) -> None:
    project, _ = chain(2)
    window = main_window(qtbot, FakePrompts(), project)

    window.start_slideshow()

    assert window.slideshow is None


def test_empty_project_cannot_be_presented(qtbot: QtBot) -> None:
    prompts = FakePrompts(slideshow_options=SlideshowOptions())
    window = main_window(qtbot, prompts, Project("Empty"))

    window.start_slideshow()

    assert window.slideshow is None
    assert prompts.error_messages == [strings.SLIDESHOW_EMPTY]


def test_cycle_cannot_be_presented(qtbot: QtBot) -> None:
    project, ids = chain(2)
    project.add_dependency(Dependency(ids[1], ids[0]))
    prompts = FakePrompts(slideshow_options=SlideshowOptions())
    window = main_window(qtbot, prompts, project)

    window.start_slideshow()

    assert window.slideshow is None
    assert prompts.error_messages == [strings.SLIDESHOW_CYCLE]
