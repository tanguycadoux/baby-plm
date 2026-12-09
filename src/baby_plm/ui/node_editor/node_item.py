"""Graphics item drawing one operation."""

from typing import TYPE_CHECKING, Any, override

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem, QStyleOptionGraphicsItem, QWidget

from baby_plm.domain import Operation, OperationId
from baby_plm.ui.formatting import format_duration
from baby_plm.ui.node_editor import style

if TYPE_CHECKING:
    from baby_plm.ui.node_editor.edge_item import DependencyEdge

GraphicsItemChange = QGraphicsItem.GraphicsItemChange


class OperationNode(QGraphicsItem):
    """A movable, selectable box showing an operation."""

    def __init__(self, operation: Operation) -> None:
        super().__init__()
        self._operation = operation
        self._edges: list[DependencyEdge] = []
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setZValue(1)

    @property
    def operation_id(self) -> OperationId:
        return self._operation.id

    @property
    def operation(self) -> Operation:
        return self._operation

    def set_operation(self, operation: Operation) -> None:
        """Show a new version of the same operation."""
        if operation != self._operation:
            self._operation = operation
            self.update()

    def center(self) -> QPointF:
        """Center of the node, in scene coordinates."""
        return self.mapToScene(self.boundingRect().center())

    def scene_rect(self) -> QRectF:
        return self.mapRectToScene(self.boundingRect())

    def attach_edge(self, edge: "DependencyEdge") -> None:
        self._edges.append(edge)

    def detach_edge(self, edge: "DependencyEdge") -> None:
        self._edges.remove(edge)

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
        self._paint_box(painter)
        self._paint_texts(painter)

    @override
    def itemChange(self, change: GraphicsItemChange, value: Any) -> Any:
        if change == GraphicsItemChange.ItemPositionHasChanged:
            for edge in self._edges:
                edge.adjust()
        return super().itemChange(change, value)

    # Painting

    def _paint_box(self, painter: QPainter) -> None:
        selected = self.isSelected()
        color = style.NODE_BORDER_SELECTED if selected else style.NODE_BORDER
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, 2.0 if selected else 1.0))
        painter.setBrush(style.NODE_FILL)
        rect = self.boundingRect().adjusted(1, 1, -1, -1)
        painter.drawRoundedRect(rect, style.NODE_RADIUS, style.NODE_RADIUS)

    def _paint_texts(self, painter: QPainter) -> None:
        text_rect = self.boundingRect().adjusted(
            style.NODE_PADDING, style.NODE_PADDING, -style.NODE_PADDING, 0
        )
        base_font = QFont(painter.font())
        title_font = QFont(base_font)
        title_font.setBold(True)
        line_height = self._draw_line(
            painter, text_rect, title_font, self._operation.label, primary=True
        )
        details = self._details()
        if details:
            text_rect.setTop(text_rect.top() + line_height + 4)
            self._draw_line(painter, text_rect, base_font, details, primary=False)

    def _draw_line(
        self, painter: QPainter, rect: QRectF, font: QFont, text: str, primary: bool
    ) -> float:
        metrics = QFontMetricsF(font)
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())
        painter.setFont(font)
        painter.setPen(style.TEXT_PRIMARY if primary else style.TEXT_SECONDARY)
        painter.drawText(rect, Qt.AlignmentFlag.AlignLeft, elided)
        return metrics.height()

    def _details(self) -> str:
        parts = []
        if self._operation.estimated_duration is not None:
            parts.append(format_duration(self._operation.estimated_duration))
        if self._operation.resource:
            parts.append(self._operation.resource)
        return " · ".join(parts)
