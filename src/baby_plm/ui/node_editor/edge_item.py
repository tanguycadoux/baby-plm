"""Graphics item drawing dependencies as an arrow between two items."""

import math

from PySide6.QtCore import QLineF, QPointF, QRectF
from PySide6.QtGui import QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QGraphicsPathItem

from baby_plm.domain import Dependency
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.operation_item import OperationItem


class DependencyEdge(QGraphicsPathItem):
    """Arrow from the upstream item to the downstream item.

    An end of a dependency hidden in a collapsed group is shown by that
    group, so one arrow can stand for several dependencies.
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
        self.setPen(QPen(style.EDGE_COLOR, 1.5))
        self.setBrush(style.EDGE_COLOR)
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
