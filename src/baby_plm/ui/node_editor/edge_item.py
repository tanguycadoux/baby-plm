"""Graphics items drawing dependencies as arrows between the ports of two items."""

import math
from typing import Any, override

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsSceneMouseEvent,
    QGraphicsSimpleTextItem,
    QStyleOptionGraphicsItem,
    QWidget,
)

from baby_plm.domain import Dependency
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.operation_item import (
    LinkPort,
    OperationItem,
    PortSide,
)

GraphicsItemChange = QGraphicsItem.GraphicsItemChange

MIN_CURVE_OFFSET = 50.0
MAX_BEND_WIDTH = 2 * style.LAYOUT_COLUMN_GAP
"""Widest bend of a link: past it, a long link goes straight on its row."""
"""Smallest horizontal distance from a port to its Bézier control point."""


class ArrowItem(QGraphicsPathItem):
    """A curve from an output port to an input port, ending with an arrow head.

    ``path()`` is the open curve, which is only stroked; the head is a
    separate, filled polygon.
    """

    def __init__(self) -> None:
        super().__init__()
        self._head = QPolygonF()

    @property
    def head(self) -> QPolygonF:
        return QPolygonF(self._head)

    def set_ends(self, start: QPointF, end: QPointF) -> None:
        """Draw the arrow from ``start`` to ``end`` (scene coordinates)."""
        self.prepareGeometryChange()
        self._head = arrow_head(end)
        self.setPath(link_path(start, end))

    def draw(self, painter: QPainter, pen: QPen) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(self.path())
        painter.setPen(QPen(pen.color(), 1.0))
        painter.setBrush(pen.color())
        painter.drawPolygon(self._head)

    @override
    def boundingRect(self) -> QRectF:
        margin = style.EDGE_HIT_WIDTH
        rect = self.path().boundingRect().united(self._head.boundingRect())
        return rect.adjusted(-margin, -margin, margin, margin)


class AttachedArrow(ArrowItem):
    """Arrow between two items, redrawn when either of them moves."""

    def __init__(self, source: OperationItem, target: OperationItem) -> None:
        super().__init__()
        self.source = source
        self.target = target
        source.attach_edge(self)
        target.attach_edge(self)

    def detach(self) -> None:
        """Unlink the arrow from its items before removing it."""
        self.source.detach_edge(self)
        self.target.detach_edge(self)

    def adjust(self) -> None:
        """Redraw the arrow after an item moved or resized."""
        raise NotImplementedError


class DependencyEdge(AttachedArrow):
    """Arrow from the upstream item's output port to the downstream item's input.

    A dependency links siblings: its arrow joins two items of the same
    frame (or of the top level), and is hidden with them in a collapsed
    group.

    The arrow is selected only by a click near it (or ``select``), never
    by the rubber band, and is then drawn thicker and in the selection
    color. A main link of the automatic layout is drawn thicker too.
    """

    def __init__(
        self,
        dependency: Dependency,
        source: OperationItem,
        target: OperationItem,
    ) -> None:
        super().__init__(source, target)
        self.dependency = dependency
        self._may_select = False
        self._main = False
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        self.adjust()

    @override
    def adjust(self) -> None:
        self.set_ends(
            self.source.output_port.scenePos(), self.target.input_port.scenePos()
        )

    @property
    def is_main(self) -> bool:
        """Whether the arrow stands for a main link."""
        return self._main

    def set_main(self, main: bool) -> None:
        """Draw the arrow as a main link, or not."""
        if main != self._main:
            self._main = main
            self.update()

    def select(self, selected: bool = True) -> None:
        """Select or deselect the arrow (``setSelected`` cannot select it)."""
        self._may_select = True
        try:
            self.setSelected(selected)
        finally:
            self._may_select = False

    # QGraphicsItem

    @override
    def itemChange(self, change: GraphicsItemChange, value: Any) -> Any:
        if (
            change == GraphicsItemChange.ItemSelectedChange
            and value
            and not self._may_select
        ):
            return False  # the rubber band selects nodes and frames only
        return super().itemChange(change, value)

    @override
    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._may_select = True
        try:
            super().mousePressEvent(event)
        finally:
            self._may_select = False

    @override
    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        self._may_select = True
        try:
            super().mouseReleaseEvent(event)
        finally:
            self._may_select = False

    @override
    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(style.EDGE_HIT_WIDTH)
        shape = stroker.createStroke(self.path())
        head = QPainterPath()
        head.addPolygon(self.head)
        return shape.united(head)

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        selected = self.isSelected()
        color = style.EDGE_SELECTED if selected else style.EDGE_COLOR
        width = style.EDGE_SELECTED_WIDTH if selected else style.EDGE_WIDTH
        if self._main:
            width = max(width, style.EDGE_MAIN_WIDTH)
        self.draw(painter, QPen(color, width))


