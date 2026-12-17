"""Camera tour: the routing presented step by step on the node view itself.

A separate fullscreen view of the node scene moves from one step to the
next with an animated zoom and pan. The step shown is outlined, the
operations already presented are greyed and those still to come are
dimmed. The order of the steps is computed by the domain
(``presentation_order``).

The tour is read only: its view does not pass any event to the scene and
the window is modal. The look of the items is changed while the tour is
shown and restored when it closes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import override

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QRect,
    QRectF,
    QSizeF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsColorizeEffect,
    QGraphicsItem,
    QGraphicsView,
    QWidget,
)

from baby_plm.app import cover_image
from baby_plm.domain import ImageRef, OperationId, PresentationStep, Project
from baby_plm.ui import strings
from baby_plm.ui.node_editor.edge_item import AttachedArrow, PortLink
from baby_plm.ui.node_editor.frame_item import GroupFrame
from baby_plm.ui.node_editor.operation_item import OperationItem, PortSide
from baby_plm.ui.node_editor.scene import NodeScene, representatives
from baby_plm.ui.slideshow import ACCENT, BACKGROUND, MUTED, TEXT
from baby_plm.ui.step_navigation import (
    navigate_by_button,
    navigate_by_key,
    navigate_by_wheel,
)

CAMERA_DURATION_MS = 600
"""Length of the move from one step to the next."""
CAMERA_MARGIN = 60.0
"""Room kept around the step, in scene units."""
MAX_TOUR_ZOOM = 1.0
"""Closest zoom: a single node is not blown up to the whole screen."""

PAST_OPACITY = 0.7
FUTURE_OPACITY = 0.3
PAST_TINT = QColor("#8a96a3")
HIGHLIGHT_MARGIN = 6.0
HIGHLIGHT_WIDTH = 3.0
"""Width of the outline of the step shown, in screen pixels."""
PROGRESS_MARGINS = (48, 16)
"""Right and bottom margins of the step number, as in the slideshow."""
PROGRESS_POINT_SIZE = 16

CARD_WIDTH_RATIO = 0.3
"""Share of the screen width taken by the card of the step."""
CARD_MIN_WIDTH = 320.0
CARD_MAX_WIDTH = 560.0
CARD_MARGIN = 32.0
CARD_PADDING = 24.0
CARD_SPACING = 12.0
CARD_GAP = 16.0
"""Gap between the cards of a step showing several operations."""
CARD_RADIUS = 12.0
CARD_FILL = "#ffffff"
CARD_BORDER = "#d0d5db"
CARD_KIND_POINT_SIZE = 13
CARD_TITLE_POINT_SIZE = 24

ItemFlag = QGraphicsItem.GraphicsItemFlag


class TourState(Enum):
    """How an item is shown for the step presented."""

    PAST = auto()
    """Every operation it stands for was presented: greyed."""
    CURRENT = auto()
    """It shows the step: outlined, and framed by the camera."""
    CONTEXT = auto()
    """Frame of a group whose content is being presented: shown as is."""
    FUTURE = auto()
    """Not presented yet: dimmed."""


def item_states(
    project: Project,
    steps: Sequence[PresentationStep],
    index: int,
    frames: Mapping[OperationId, bool],
) -> dict[OperationId, TourState]:
    """State of each shown item for the step at ``index``.

    ``frames`` maps each shown item to whether it is the frame of an
    expanded group. A collapsed group stands for the operations it hides;
    a frame is current only on its own introduction step.
    """
    step_of = {o: i for i, step in enumerate(steps) for o in step.operation_ids}
    shown = representatives(project)
    represented: dict[OperationId, list[OperationId]] = {}
    for operation_id, item_id in shown.items():
        represented.setdefault(item_id, []).append(operation_id)
    states: dict[OperationId, TourState] = {}
    for item_id, frame in frames.items():
        if frame:
            members = [item_id, *project.descendants_of(item_id)]
            current = step_of.get(item_id) == index
            context = any(step_of.get(o) == index for o in members[1:])
        else:
            members = represented.get(item_id, [item_id])
            current = any(step_of.get(o) == index for o in members)
            context = False
        if current:
            states[item_id] = TourState.CURRENT
        elif context:
            states[item_id] = TourState.CONTEXT
        elif all(step_of.get(o, -1) < index for o in members):
            states[item_id] = TourState.PAST
        else:
            states[item_id] = TourState.FUTURE
    return states


def link_state(ends: Sequence[TourState]) -> TourState:
    """State of an arrow from those of the items it joins."""
    if TourState.FUTURE in ends:
        return TourState.FUTURE
    if TourState.CURRENT in ends or TourState.CONTEXT in ends:
        return TourState.CURRENT
    return TourState.PAST


def card_width(viewport_width: float) -> float:
    """Width of the card showing the step, on the left of the screen."""
    return min(max(viewport_width * CARD_WIDTH_RATIO, CARD_MIN_WIDTH), CARD_MAX_WIDTH)


def camera_rect(
    content: QRectF,
    viewport: QSizeF,
    margin: float = CAMERA_MARGIN,
    max_zoom: float = MAX_TOUR_ZOOM,
) -> QRectF:
    """Scene area to show so that ``content`` fills the viewport.

    The area has the proportions of the viewport, keeps ``margin``
    around the content and is never smaller than the viewport at
    ``max_zoom``.
    """
    width = max(content.width() + 2 * margin, viewport.width() / max_zoom)
    height = max(content.height() + 2 * margin, viewport.height() / max_zoom)
    aspect = viewport.width() / viewport.height()
    if width / height < aspect:
        width = height * aspect
    else:
        height = width / aspect
    rect = QRectF(0, 0, width, height)
    rect.moveCenter(content.center())
    return rect


@dataclass(frozen=True, slots=True)
class _Look:
    """What the tour changes on an item, to put it back afterwards."""

    opacity: float
    ignores_parent_opacity: bool


class CameraTourWindow(QGraphicsView):
    """Fullscreen view of the node scene following the presentation steps.

    Navigation with the keyboard and the mouse as in the slideshow (see
    ``step_navigation``). The step number is shown at the bottom right.

    A card on the left shows each operation of the step larger than its
    node: type, whole title and cover image (``images`` holds the image
    data). The camera frames the step in the rest of the screen.
    """

    def __init__(
        self,
        scene: NodeScene,
        project: Project,
        steps: Sequence[PresentationStep],
        parent: QWidget | None = None,
        duration_ms: int = CAMERA_DURATION_MS,
        images: Mapping[ImageRef, bytes] | None = None,
    ) -> None:
        super().__init__(scene, parent)
        if not steps:
            raise ValueError("A camera tour needs at least one step")
        self.setWindowFlag(Qt.WindowType.Window)
        self.setWindowTitle(strings.window_title(strings.CAMERA_TOUR_TITLE))
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setInteractive(False)  # read only: no event reaches the scene
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self._scene = scene
        self._project = project
        self._steps = tuple(steps)
        self._images = dict(images or {})
        self._pixmaps: dict[ImageRef, QPixmap | None] = {}
        self._index = 0
        self._items = scene.operation_items()
        self._frames = {o: isinstance(i, GroupFrame) for o, i in self._items.items()}
        self._links = scene.links()
        self._states: dict[OperationId, TourState] = {}
        self._selection = scene.selectedItems()
        scene.clearSelection()
        self._looks = self._save_looks()
        self._target = QRectF()
        self._camera = QVariantAnimation(self)
        self._camera.setDuration(duration_ms)
        self._camera.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._camera.valueChanged.connect(self._frame)
        self._restored = False
        self._show_step(animate=False)

    # Navigation

    @property
    def index(self) -> int:
        """Index of the step shown, from 0."""
        return self._index

    @property
    def step_count(self) -> int:
        return len(self._steps)

    @property
    def current_step(self) -> PresentationStep:
        return self._steps[self._index]

    @property
    def camera_target(self) -> QRectF:
        """Scene area the camera shows, or moves to, for the step."""
        return QRectF(self._target)

    def state(self, operation_id: OperationId) -> TourState:
        """State of the item showing the operation, for the step shown."""
        return self._states[operation_id]

    def go_to(self, index: int) -> None:
        """Show the step at ``index``, kept within the first and last steps."""
        index = max(0, min(index, len(self._steps) - 1))
        if index != self._index:
            self._index = index
            self._show_step(animate=True)

    def next_step(self) -> None:
        self.go_to(self._index + 1)

    def previous_step(self) -> None:
        self.go_to(self._index - 1)

    def first_step(self) -> None:
        self.go_to(0)

    def last_step(self) -> None:
        self.go_to(len(self._steps) - 1)

    # Qt events

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if navigate_by_key(self, event.key()):
            event.accept()
        else:
            event.ignore()

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        navigate_by_button(self, event.button())
        event.accept()

    @override
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        navigate_by_button(self, event.button())  # the second click of a pair
        event.accept()

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        navigate_by_wheel(self, event.angleDelta().y())
        event.accept()

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._camera.stop()
        self._target = self._step_camera_rect()
        self._frame(self._target)

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        self._camera.stop()
        self._restore()
        super().closeEvent(event)

    @override
    def drawBackground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        painter.fillRect(rect, QColor(BACKGROUND))

    @override
    def drawForeground(self, painter: QPainter, rect: QRectF | QRect) -> None:
        painter.save()
        painter.setOpacity(1.0)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(ACCENT), HIGHLIGHT_WIDTH)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        margin = HIGHLIGHT_MARGIN
        for item in self._current_items():
            outline = item.scene_rect().adjusted(-margin, -margin, margin, margin)
            painter.drawRoundedRect(outline, 12, 12)
        painter.resetTransform()
        self._paint_cards(painter)
        font = QFont(self.font())
        font.setPointSize(PROGRESS_POINT_SIZE)
        painter.setFont(font)
        painter.setPen(QColor(MUTED))
        right, bottom = PROGRESS_MARGINS
        area = QRectF(self.viewport().rect()).adjusted(0, 0, -right, -bottom)
        painter.drawText(
            area,
            int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom),
            strings.slideshow_progress(self._index + 1, len(self._steps)),
        )
        painter.restore()

    # Display

    def _show_step(self, animate: bool) -> None:
        self._states = item_states(
            self._project, self._steps, self._index, self._frames
        )
        for operation_id, item in self._items.items():
            parent_id = self._project.parent_of(operation_id)
            if parent_id in self._states and self._states[parent_id] is TourState.PAST:
                _inherit(item)  # greyed with its frame: not twice
            else:
                _apply(item, self._states[operation_id])
        for link in self._links:
            _apply(link, link_state(self._link_ends(link)))
        self._move_camera(self._step_camera_rect(), animate)
        self.viewport().update()

    def _link_ends(self, link: AttachedArrow) -> list[TourState]:
        ends = [link.source, link.target]
        if isinstance(link, PortLink):  # the frame is only the context
            ends = [link.target if link.side is PortSide.INPUT else link.source]
        return [self._states[end.operation_id] for end in ends]

    def _current_items(self) -> list[OperationItem]:
        return [
            self._items[o]
            for o, state in self._states.items()
            if state is TourState.CURRENT
        ]

    def _step_camera_rect(self) -> QRectF:
        content = QRectF()
        for item in self._current_items():
            content = content.united(item.scene_rect())
        viewport = self.viewport().size().toSizeF()
        if viewport.isEmpty():
            return content
        left = card_width(viewport.width()) + CARD_MARGIN
        free = QSizeF(max(viewport.width() - left, 1.0), viewport.height())
        rect = camera_rect(content, free)
        scale = free.width() / rect.width()
        return rect.adjusted(-left / scale, 0, 0, 0)

    def _move_camera(self, target: QRectF, animate: bool) -> None:
        self._camera.stop()
        start = self.mapToScene(self.viewport().rect()).boundingRect()
        self._target = target
        if not animate or self._camera.duration() <= 0 or not self.isVisible():
            self._frame(target)
            return
        self._camera.setStartValue(start)
        self._camera.setEndValue(target)
        self._camera.start()

    def _frame(self, rect: object) -> None:
        if isinstance(rect, QRectF) and not rect.isEmpty():
            self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    # Cards of the step

    def _paint_cards(self, painter: QPainter) -> None:
        """Cards of the step's operations, stacked on the left of the screen."""
        viewport = QRectF(self.viewport().rect())
        width = card_width(viewport.width())
        operation_ids = self.current_step.operation_ids
        count = len(operation_ids)
        room = viewport.height() - 2 * CARD_MARGIN - (count - 1) * CARD_GAP
        cards = [self._card(o, width, room / count) for o in operation_ids]
        total = sum(c.height for c in cards) + (count - 1) * CARD_GAP
        top = max(CARD_MARGIN, (viewport.height() - total) / 2)
        for card in cards:
            card.paint(painter, QPointF(CARD_MARGIN, top))
            top += card.height + CARD_GAP

    def _card(
        self, operation_id: OperationId, width: float, max_height: float
    ) -> "_Card":
        project = self._project
        operation = project.get_operation(operation_id)
        kind = project.get_operation_type(operation.type_id).name
        if project.is_group(operation_id):
            count = len(project.children_of(operation_id))
            kind = strings.slideshow_group_kind(kind, count)
        pixmap = self.card_image(operation_id)
        return _Card(kind, operation.label, pixmap, width, max_height, self.font())

    def card_image(self, operation_id: OperationId) -> QPixmap | None:
        """Image shown on the card of the operation, if any."""
        ref = cover_image(self._project, operation_id)
        return self._pixmap(ref) if ref is not None else None

    def _pixmap(self, ref: ImageRef) -> QPixmap | None:
        if ref not in self._pixmaps:
            data = self._images.get(ref)
            pixmap = QPixmap()
            loaded = data is not None and pixmap.loadFromData(data)
            self._pixmaps[ref] = pixmap if loaded else None
        return self._pixmaps[ref]

    # Look of the items

    def _save_looks(self) -> dict[QGraphicsItem, _Look]:
        items: list[QGraphicsItem] = [*self._items.values(), *self._links]
        return {
            item: _Look(
                item.opacity(),
                bool(item.flags() & ItemFlag.ItemIgnoresParentOpacity),
            )
            for item in items
        }

    def _restore(self) -> None:
        """Put the items back as they were before the tour."""
        if self._restored:
            return
        self._restored = True
        for item, look in self._looks.items():
            item.setGraphicsEffect(None)  # type: ignore[arg-type]  # stubs forbid None
            item.setOpacity(look.opacity)
            item.setFlag(ItemFlag.ItemIgnoresParentOpacity, look.ignores_parent_opacity)
        for item in self._selection:
            item.setSelected(True)


