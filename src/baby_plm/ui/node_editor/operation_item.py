"""Base of the graphics items standing for an operation: nodes and group frames."""

from typing import TYPE_CHECKING, Any, override

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QGraphicsItem

from baby_plm.domain import Operation, OperationId
from baby_plm.ui.node_editor import style

if TYPE_CHECKING:
    from baby_plm.ui.node_editor.edge_item import DependencyEdge

GraphicsItemChange = QGraphicsItem.GraphicsItemChange
GraphicsItemFlag = QGraphicsItem.GraphicsItemFlag


class OperationItem(QGraphicsItem):
    """A movable, selectable item showing an operation, that arrows attach to.

    Items nested in an expanded group are child items of its frame, so
    that moving the frame moves its content.
    """

    def __init__(self, operation: Operation) -> None:
        super().__init__()
        self._operation = operation
        self._edges: list[DependencyEdge] = []
        self.setFlag(GraphicsItemFlag.ItemIsMovable)
        self.setFlag(GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setFlag(GraphicsItemFlag.ItemSendsScenePositionChanges)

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
        """Center of the item, in scene coordinates."""
        return self.mapToScene(self.boundingRect().center())

    def scene_rect(self) -> QRectF:
        return self.mapRectToScene(self.boundingRect())

    def attach_edge(self, edge: "DependencyEdge") -> None:
        self._edges.append(edge)

    def detach_edge(self, edge: "DependencyEdge") -> None:
        self._edges.remove(edge)

    def adjust_edges(self) -> None:
        for edge in self._edges:
            edge.adjust()

    def toggle_contains(self, point: QPointF) -> bool:
        """Whether ``point`` (item coordinates) is on the collapse/expand button."""
        return False

    def title_contains(self, point: QPointF) -> bool:
        """Whether ``point`` (item coordinates) is on the title of a group."""
        return False

    def child_geometry_changed(self) -> None:
        """Called when a child item moved; frames grow with their content."""

    # QGraphicsItem

    @override
    def itemChange(self, change: GraphicsItemChange, value: Any) -> Any:
        if change == GraphicsItemChange.ItemScenePositionHasChanged:
            self.adjust_edges()
        elif change == GraphicsItemChange.ItemPositionHasChanged:
            self.notify_parent()
        return super().itemChange(change, value)

    def notify_parent(self) -> None:
        parent = self.parentItem()
        if isinstance(parent, OperationItem):
            parent.child_geometry_changed()

    # Painting helpers

    def border_pen(self) -> QPen:
        selected = self.isSelected()
        color = style.NODE_BORDER_SELECTED if selected else style.NODE_BORDER
        return QPen(color, 2.0 if selected else 1.0)

    def paint_toggle(self, painter: QPainter, rect: QRectF, collapsed: bool) -> None:
        """Draw the collapse (minus) or expand (plus) button."""
        painter.setPen(QPen(style.NODE_BORDER, 1.0))
        painter.setBrush(style.NODE_FILL)
        painter.drawRoundedRect(rect, 3, 3)
        middle = rect.center()
        arm = rect.width() / 2 - 4
        painter.drawLine(
            QPointF(middle.x() - arm, middle.y()), QPointF(middle.x() + arm, middle.y())
        )
        if collapsed:
            painter.drawLine(
                QPointF(middle.x(), middle.y() - arm),
                QPointF(middle.x(), middle.y() + arm),
            )


def toggle_rect(top_right: QPointF) -> QRectF:
    """Square of the collapse/expand button, in the corner ``top_right``."""
    size, margin = style.TOGGLE_SIZE, style.TOGGLE_MARGIN
    return QRectF(top_right.x() - margin - size, top_right.y() + margin, size, size)
