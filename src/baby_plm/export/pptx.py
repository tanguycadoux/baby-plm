"""Export of the presentation as a PowerPoint file (.pptx).

The slides follow the slideshow: a summary slide showing the whole graph,
then one slide per presentation step, in the order computed by the
domain (``presentation_order``). Each step slide shows the groups around
the step, the type, label and description of its operations, their images
using all the height left, a minimap of the graph at the top right and
the slide number at the bottom right.

The module knows nothing of Qt: the pictures of the graph (summary and
minimaps) are rendered by the caller and given as image files, and the
texts that depend on the language are given in ``SlideTexts``.
"""

import io
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.parts.image import Image
from pptx.presentation import Presentation as PptxPresentation
from pptx.slide import Slide
from pptx.util import Emu, Inches, Length, Pt

from baby_plm.domain import ImageRef, OperationId, PresentationStep, Project

SLIDE_WIDTH = Inches(13.333)
SLIDE_HEIGHT = Inches(7.5)
MARGIN_X = Inches(0.5)
MARGIN_TOP = Inches(0.3)
MARGIN_BOTTOM = Inches(0.15)
GAP = Inches(0.25)
COLUMN_GAP = Inches(0.4)
IMAGE_GAP = Inches(0.2)
MINIMAP_WIDTH = Inches(2.8)
MINIMAP_HEIGHT = Inches(1.575)
PAGE_NUMBER_HEIGHT = Inches(0.35)
HEADER_MAX_SHARE = 0.45
"""Largest part of the slide height taken by the texts of a step."""


def _rgb(hex_color: str) -> RGBColor:
    """Color from its hexadecimal code (python-pptx leaves it untyped)."""
    color: RGBColor = RGBColor.from_string(hex_color)  # type: ignore[no-untyped-call]
    return color


BACKGROUND = _rgb("ECEEF1")
TEXT = _rgb("1F2933")
MUTED = _rgb("6B7785")
ACCENT = _rgb("2F6FDE")

BREADCRUMB_SIZE = Pt(12)
KIND_SIZE = Pt(14)
TITLE_SIZE = Pt(28)
DESCRIPTION_SIZE = Pt(16)
PAGE_NUMBER_SIZE = Pt(12)
LINE_SPACING = 1.25
"""Height of a line of text, relative to the font size (estimate)."""
CHAR_WIDTH = 0.5
"""Average width of a character, relative to the font size (estimate)."""
BLANK_LAYOUT = 6


@dataclass(frozen=True, slots=True)
class SlideTexts:
    """Texts written on the slides besides the project content."""

    summary_kind: str
    """Line above the title of the summary slide."""
    breadcrumb_separator: str
    group_kind: Callable[[str, int], str]
    """Kind line of a group, from its type name and its number of children."""
    page_number: Callable[[int, int], str]
    """Slide number, from its position (from 1) and the number of slides."""


@dataclass(frozen=True, slots=True)
class GraphPictures:
    """Pictures of the graph rendered by the caller (PNG or JPEG files).

    ``summary`` shows the whole graph; ``minimaps`` give one overview per
    presentation step, in the same order, or none at all.
    """

    summary: bytes | None = None
    minimaps: Sequence[bytes] = ()


@dataclass(frozen=True, slots=True)
class _Box:
    left: int
    top: int
    width: int
    height: int


def export_presentation(
    target: Path | BinaryIO,
    project: Project,
    steps: Sequence[PresentationStep],
    images: Mapping[ImageRef, bytes],
    title: str,
    texts: SlideTexts,
    pictures: GraphPictures = GraphPictures(),
) -> None:
    """Write the presentation of the project to ``target``.

    ``images`` are the image files of the operations, ``title`` the title
    of the summary slide. Missing or unreadable images are left out.
    """
    if pictures.minimaps and len(pictures.minimaps) != len(steps):
        raise ValueError("Expected one minimap per presentation step")
    presentation = Presentation()
    presentation.slide_width = SLIDE_WIDTH
    presentation.slide_height = SLIDE_HEIGHT
    builder = _SlideBuilder(presentation, project, images, texts, 1 + len(steps))
    builder.add_summary(title, pictures.summary)
    for index, step in enumerate(steps):
        minimap = pictures.minimaps[index] if pictures.minimaps else None
        builder.add_step(step, minimap)
    presentation.save(str(target) if isinstance(target, Path) else target)