class _Card:
    """Laid out card of one operation: type, whole title, then its image."""

    def __init__(
        self,
        kind: str,
        title: str,
        pixmap: QPixmap | None,
        width: float,
        max_height: float,
        base: QFont,
    ) -> None:
        self.kind, self.title, self.width = kind, title, width
        self.kind_font = QFont(base)
        self.kind_font.setPointSize(CARD_KIND_POINT_SIZE)
        self.title_font = QFont(base)
        self.title_font.setPointSize(CARD_TITLE_POINT_SIZE)
        self.title_font.setBold(True)
        inner = width - 2 * CARD_PADDING
        self.kind_height = QFontMetricsF(self.kind_font).height()
        self.title_height = (
            QFontMetricsF(self.title_font)
            .boundingRect(QRectF(0, 0, inner, 1e6), _WRAP, title)
            .height()
        )
        texts = self.kind_height + CARD_SPACING + self.title_height
        self.pixmap = pixmap
        self.image = QSizeF()
        room = max_height - 2 * CARD_PADDING - texts - CARD_SPACING
        if pixmap is not None and not pixmap.isNull() and room > 0:
            self.image = (
                pixmap.size()
                .toSizeF()
                .scaled(QSizeF(inner, room), Qt.AspectRatioMode.KeepAspectRatio)
            )
        image = self.image.height() + CARD_SPACING if not self.image.isEmpty() else 0
        self.height = 2 * CARD_PADDING + texts + image

    def paint(self, painter: QPainter, origin: QPointF) -> None:
        rect = QRectF(origin, QSizeF(self.width, self.height))
        painter.setPen(QPen(QColor(CARD_BORDER), 1))
        painter.setBrush(QColor(CARD_FILL))
        painter.drawRoundedRect(rect, CARD_RADIUS, CARD_RADIUS)
        inner = rect.adjusted(CARD_PADDING, CARD_PADDING, -CARD_PADDING, 0)
        y = inner.top()
        painter.setFont(self.kind_font)
        painter.setPen(QColor(ACCENT))
        painter.drawText(
            QRectF(inner.left(), y, inner.width(), self.kind_height),
            int(Qt.AlignmentFlag.AlignLeft),
            self.kind,
        )
        y += self.kind_height + CARD_SPACING
        painter.setFont(self.title_font)
        painter.setPen(QColor(TEXT))
        painter.drawText(
            QRectF(inner.left(), y, inner.width(), self.title_height),
            _WRAP,
            self.title,
        )
        y += self.title_height + CARD_SPACING
        if self.pixmap is not None and not self.image.isEmpty():
            target = QRectF(QPointF(0, y), self.image)
            target.moveLeft(inner.left() + (inner.width() - self.image.width()) / 2)
            painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))


_WRAP = int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap)


def _inherit(item: QGraphicsItem) -> None:
    """Show the item as its frame: a greyed frame greys all its content."""
    item.setGraphicsEffect(None)  # type: ignore[arg-type]  # stubs forbid None
    item.setFlag(ItemFlag.ItemIgnoresParentOpacity, False)
    item.setOpacity(1.0)


def _apply(item: QGraphicsItem, state: TourState) -> None:
    """Grey, dim or show the item as is, whatever its parent frame looks like."""
    item.setFlag(ItemFlag.ItemIgnoresParentOpacity, True)
    if state is TourState.PAST:
        item.setOpacity(PAST_OPACITY)
        if not isinstance(item.graphicsEffect(), QGraphicsColorizeEffect):
            effect = QGraphicsColorizeEffect()
            effect.setColor(PAST_TINT)
            item.setGraphicsEffect(effect)
        return
    item.setGraphicsEffect(None)  # type: ignore[arg-type]  # stubs forbid None
    item.setOpacity(FUTURE_OPACITY if state is TourState.FUTURE else 1.0)
