"""View of the node scene, with zoom and pan."""

from typing import override

from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QWheelEvent
from PySide6.QtWidgets import QGraphicsView, QWidget

from baby_plm.ui.node_editor.scene import NodeScene

MIN_ZOOM = 0.1
MAX_ZOOM = 4.0
ZOOM_STEP = 1.25
FIT_MARGIN = 40.0

Anchor = QGraphicsView.ViewportAnchor


class NodeView(QGraphicsView):
    """Zoom with the wheel, pan with the middle button, select with a rubber band."""

    def __init__(self, scene: NodeScene, parent: QWidget | None = None) -> None:
        super().__init__(scene, parent)
        self._scene = scene
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        # Select a group frame only when it is entirely in the rubber band.
        self.setRubberBandSelectionMode(Qt.ItemSelectionMode.ContainsItemShape)
        self.setTransformationAnchor(Anchor.AnchorUnderMouse)
        # The details panel follows the width of its content: anchored at
        # the center, the scene would shift under the mouse at each click.
        self.setResizeAnchor(Anchor.NoAnchor)
        self._pan_origin: QPoint | None = None

    @property
    def zoom(self) -> float:
        """Current scale factor (1 is actual size)."""
        return self.transform().m11()

    def zoom_in(self) -> None:
        self.zoom_by(ZOOM_STEP)

    def zoom_out(self) -> None:
        self.zoom_by(1 / ZOOM_STEP)

    def zoom_by(self, factor: float) -> None:
        """Scale the view, keeping the zoom within its limits."""
        target = min(max(self.zoom * factor, MIN_ZOOM), MAX_ZOOM)
        factor = target / self.zoom
        self.scale(factor, factor)

    def reset_zoom(self) -> None:
        self.resetTransform()

    def fit_all(self) -> None:
        """Show every node, without zooming past actual size."""
        scene = self.scene()
        items = scene.itemsBoundingRect() if scene else None
        if items is None or items.isEmpty():
            self.reset_zoom()
            self.centerOn(0, 0)
            return
        margin = FIT_MARGIN
        self.fitInView(
            items.adjusted(-margin, -margin, margin, margin),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        if self.zoom > 1:
            self.reset_zoom()
            self.centerOn(items.center())
        elif self.zoom < MIN_ZOOM:
            self.zoom_by(1)

    def center_on_selection(self) -> None:
        """Center the view on the selected operations, keeping the zoom."""
        rect = self._scene.selection_rect()
        if not rect.isEmpty():
            self.centerOn(rect.center())

    def show_selection(self) -> None:
        """Scroll so that the selected items are in sight, if they fit."""
        scene = self.scene()
        if scene is None:
            return
        rect = QRectF()
        for item in scene.selectedItems():
            rect = rect.united(item.sceneBoundingRect())
        if not rect.isEmpty():
            self.ensureVisible(rect, int(FIT_MARGIN), int(FIT_MARGIN))

    # Qt events

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta:
            self.zoom_by(ZOOM_STEP if delta > 0 else 1 / ZOOM_STEP)
        event.accept()

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_origin = event.position().toPoint()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._pan_origin is not None:
            position = event.position().toPoint()
            delta = position - self._pan_origin
            self._pan_origin = position
            self._scroll_by(delta)
            event.accept()
            return
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.MiddleButton:
            self._pan_origin = None
            self.viewport().unsetCursor()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _scroll_by(self, delta: QPoint) -> None:
        horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
        horizontal.setValue(horizontal.value() - delta.x())
        vertical.setValue(vertical.value() - delta.y())
