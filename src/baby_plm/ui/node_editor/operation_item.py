"""Base of the graphics items standing for an operation: nodes and group frames."""

from enum import Enum, auto
from typing import TYPE_CHECKING, Any, override

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QPixmap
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
    """How an item is outlined while a link or a selection is dragged over it."""

    VALID = auto()
    INVALID = auto()


class PortSide(Enum):
    """Side of a port: input on the left, output on the right."""

    INPUT = auto()
    """Left side: arrows from predecessors end here."""
    OUTPUT = auto()
    """Right side: arrows to successors start here."""


class OperationItem(QGraphicsItem):
    """A movable, selectable item showing an operation, that arrows attach to.

    Items nested in an expanded group are child items of its frame, so
    that moving the frame moves its content. Its ports are shown while the
    mouse is over the item, and on every item while a link is dragged.
    """

    def __init__(self, operation: Operation) -> None:
        super().__init__()
        self._operation = operation
        self._edges: list[DependencyEdge] = []
        self._highlight: LinkHighlight | None = None
        self._hovered = False
        self._linking = False
        self._cover: QPixmap | None = None
        self._warnings: tuple[str, ...] = ()
        self.setAcceptHoverEvents(True)
        self.setFlag(GraphicsItemFlag.ItemIsMovable)
        self.setFlag(GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setFlag(GraphicsItemFlag.ItemSendsScenePositionChanges)
        self.input_port = LinkPort(self, PortSide.INPUT)
        self.output_port = LinkPort(self, PortSide.OUTPUT)
        self._show_ports()

    def port(self, side: PortSide) -> "LinkPort":
        return self.input_port if side is PortSide.INPUT else self.output_port

    def port_anchor(self, side: PortSide) -> QPointF:
        """Center of a port, in item coordinates: middle of the left or right side."""
        rect = self.boundingRect()
        x = rect.left() if side is PortSide.INPUT else rect.right()
        return QPointF(x, rect.center().y())

    def place_ports(self) -> None:
        """Put the ports at their anchors, after the item was resized."""
        for port in (self.input_port, self.output_port):
            port.setPos(self.port_anchor(port.side))

    def set_linking(self, linking: bool) -> None:
        """Show the ports while a link is dragged, whether hovered or not."""
        self._linking = linking
        self._show_ports()

    def _show_ports(self) -> None:
        """Hidden ports are neither drawn nor clickable."""
        visible = self._hovered or self._linking
        self.input_port.setVisible(visible)
        self.output_port.setVisible(visible)

    @override
    def hoverEnterEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        self._hovered = True
        self._show_ports()
        super().hoverEnterEvent(event)

    @override
    def hoverLeaveEvent(self, event: QGraphicsSceneHoverEvent) -> None:
        self._hovered = False
        self._show_ports()
        super().hoverLeaveEvent(event)

    @property
    def highlight(self) -> LinkHighlight | None:
        return self._highlight

    def set_highlight(self, highlight: LinkHighlight | None) -> None:
        """Outline the item as a valid or invalid target, or not at all."""
        if highlight != self._highlight:
            self._highlight = highlight
            self.update()

    @property
    def warnings(self) -> tuple[str, ...]:
        """Texts of the validation warnings concerning the item."""
        return self._warnings

    @property
    def has_warning(self) -> bool:
        return bool(self._warnings)

    def set_warnings(self, warnings: tuple[str, ...]) -> None:
        """Outline the item as concerned by these warnings, shown in its tooltip."""
        if warnings != self._warnings:
            self._warnings = warnings
            self.setToolTip("\n".join(warnings))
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

    @property
    def cover(self) -> QPixmap | None:
        """Picture shown on the item (first image of the operation), if any."""
        return self._cover

    def set_cover(self, cover: QPixmap | None) -> None:
        """Show this picture on the item, or none."""
        if cover is None or self._cover is None:
            changed = cover is not self._cover
        else:
            changed = cover.cacheKey() != self._cover.cacheKey()
        if changed:
            self._cover = cover
            self.update()

    def paint_cover(self, painter: QPainter, rect: QRectF) -> None:
        """Draw the cover fitted in ``rect``, on a light square with a border."""
        if self._cover is None:
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setPen(QPen(style.COVER_BORDER, 1.0))
        painter.setBrush(style.COVER_BACKGROUND)
        painter.drawRoundedRect(rect, 3, 3)
        inner = rect.adjusted(1, 1, -1, -1)
        size = self._cover.size().scaled(
            inner.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio
        )
        target = QRectF(QPointF(0, 0), size.toSizeF())
        target.moveCenter(inner.center())
        painter.drawPixmap(target, self._cover, QRectF(self._cover.rect()))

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
        if self.isSelected():
            return QPen(style.NODE_BORDER_SELECTED, 2.0)
        if self._warnings:
            return QPen(style.WARNING_BORDER, style.WARNING_BORDER_WIDTH)
        return QPen(style.NODE_BORDER, 1.0)

    def has_plain_border(self) -> bool:
        """Whether the border is neither highlighted, selected nor warned."""
        return self._highlight is None and not self.isSelected() and not self._warnings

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
    """Handle on the side of an item, where arrows end or start.

    Dragging from the output port (right) draws a dependency to the item
    dropped on; dragging from the input port (left) draws one from it.
    The scene handles the drag; the port only shows where it starts, and
    is filled when the mouse is over it or when it is where a dragged
    link would attach.
    """

    def __init__(self, owner: OperationItem, side: PortSide) -> None:
        super().__init__(owner)
        self.side = side
        self._hovered = False
        self._emphasized = False
        self.setAcceptHoverEvents(True)
        self.setCursor(Qt.CursorShape.CrossCursor)

    @property
    def is_emphasized(self) -> bool:
        return self._emphasized

    def set_emphasized(self, emphasized: bool) -> None:
        """Fill the port: a dragged link would attach here."""
        if emphasized != self._emphasized:
            self._emphasized = emphasized
            self.update()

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
        filled = self._hovered or self._emphasized
        painter.setBrush(style.PORT_HOVER_FILL if filled else style.PORT_FILL)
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