class PortLink(AttachedArrow):
    """Link deduced between a group's port and one of its children.

    From the input port of an expanded group (inner side of its frame) to
    a child without predecessor among its siblings, or from a child
    without successor to the output port. Drawn thin and dashed; it is
    neither selectable nor clickable, and never recorded. It joins the
    edges of the two ports, without arrow head: the frame is often close
    to its children, so the curve keeps no minimal offset.
    """

    def __init__(self, frame: OperationItem, child: OperationItem, side: PortSide):
        if side is PortSide.INPUT:
            super().__init__(frame, child)
        else:
            super().__init__(child, frame)
        self.side = side
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(False)
        self.setZValue(0)
        self.adjust()

    @override
    def adjust(self) -> None:
        radius = QPointF(style.PORT_RADIUS, 0)
        if self.side is PortSide.INPUT:
            start = self.source.input_port.scenePos() + radius
            end = self.target.input_port.scenePos() - radius
        else:
            start = self.source.output_port.scenePos() + radius
            end = self.target.output_port.scenePos() - radius
        self.prepareGeometryChange()
        self.setPath(link_path(start, end, min_offset=0.0))

    @override
    def shape(self) -> QPainterPath:
        return QPainterPath()  # never under the mouse

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        pen = QPen(style.PORT_LINK_COLOR, style.PORT_LINK_WIDTH)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(pen)
        painter.drawPath(self.path())


class LinkPreview(ArrowItem):
    """Arrow following the mouse while a dependency is dragged from a port.

    From an output port, the arrow starts at the port; from an input port,
    it ends there. Dashed while it points at nothing, green over a valid
    target and red over an invalid one, with the reason of the refusal
    next to the mouse.
    """

    def __init__(self, port: LinkPort) -> None:
        super().__init__()
        self.port = port
        self._color: QColor = style.LINK_PREVIEW
        self._dashed = True
        self.setZValue(10)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._label = QGraphicsSimpleTextItem(self)
        self._label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self._label.setBrush(style.LINK_INVALID)
        self.set_state(None, "")

    @property
    def owner(self) -> OperationItem:
        """Item the drag started from."""
        return self.port.owner

    @property
    def message(self) -> str:
        """Reason shown next to the mouse, empty if none."""
        return self._label.text()

    def set_state(self, valid: bool | None, message: str) -> None:
        """Color for no target (None), a valid or an invalid one, and a message."""
        if valid is None:
            self._color = style.LINK_PREVIEW
        else:
            self._color = style.LINK_VALID if valid else style.LINK_INVALID
        self._dashed = valid is None
        self._label.setText(message)
        self._label.setVisible(bool(message))
        self.update()

    def follow(self, point: QPointF, mouse: QPointF) -> None:
        """Draw the arrow between the dragged port and ``point``.

        ``point`` is the mouse, or the matching port of a valid target
        (scene coordinates); the message stays next to the ``mouse``.
        """
        anchor = self.port.scenePos()
        if self.port.side is PortSide.OUTPUT:
            self.set_ends(anchor, point)
        else:
            self.set_ends(point, anchor)
        self._label.setPos(mouse + QPointF(12, 12))

    @override
    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionGraphicsItem,
        widget: QWidget | None = None,
    ) -> None:
        pen = QPen(self._color, style.EDGE_WIDTH)
        if self._dashed:
            pen.setStyle(Qt.PenStyle.DashLine)
        self.draw(painter, pen)


def link_path(
    start: QPointF, end: QPointF, min_offset: float = MIN_CURVE_OFFSET
) -> QPainterPath:
    """Curve from an output port at ``start`` to an input port at ``end``.

    A horizontal cubic Bézier curve: it leaves ``start`` to the right and
    enters ``end`` from the left, so that an arrow going backwards (end
    left of start) still reads well. A long link goes straight along the
    row of ``start`` and only bends before ``end``, so that it does not
    cross the items laid out between them.
    """
    path = QPainterPath(start)
    if end.x() - start.x() > MAX_BEND_WIDTH:
        start = QPointF(end.x() - MAX_BEND_WIDTH, start.y())
        path.lineTo(start)
    offset = max(min_offset, abs(end.x() - start.x()) / 2)
    path.cubicTo(start + QPointF(offset, 0), end - QPointF(offset, 0), end)
    return path


def arrow_head(end: QPointF) -> QPolygonF:
    """Arrow head pointing into the input port at ``end``, tip on the port edge."""
    tip = end - QPointF(style.PORT_RADIUS, 0)
    spread = math.pi / 7
    size = style.ARROW_SIZE
    left = tip - QPointF(math.cos(spread) * size, math.sin(spread) * size)
    right = tip - QPointF(math.cos(spread) * size, -math.sin(spread) * size)
    return QPolygonF([tip, left, right])