def presentation_bytes(
    project: Project,
    steps: Sequence[PresentationStep],
    images: Mapping[ImageRef, bytes],
    title: str,
    texts: SlideTexts,
    pictures: GraphPictures = GraphPictures(),
) -> bytes:
    """The presentation as the content of a .pptx file."""
    stream = io.BytesIO()
    export_presentation(stream, project, steps, images, title, texts, pictures)
    return stream.getvalue()


class _SlideBuilder:
    """Adds the slides of the presentation one after the other."""

    def __init__(
        self,
        presentation: PptxPresentation,
        project: Project,
        images: Mapping[ImageRef, bytes],
        texts: SlideTexts,
        slide_count: int,
    ) -> None:
        self._presentation = presentation
        self._project = project
        self._images = images
        self._texts = texts
        self._slide_count = slide_count

    def add_summary(self, title: str, graph: bytes | None) -> None:
        slide = self._new_slide()
        width = SLIDE_WIDTH - 2 * MARGIN_X
        top: int = MARGIN_TOP
        height = _add_heading(
            slide, _Box(MARGIN_X, top, width, 0), self._texts.summary_kind, title, ""
        )
        if graph is not None:
            _add_pictures(slide, self._picture_area(top + height + GAP), [graph])
        self._add_page_number(slide)

    def add_step(self, step: PresentationStep, minimap: bytes | None) -> None:
        slide = self._new_slide()
        width = int(SLIDE_WIDTH - 2 * MARGIN_X)
        if minimap is not None:
            _add_fitted_picture(
                slide,
                minimap,
                _Box(
                    SLIDE_WIDTH - MARGIN_X - MINIMAP_WIDTH,
                    MARGIN_TOP,
                    MINIMAP_WIDTH,
                    MINIMAP_HEIGHT,
                ),
                align_right=True,
            )
            width -= MINIMAP_WIDTH + COLUMN_GAP
        top: int = MARGIN_TOP
        breadcrumb = self._texts.breadcrumb_separator.join(
            self._project.get_operation(g).label for g in step.groups
        )
        if breadcrumb:
            line = _line_height(BREADCRUMB_SIZE)
            _add_text(
                slide,
                _Box(MARGIN_X, top, width, line),
                [(breadcrumb, BREADCRUMB_SIZE, MUTED, False)],
            )
            top += line
        count = len(step.operation_ids)
        column_width = (width - (count - 1) * COLUMN_GAP) // count
        heading_height = 0
        for index, operation_id in enumerate(step.operation_ids):
            kind, label, description = self._operation_texts(operation_id)
            left = MARGIN_X + index * (column_width + COLUMN_GAP)
            heading_height = max(
                heading_height,
                _add_heading(
                    slide,
                    _Box(left, top, column_width, 0),
                    kind,
                    label,
                    description,
                ),
            )
        header_bottom = top + heading_height
        if minimap is not None:
            header_bottom = max(header_bottom, MARGIN_TOP + MINIMAP_HEIGHT)
        self._add_step_pictures(slide, step, self._picture_area(header_bottom + GAP))
        self._add_page_number(slide)

    def _operation_texts(self, operation_id: OperationId) -> tuple[str, str, str]:
        """Kind line, label and description of an operation."""
        operation = self._project.get_operation(operation_id)
        kind = self._project.get_operation_type(operation.type_id).name
        if self._project.is_group(operation_id):
            count = len(self._project.children_of(operation_id))
            kind = self._texts.group_kind(kind, count)
        return kind, operation.label, operation.description.strip()

    def _add_step_pictures(
        self, slide: Slide, step: PresentationStep, area: _Box
    ) -> None:
        """Images of each operation side by side, one column per operation."""
        columns = [
            pictures
            for operation_id in step.operation_ids
            if (pictures := self._pictures_of(operation_id))
        ]
        if not columns or area.height <= 0:
            return
        width = (area.width - (len(columns) - 1) * COLUMN_GAP) // len(columns)
        for index, pictures in enumerate(columns):
            left = area.left + index * (width + COLUMN_GAP)
            _add_pictures(slide, _Box(left, area.top, width, area.height), pictures)

    def _pictures_of(self, operation_id: OperationId) -> list[bytes]:
        operation = self._project.get_operation(operation_id)
        found = (self._images.get(ref) for ref in operation.images)
        return [data for data in found if data is not None and _size(data)]

    def _picture_area(self, top: int) -> _Box:
        """Room left for pictures between ``top`` and the slide number."""
        bottom = SLIDE_HEIGHT - MARGIN_BOTTOM - PAGE_NUMBER_HEIGHT
        return _Box(MARGIN_X, top, SLIDE_WIDTH - 2 * MARGIN_X, bottom - top)

    def _add_page_number(self, slide: Slide) -> None:
        """Slide number at the bottom right, last in the reading order."""
        slides = self._presentation.slides
        number = self._texts.page_number(len(slides), self._slide_count)
        box = _Box(
            MARGIN_X,
            SLIDE_HEIGHT - MARGIN_BOTTOM - PAGE_NUMBER_HEIGHT,
            SLIDE_WIDTH - 2 * MARGIN_X,
            PAGE_NUMBER_HEIGHT,
        )
        _add_text(
            slide,
            box,
            [(number, PAGE_NUMBER_SIZE, MUTED, False)],
            align=PP_ALIGN.RIGHT,
            anchor=MSO_ANCHOR.BOTTOM,
        )

    def _new_slide(self) -> Slide:
        slides = self._presentation.slides
        slide: Slide = slides.add_slide(self._presentation.slide_layouts[BLANK_LAYOUT])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = BACKGROUND
        return slide


