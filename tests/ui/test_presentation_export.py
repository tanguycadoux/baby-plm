"""Tests for the PowerPoint export launched from the main window."""

from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from PySide6.QtGui import QImage
from pytestqt.qtbot import QtBot

from baby_plm.app import Document
from baby_plm.domain import (
    Dependency,
    Operation,
    PresentationStrategy,
    Project,
    presentation_order,
)
from baby_plm.ui import strings
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.presentation_export import (
    MINIMAP_SCALE,
    graph_picture,
    minimap_pictures,
)
from baby_plm.ui.slideshow import MINIMAP_SIZE, SlideshowOptions
from tests.ui.test_main_window import FakePrompts
from tests.ui.test_slideshow import chain


def main_window(qtbot: QtBot, prompts: FakePrompts, project: Project) -> MainWindow:
    window = MainWindow(Document(project), prompts)
    qtbot.addWidget(window)
    return window


def image(data: bytes) -> QImage:
    loaded = QImage()
    assert loaded.loadFromData(data)
    return loaded


def test_export_writes_the_chosen_file(qtbot: QtBot, tmp_path: Path) -> None:
    project, _ = chain(3)
    target = tmp_path / "routing.pptx"
    prompts = FakePrompts(
        export_options=SlideshowOptions(PresentationStrategy.BY_LEVEL),
        pptx_path=target,
    )
    window = main_window(qtbot, prompts, project)

    window.export_pptx_action.trigger()

    slides = list(Presentation(str(target)).slides)
    assert len(slides) == 4
    pictures = [
        [s for s in slide.shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
        for slide in slides
    ]
    assert [len(p) for p in pictures] == [1, 1, 1, 1]
    assert prompts.errors == []


def test_export_adds_the_extension_and_suggests_the_project_name(
    qtbot: QtBot, tmp_path: Path
) -> None:
    project, _ = chain(1)
    prompts = FakePrompts(export_options=SlideshowOptions(), pptx_path=tmp_path / "a")
    window = main_window(qtbot, prompts, project)

    window.export_pptx_action.trigger()

    assert (tmp_path / "a.pptx").exists()
    assert prompts.pptx_suggestions == [Path("Sans titre.pptx")]


def test_export_remembers_the_options_shared_with_the_slideshow(
    qtbot: QtBot,
) -> None:
    project, _ = chain(1)
    options = SlideshowOptions(PresentationStrategy.BY_LEVEL)
    prompts = FakePrompts(export_options=options)
    window = main_window(qtbot, prompts, project)

    window.export_pptx_action.trigger()
    window.slideshow_action.trigger()

    assert prompts.slideshow_questions[-1] == options


def test_cancelled_export_writes_nothing(qtbot: QtBot) -> None:
    project, _ = chain(1)
    prompts = FakePrompts(export_options=None, pptx_path=Path("never.pptx"))
    window = main_window(qtbot, prompts, project)

    window.export_pptx_action.trigger()

    assert prompts.pptx_suggestions == []


def test_cycle_cannot_be_exported(qtbot: QtBot, tmp_path: Path) -> None:
    project = Project("Frame")
    first, second = Operation("A"), Operation("B")
    project.add_operation(first)
    project.add_operation(second)
    project.add_dependency(Dependency(first.id, second.id))
    project.add_dependency(Dependency(second.id, first.id))
    prompts = FakePrompts(
        export_options=SlideshowOptions(), pptx_path=tmp_path / "x.pptx"
    )
    window = main_window(qtbot, prompts, project)

    window.export_pptx_action.trigger()

    assert prompts.errors == [strings.PPTX_ERROR_TITLE]
    assert not (tmp_path / "x.pptx").exists()


def test_write_error_is_shown(qtbot: QtBot, tmp_path: Path) -> None:
    project, _ = chain(1)
    prompts = FakePrompts(
        export_options=SlideshowOptions(),
        pptx_path=tmp_path / "missing" / "x.pptx",
    )
    window = main_window(qtbot, prompts, project)

    window.export_pptx_action.trigger()

    assert prompts.errors == [strings.PPTX_ERROR_TITLE]


def test_minimap_pictures_render_one_overview_per_step(qtbot: QtBot) -> None:
    project, _ = chain(2)
    window = main_window(qtbot, FakePrompts(), project)
    steps = presentation_order(project, PresentationStrategy.BY_BRANCH)

    pictures = minimap_pictures(project, steps, window.node_scene.item_outlines())

    assert len(pictures) == 2
    assert pictures[0] != pictures[1]
    assert image(pictures[0]).size() == MINIMAP_SIZE * MINIMAP_SCALE


def test_graph_picture_keeps_the_selection(qtbot: QtBot) -> None:
    project, ids = chain(2)
    window = main_window(qtbot, FakePrompts(), project)
    window.node_scene.select_operations([ids[0]])

    picture = graph_picture(window.node_scene)

    assert picture is not None
    assert not image(picture).isNull()
    assert window.node_scene.selected_operation_ids() == [ids[0]]
