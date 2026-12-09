"""Graphics item drawing dependencies as an arrow between two items."""

import math
from typing import override

from PySide6.QtCore import QLineF, QPointF, QRectF, Qt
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
    QGraphicsSimpleTextItem,
    QStyleOptionGraphicsItem,
    QWidget,
)

from baby_plm.domain import Dependency
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.operation_item import OperationItem


class DependencyEdge(QGraphicsPathItem):
    """Arrow from the upstream item to the downstream item.

    An end of a dependency hidden in a collapsed group is shown by that
    group, so one arrow can stand for several dependencies: deleting the
    arrow deletes all of them.

    The arrow can be selected by a click near it, and is then drawn
    thicker and in the selection color.
    """

    def __init__(
        self,
        dependencies: tuple[Dependency, ...],
        source: OperationItem,
        target: OperationItem,
    ) -> None:
        super().__init__()
        self.dependencies = dependencies
        self.source = source
        self.target = target
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setZValue(0)
        source.attach_edge(self)
        target.attach_edge(self)
        self.adjust()

    def detach(self) -> None:
        """Unlink the edge from its nodes before removing it."""
        self.source.detach_edge(self)
        self.target.detach_edge(self)

    def adjust(self) -> None:
        """Redraw the arrow after an item moved or resized."""
        line = QLineF(self.source.center(), self.target.center())
        start = border_point(self.source.scene_rect(), line)
        end = border_point(self.target.scene_rect(), QLineF(line.p2(), line.p1()))
        self.setPath(arrow_path(QLineF(start, end)))

    # QGraphicsItem

    @override
    def shape(self) -> QPainterPath:
        stroker = QPainterPathStroker()
        stroker.setWidth(style.EDGE_HIT_WIDTH)
        return stroker.createStroke(self.path()) | self.path()

    @override
    def boundingRect(self) -> QRectF:
        return self.shape().boundingRect()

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
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(color, width))
        painter.setBrush(color)
        painter.drawPath(self.path())


class LinkPreview(QGraphicsPathItem):
    """Arrow following the mouse while a dependency is dragged.

    Dashed while it points at nothing, green over a valid target and red
    over an invalid one, with the reason of the refusal next to the mouse.
    """

    def __init__(self, source: OperationItem) -> None:
        super().__init__()
        self.source = source
        self.setZValue(10)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self._label = QGraphicsSimpleTextItem(self)
        self._label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)
        self._label.setBrush(style.LINK_INVALID)
        self.set_state(None, "")

    def set_state(self, valid: bool | None, message: str) -> None:
        """Color for no target (None), a valid or an invalid one, and a message."""
        if valid is None:
            color: QColor = style.LINK_PREVIEW
        else:
            color = style.LINK_VALID if valid else style.LINK_INVALID
        pen = QPen(color, style.EDGE_WIDTH)
        if valid is None:
            pen.setStyle(Qt.PenStyle.DashLine)
        self.setPen(pen)
        self.setBrush(color)
        self._label.setText(message)
        self._label.setVisible(bool(message))

    def follow(self, end: QPointF) -> None:
        """Draw the arrow from the source's port to ``end`` (scene coordinates)."""
        start = self.source.port.scenePos()
        self.setPath(arrow_path(QLineF(start, end)))
        self._label.setPos(end + QPointF(12, 12))


def border_point(rect: QRectF, line: QLineF) -> QPointF:
    """Point where ``line``, starting inside ``rect``, leaves it."""
    corners = [rect.topLeft(), rect.topRight(), rect.bottomRight(), rect.bottomLeft()]
    for a, b in zip(corners, corners[1:] + corners[:1], strict=True):
        kind, point = line.intersects(QLineF(a, b))
        if kind == QLineF.IntersectionType.BoundedIntersection:
            return point
    return line.p1()


def arrow_path(line: QLineF) -> QPainterPath:
    """Path of a line ending with an arrow head at ``line.p2()``."""
    path = QPainterPath(line.p1())
    path.lineTo(line.p2())
    if line.length() > 0:
        path.addPolygon(_arrow_head(line))
        path.closeSubpath()
    return path


def _arrow_head(line: QLineF) -> QPolygonF:
    angle = math.atan2(-line.dy(), line.dx())
    tip = line.p2()
    spread = math.pi / 7
    left = tip - QPointF(
        math.cos(angle + spread) * style.ARROW_SIZE,
        -math.sin(angle + spread) * style.ARROW_SIZE,
    )
    right = tip - QPointF(
        math.cos(angle - spread) * style.ARROW_SIZE,
        -math.sin(angle - spread) * style.ARROW_SIZE,
    )
    return QPolygonF([tip, left, right])