type _Paragraph = tuple[str, Length, RGBColor, bool]
"""Text, font size, color and boldness of a paragraph."""


def _add_heading(
    slide: Slide, box: _Box, kind: str, title: str, description: str
) -> int:
    """Add the kind, title and description; return the height they take.

    PowerPoint does not tell the height of a text: it is estimated from
    its length, so that the pictures below it do not overlap it. It is at
    most ``HEADER_MAX_SHARE`` of the slide.
    """
    paragraphs: list[_Paragraph] = [
        (kind, KIND_SIZE, ACCENT, False),
        (title, TITLE_SIZE, TEXT, True),
    ]
    if description:
        paragraphs.append((description, DESCRIPTION_SIZE, TEXT, False))
    height = sum(_text_height(text, size, box.width) for text, size, *_ in paragraphs)
    height = min(height, int(SLIDE_HEIGHT * HEADER_MAX_SHARE))
    _add_text(slide, _Box(box.left, box.top, box.width, height), paragraphs)
    return height


def _add_text(
    slide: Slide,
    box: _Box,
    paragraphs: Sequence[_Paragraph],
    align: PP_ALIGN = PP_ALIGN.LEFT,
    anchor: MSO_ANCHOR = MSO_ANCHOR.TOP,
) -> None:
    shape = slide.shapes.add_textbox(
        Emu(box.left), Emu(box.top), Emu(box.width), Emu(box.height)
    )
    frame = shape.text_frame
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.vertical_anchor = anchor
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    for index, (text, size, color, bold) in enumerate(paragraphs):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        paragraph.alignment = align
        run = paragraph.add_run()
        run.text = text
        run.font.size = size
        run.font.bold = bold
        run.font.color.rgb = color


def _text_height(text: str, size: Length, width: int) -> int:
    """Estimated height of a wrapped text."""
    per_line = max(1, int(width / (size * CHAR_WIDTH)))
    lines = sum(max(1, math.ceil(len(line) / per_line)) for line in text.split("\n"))
    return lines * _line_height(size)


def _line_height(size: Length) -> int:
    return int(size * LINE_SPACING)


def _add_pictures(slide: Slide, area: _Box, pictures: Sequence[bytes]) -> None:
    """Pictures side by side, sharing the width of the area."""
    width = (area.width - (len(pictures) - 1) * IMAGE_GAP) // len(pictures)
    for index, data in enumerate(pictures):
        left = area.left + index * (width + IMAGE_GAP)
        _add_fitted_picture(slide, data, _Box(left, area.top, width, area.height))


def _add_fitted_picture(
    slide: Slide, data: bytes, box: _Box, align_right: bool = False
) -> None:
    """Add the picture as large as fits in the box, keeping its proportions.

    It is centered in the box, or put against its right side.
    """
    size = _size(data)
    if size is None:
        return
    width, height = size
    scale = min(box.width / width, box.height / height)
    fitted_width, fitted_height = int(width * scale), int(height * scale)
    left = (
        box.left + box.width - fitted_width
        if align_right
        else box.left + (box.width - fitted_width) // 2
    )
    top = box.top if align_right else box.top + (box.height - fitted_height) // 2
    slide.shapes.add_picture(
        io.BytesIO(data), Emu(left), Emu(top), Emu(fitted_width), Emu(fitted_height)
    )


def _size(data: bytes) -> tuple[int, int] | None:
    """Size of the image in pixels, or None if it cannot be read."""
    try:
        width, height = Image.from_blob(data).size
    except (OSError, ValueError, SyntaxError):
        return None
    return (width, height) if width > 0 and height > 0 else None
