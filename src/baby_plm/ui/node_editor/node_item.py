"""Graphics item drawing one operation, or a collapsed group, as a box."""

from typing import override

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QStyleOptionGraphicsItem, QWidget

from baby_plm.domain import Operation
from baby_plm.ui import strings
from baby_plm.ui.formatting import format_duration
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.operation_item import OperationItem, toggle_rect

BADGE_HEIGHT = 18.0


class OperationNode(OperationItem):
    """A box showing an operation.

    A collapsed group is shown as a node too, drawn as a stack of cards,
    with the number of operations it contains and an expand button.
    """

    def __init__(self, operation: Operation, group_size: int | None = None) -> None:
        super().__init__(operation)
        self._group_size = group_size
        self.setZValue(1)
        self.place_ports()

    @property
    def group_size(self) -> int | None:
        """Number of operations in the collapsed group, None for an operation."""
        return self._group_size

    def set_group_size(self, group_size: int | None) -> None:
        if group_size != self._group_size:
            self._group_size = group_size
            self.update()

    @property
    def is_collapsed_group(self) -> bool:
        return self._group_size is not None

    def toggle_rect(self) -> QRectF:
        return toggle_rect(QPointF(style.NODE_WIDTH - style.STACK_OFFSET, 0))

    def cover_rect(self) -> QRectF:
        """Square showing the first image, at the left of the box."""
        size = style.NODE_COVER_SIZE
        margin = style.COVER_MARGIN
        offset = style.STACK_OFFSET if self.is_collapsed_group else 0.0
        top = (style.NODE_HEIGHT - offset - size) / 2
        return QRectF(margin, top, size, size)

    @override
    def toggle_contains(self, point: QPointF) -> bool:
        return self.is_collapsed_group and self.toggle_rect().contains(point)

    # QGraphicsItem

    @override
    def boundingRect(self) -> QRectF:
        return QRectF(0, 0, style.NODE_WIDTH, style.NODE_HEIGHT)

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_box(painter)
        self.paint_cover(painter, self.cover_rect())
        self._paint_texts(painter)
        if self._group_size is not None:
            self.paint_toggle(painter, self.toggle_rect(), collapsed=True)
            self._paint_badge(painter, self._group_size)

    # Painting

    def _paint_box(self, painter: QPainter) -> None:
        rect = self.boundingRect().adjusted(1, 1, -1, -1)
        painter.setPen(self.border_pen())
        painter.setBrush(style.NODE_FILL)
        if self.is_collapsed_group:
            offset = style.STACK_OFFSET
            rect.adjust(0, 0, -offset, -offset)
            back = rect.translated(offset, offset)
            painter.drawRoundedRect(back, style.NODE_RADIUS, style.NODE_RADIUS)
        painter.drawRoundedRect(rect, style.NODE_RADIUS, style.NODE_RADIUS)

    def _paint_texts(self, painter: QPainter) -> None:
        right = style.NODE_PADDING
        if self.is_collapsed_group:
            right += style.TOGGLE_SIZE + style.STACK_OFFSET
        left = style.NODE_PADDING
        if self.cover is not None:
            left = self.cover_rect().right() + style.COVER_MARGIN
        text_rect = self.boundingRect().adjusted(left, style.NODE_PADDING, -right, 0)
        base_font = QFont(painter.font())
        title_font = QFont(base_font)
        title_font.setBold(True)
        line_height = self._draw_line(
            painter, text_rect, title_font, self._operation.label, primary=True
        )
        details = self.details_text()
        if details:
            text_rect.setTop(text_rect.top() + line_height + 4)
            if self.is_collapsed_group:
                text_rect.setRight(self._badge_rect(base_font).left() - 4)
            self._draw_line(painter, text_rect, base_font, details, primary=False)

    def _paint_badge(self, painter: QPainter, count: int) -> None:
        font = QFont(painter.font())
        font.setBold(False)
        rect = self._badge_rect(font)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(style.BADGE_FILL)
        painter.drawRoundedRect(rect, BADGE_HEIGHT / 2, BADGE_HEIGHT / 2)
        painter.setFont(font)
        painter.setPen(style.TEXT_PRIMARY)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, strings.group_size(count))

    def _badge_rect(self, font: QFont) -> QRectF:
        assert self._group_size is not None
        text = strings.group_size(self._group_size)
        width = QFontMetricsF(font).horizontalAdvance(text) + 12
        right = style.NODE_WIDTH - style.STACK_OFFSET - 8
        bottom = style.NODE_HEIGHT - style.STACK_OFFSET - 6
        return QRectF(right - width, bottom - BADGE_HEIGHT, width, BADGE_HEIGHT)

    def _draw_line(
        self, painter: QPainter, rect: QRectF, font: QFont, text: str, primary: bool
    ) -> float:
        metrics = QFontMetricsF(font)
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
        painter.setFont(font)
        painter.setPen(style.TEXT_PRIMARY if primary else style.TEXT_SECONDARY)
        painter.drawText(rect, Qt.AlignmentFlag.AlignLeft, elided)
        return metrics.height()

    def details_text(self) -> str:
        """Second line: the estimated duration (the resource is not shown for now)."""
        duration = self._operation.estimated_duration
        return format_duration(duration) if duration is not None else ""
