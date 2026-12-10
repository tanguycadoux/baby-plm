"""Graphics item drawing an expanded group as a frame around its content."""

from typing import override

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPainterPath
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from baby_plm.domain import Operation
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.operation_item import OperationItem, toggle_rect


class GroupFrame(OperationItem):
    """A frame around the items of an expanded group, with a title bar.

    The frame has no size of its own: it encloses its child items, plus a
    margin and the title bar, and grows or shrinks with them. Moving the
    frame moves its content.
    """

    def __init__(self, operation: Operation) -> None:
        super().__init__(operation)
        self._rect = QRectF(0, 0, style.NODE_WIDTH, style.NODE_HEIGHT)
        self.setZValue(-1)
        self.place_ports()

    def update_geometry(self) -> None:
        """Fit the frame to its child items."""
        rect = self._content_rect()
        if rect == self._rect:
            return
        self.prepareGeometryChange()
        self._rect = rect
        self.place_ports()
        self.adjust_edges()
        self.notify_parent()

    def title_rect(self) -> QRectF:
        """Title bar, in item coordinates."""
        rect = self._rect
        return QRectF(rect.left(), rect.top(), rect.width(), style.FRAME_TITLE_HEIGHT)

    def cover_rect(self) -> QRectF:
        """Square showing the first image, at the left of the title bar."""
        size = style.FRAME_COVER_SIZE
        title = self.title_rect()
        return QRectF(
            title.left() + style.NODE_PADDING / 2,
            title.top() + (title.height() - size) / 2,
            size,
            size,
        )

    def toggle_rect(self) -> QRectF:
        return toggle_rect(self._rect.topRight())

    @override
    def toggle_contains(self, point: QPointF) -> bool:
        return self.toggle_rect().contains(point)

    @override
    def child_geometry_changed(self) -> None:
        self.update_geometry()

    # QGraphicsItem

    @override
    def boundingRect(self) -> QRectF:
        return QRectF(self._rect)

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self._rect.adjusted(1, 1, -1, -1)
        radius = style.FRAME_RADIUS
        outline = QPainterPath()
        outline.addRoundedRect(rect, radius, radius)
        bar = QPainterPath()
        bar.addRect(self.title_rect())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.FRAME_FILL)
        painter.drawPath(outline)
        painter.setBrush(style.FRAME_TITLE_FILL)
        painter.drawPath(outline.intersected(bar))
        pen = self.border_pen()
        if not self.isSelected() and self.highlight is None:
            pen.setColor(style.FRAME_BORDER)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(outline)
        self.paint_cover(painter, self.cover_rect())
        self._paint_title(painter)
        self.paint_toggle(painter, self.toggle_rect(), collapsed=False)

    def _paint_title(self, painter: QPainter) -> None:
        font = QFont(painter.font())
        font.setBold(True)
        padding = style.NODE_PADDING
        left = padding
        if self.cover is not None:
            left = self.cover_rect().right() - self.title_rect().left() + padding / 2
        text_rect = self.title_rect().adjusted(left, 0, -padding - style.TOGGLE_SIZE, 0)
        label = QFontMetricsF(font).elidedText(
            self._operation.label, Qt.TextElideMode.ElideRight, text_rect.width()
        )
        painter.setFont(font)
        painter.setPen(style.TEXT_PRIMARY)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            label,
        )

    def _content_rect(self) -> QRectF:
        children = [c for c in self.childItems() if isinstance(c, OperationItem)]
        if not children:
            return QRectF(0, 0, style.NODE_WIDTH, style.NODE_HEIGHT)
        content = QRectF()
        for child in children:
            content = content.united(child.mapRectToParent(child.boundingRect()))
        padding = style.FRAME_PADDING
        return content.adjusted(
            -padding, -padding - style.FRAME_TITLE_HEIGHT, padding, padding
        )
