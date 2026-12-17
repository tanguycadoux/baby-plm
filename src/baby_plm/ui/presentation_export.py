"""Pictures of the graph for the PowerPoint export, rendered with Qt.

The export module does not depend on Qt: the window renders the whole
graph and one minimap per step here, as PNG files, and hands them over.
"""

from collections.abc import Mapping, Sequence

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRectF, QSize
from PySide6.QtGui import QImage, QImageWriter, QPainter

from baby_plm.domain import OperationId, PresentationStep, Project
from baby_plm.export import SlideTexts
from baby_plm.ui import strings
from baby_plm.ui.node_editor.scene import ItemOutline, NodeScene
from baby_plm.ui.slideshow import Minimap

MINIMAP_SCALE = 3
"""Pixels per minimap point, sharp once enlarged on a slide."""
GRAPH_SCALE = 2
GRAPH_MARGIN = 24.0
GRAPH_MAX_SIDE = 6000
"""Largest side of the graph picture, in pixels."""

SLIDE_TEXTS = SlideTexts(
    summary_kind=strings.PPTX_SUMMARY_KIND,
    breadcrumb_separator=strings.SLIDESHOW_BREADCRUMB_SEPARATOR,
    group_kind=strings.slideshow_group_kind,
    page_number=strings.slideshow_progress,
)


def minimap_pictures(
    project: Project,
    steps: Sequence[PresentationStep],
    outlines: Mapping[OperationId, ItemOutline],
) -> list[bytes]:
    """One minimap per step, as in the slideshow, or none without outlines."""
    if not outlines:
        return []
    minimap = Minimap(project, steps, outlines)
    size = minimap.size() * MINIMAP_SCALE
    pictures: list[bytes] = []
    for index in range(len(steps)):
        minimap.set_step(index)
        image = _transparent_image(size)
        painter = QPainter(image)
        painter.scale(MINIMAP_SCALE, MINIMAP_SCALE)
        minimap.render(painter, QPoint(0, 0))
        painter.end()
        pictures.append(_png(image))
    minimap.deleteLater()
    return pictures


def graph_picture(scene: NodeScene) -> bytes | None:
    """The whole graph as drawn in the node view, without the selection."""
    bounds = scene.itemsBoundingRect()
    if bounds.isEmpty():
        return None
    source = bounds.adjusted(-GRAPH_MARGIN, -GRAPH_MARGIN, GRAPH_MARGIN, GRAPH_MARGIN)
    scale = min(
        float(GRAPH_SCALE), GRAPH_MAX_SIDE / max(source.width(), source.height())
    )
    size = QSize(round(source.width() * scale), round(source.height() * scale))
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(scene.backgroundBrush().color())
    selection = scene.selected_operation_ids()
    scene.clearSelection()
    painter = QPainter(image)
    painter.setRenderHints(
        QPainter.RenderHint.Antialiasing
        | QPainter.RenderHint.TextAntialiasing
        | QPainter.RenderHint.SmoothPixmapTransform
    )
    scene.render(painter, QRectF(image.rect()), source)
    painter.end()
    scene.select_operations(selection)
    return _png(image)


def _transparent_image(size: QSize) -> QImage:
    image = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    return image


def _png(image: QImage) -> bytes:
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    QImageWriter(buffer, QByteArray(b"png")).write(image)
    return bytes(buffer.data().data())
