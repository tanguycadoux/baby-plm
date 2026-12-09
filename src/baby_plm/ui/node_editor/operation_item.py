"""Base of the graphics items standing for an operation: nodes and group frames."""

from enum import Enum, auto
from typing import TYPE_CHECKING, Any, override

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsSceneHoverEvent,
    QStyleOptionGraphicsItem,
    QWidget,
)

from baby_plm.domain import Operation, OperationId
from baby_plm.ui.node_editor import style

if TYPE_CHECKING:
    from baby_plm.ui.node_editor.edge_item import DependencyEdge

GraphicsItemChange = QGraphicsItem.GraphicsItemChange
GraphicsItemFlag = QGraphicsItem.GraphicsItemFlag


class LinkHighlight(Enum):
    """How an item is outlined while a link is dragged over it."""

    VALID = auto()
    INVALID = auto()


class OperationItem(QGraphicsItem):
    """A movable, selectable item showing an operation, that arrows attach to.

    Items nested in an expanded group are child items of its frame, so
    that moving the frame moves its content.
    """

    def __init__(self, operation: Operation) -> None:
        super().__init__()
        self._operation = operation
        self._edges: list[DependencyEdge] = []
        self._highlight: LinkHighlight | None = None
        self.setFlag(GraphicsItemFlag.ItemIsMovable)
        self.setFlag(GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setFlag(GraphicsItemFlag.ItemSendsScenePositionChanges)
        self.port = LinkPort(self)

    def port_anchor(self) -> QPointF:
        """Where the link port sits, in item coordinates: middle of the right side."""
        rect = self.boundingRect()
        return QPointF(rect.right(), rect.center().y())

    def place_port(self) -> None:
        """Put the link port at its anchor, after the item was resized."""
        self.port.setPos(self.port_anchor())

    @property
    def highlight(self) -> LinkHighlight | None:
        return self._highlight

    def set_highlight(self, highlight: LinkHighlight | None) -> None:
        """Outline the item as a valid or invalid link target, or not at all."""
        if highlight != self._highlight:
            self._highlight = highlight
            self.update()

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
        if self._highlight is not None:
            color = (
                style.LINK_VALID
                if self._highlight is LinkHighlight.VALID
                else style.LINK_INVALID
            )
            return QPen(color, style.LINK_HIGHLIGHT_WIDTH)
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


class LinkPort(QGraphicsItem):
    """Handle on the right side of an item: dragging from it draws a dependency.

    The scene handles the drag; the port only shows where it starts, and
    highlights when the mouse is over it.
    """

    def __init__(self, owner: OperationItem) -> None:
        super().__init__(owner)
        self._hovered = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    @property
    def owner(self) -> OperationItem:
        owner = self.parentItem()
        assert isinstance(owner, OperationItem)
        return owner

    @override
    def boundingRect(self) -> QRectF:
        radius = style.PORT_HIT_RADIUS
        return QRectF(-radius, -radius, 2 * radius, 2 * radius)

    @override
    def shape(self) -> QPainterPath:
        path = QPainterPath()
        path.addEllipse(self.boundingRect())
        return path

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(style.NODE_BORDER, 1.0))
        painter.setBrush(style.PORT_HOVER_FILL if self._hovered else style.PORT_FILL)
        radius = style.PORT_RADIUS
        painter.drawEllipse(QPointF(0, 0), radius, radius)

    @override
    def hoverEnterEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        self._hovered = True
        self.update()
        super().hoverEnterEvent(event)

    @override
    def hoverLeaveEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        self._hovered = False
        self.update()
        super().hoverLeaveEvent(event)
