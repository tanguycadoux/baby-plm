"""Tests for the PowerPoint export, read back with python-pptx."""

import io
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.shapes.autoshape import Shape
from pptx.slide import Slide

from baby_plm.domain import (
    ASSEMBLY,
    Dependency,
    ImageRef,
    Operation,
    OperationId,
    Position,
    PresentationStrategy,
    Project,
    presentation_order,
)
from baby_plm.export import (
    GraphPictures,
    SlideTexts,
    export_presentation,
    presentation_bytes,
)
from baby_plm.export.pptx import SLIDE_HEIGHT, SLIDE_WIDTH
from tests.app.test_operation_images import png

TEXTS = SlideTexts(
    summary_kind="Overview",
    breadcrumb_separator=" > ",
    group_kind=lambda name, count: f"{name}, group of {count}",
    page_number=lambda position, count: f"{position} / {count}",
)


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


def export(
    project: Project,
    images: dict[ImageRef, bytes] | None = None,
    pictures: GraphPictures | None = None,
    strategy: PresentationStrategy = PresentationStrategy.BY_BRANCH,
) -> list[Slide]:
    steps = presentation_order(project, strategy)
    data = presentation_bytes(
        project, steps, images or {}, "My routing", TEXTS, pictures or GraphPictures()
    )
    return list(Presentation(io.BytesIO(data)).slides)


def texts(slide: Slide) -> list[str]:
    return [
        paragraph.text
        for shape in slide.shapes
        if isinstance(shape, Shape) and shape.has_text_frame
        for paragraph in shape.text_frame.paragraphs
        if paragraph.text
    ]


def picture_count(slide: Slide) -> int:
    return sum(shape.shape_type == MSO_SHAPE_TYPE.PICTURE for shape in slide.shapes)


def test_summary_then_one_slide_per_step_in_presentation_order() -> None:
    project, _ = chain(3)

    slides = export(project)

    assert len(slides) == 4
    assert texts(slides[0]) == ["Overview", "My routing", "1 / 4"]
    for index, slide in enumerate(slides[1:]):
        assert f"Op {index}" in texts(slide)
        assert f"Step {index}" in texts(slide)
        assert f"{index + 2} / 4" in texts(slide)


def test_step_of_several_operations_shows_them_all() -> None:
    project = Project("Frame")
    for label in ("Cut", "Drill"):
        project.add_operation(Operation(label))

    slides = export(project, strategy=PresentationStrategy.BY_LEVEL)

    assert len(slides) == 2
    assert {"Cut", "Drill"} <= set(texts(slides[1]))


def test_group_is_introduced_then_its_content_shows_the_breadcrumb() -> None:
    project = Project("Frame")
    group = Operation("Body", type_id=ASSEMBLY.id)
    project.add_operation(group)
    project.add_operation(Operation("Weld"), parent=group.id)

    slides = export(project)

    assert f"{ASSEMBLY.name}, group of 1" in texts(slides[1])
    assert "Body" in texts(slides[1])
    assert texts(slides[2])[0] == "Body"
    assert "Weld" in texts(slides[2])


def test_images_of_the_operations_are_on_their_slide() -> None:
    project = Project("Frame")
    refs = [ImageRef("a.png"), ImageRef("b.png"), ImageRef("missing.png")]
    project.add_operation(Operation("Paint", images=tuple(refs)))
    images = {refs[0]: png(1), refs[1]: png(2)}

    slides = export(project, images)

    assert picture_count(slides[1]) == 2


def test_unreadable_images_are_left_out() -> None:
    project = Project("Frame")
    ref = ImageRef("broken.png")
    project.add_operation(Operation("Paint", images=(ref,)))

    slides = export(project, {ref: b"not an image"})

    assert picture_count(slides[1]) == 0


def test_graph_pictures_go_on_the_summary_and_each_step() -> None:
    project, _ = chain(2)
    pictures = GraphPictures(png(0), [png(1), png(2)])

    slides = export(project, pictures=pictures)

    assert [picture_count(slide) for slide in slides] == [1, 1, 1]


def test_pictures_keep_their_proportions_and_fit_the_slide() -> None:
    project = Project("Frame")
    project.add_operation(Operation("Paint"))

    slides = export(project, pictures=GraphPictures(png(0)))

    (picture,) = [s for s in slides[0].shapes if s.shape_type == MSO_SHAPE_TYPE.PICTURE]
    assert picture.width == picture.height
    assert picture.top + picture.height <= SLIDE_HEIGHT
    assert picture.left + picture.width <= SLIDE_WIDTH


def test_minimaps_must_match_the_steps() -> None:
    project, _ = chain(2)

    with pytest.raises(ValueError):
        export(project, pictures=GraphPictures(minimaps=[png(0)]))


def test_slides_have_no_white_background() -> None:
    project, _ = chain(1)

    slides = export(project)

    for slide in slides:
        assert str(slide.background.fill.fore_color.rgb) == "ECEEF1"


def test_writes_a_file(tmp_path: Path) -> None:
    project, _ = chain(1)
    path = tmp_path / "routing.pptx"

    export_presentation(
        path,
        project,
        presentation_order(project, PresentationStrategy.BY_BRANCH),
        {},
        "My routing",
        TEXTS,
    )

    assert len(Presentation(str(path)).slides) == 2
