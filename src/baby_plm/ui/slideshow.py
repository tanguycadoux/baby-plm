"""Fullscreen slideshow presenting the routing step by step.

The window only displays: the order of the steps is computed by the
domain (``presentation_order``) and the project is not edited while the
slideshow is shown (the window is modal).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import override

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from baby_plm.domain import (
    ImageRef,
    OperationId,
    PresentationStep,
    PresentationStrategy,
    Project,
)
from baby_plm.ui import strings
from baby_plm.ui.node_editor.scene import ItemOutline, representatives

MINIMAP_SIZE = QSize(320, 180)
MINIMAP_MARGIN = 12.0
BACKGROUND = "#eceef1"
TEXT = "#1f2933"
MUTED = "#6b7785"
ACCENT = "#2f6fde"

Key = Qt.Key
NEXT_KEYS = frozenset({Key.Key_Right, Key.Key_Down, Key.Key_Space, Key.Key_PageDown})
PREVIOUS_KEYS = frozenset({Key.Key_Left, Key.Key_Up, Key.Key_Backspace, Key.Key_PageUp})


@dataclass(frozen=True, slots=True)
class SlideshowOptions:
    """Choices made when starting the slideshow."""

    strategy: PresentationStrategy = PresentationStrategy.BY_BRANCH


class SlideshowOptionsDialog(QDialog):
    """Asks for the order of the steps."""

    def __init__(
        self,
        options: SlideshowOptions,
        parent: QWidget | None,
        title: str = strings.SLIDESHOW_OPTIONS_TITLE,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.by_branch = QRadioButton(strings.SLIDESHOW_BY_BRANCH)
        self.by_level = QRadioButton(strings.SLIDESHOW_BY_LEVEL)
        strategies = QButtonGroup(self)
        strategies.addButton(self.by_branch)
        strategies.addButton(self.by_level)
        by_branch = options.strategy is PresentationStrategy.BY_BRANCH
        self.by_branch.setChecked(by_branch)
        self.by_level.setChecked(not by_branch)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(strings.SLIDESHOW_ORDER))
        layout.addWidget(self.by_branch)
        layout.addWidget(self.by_level)
        layout.addWidget(buttons)

    def options(self) -> SlideshowOptions:
        """The options as currently chosen in the dialog."""
        strategy = (
            PresentationStrategy.BY_BRANCH
            if self.by_branch.isChecked()
            else PresentationStrategy.BY_LEVEL
        )
        return SlideshowOptions(strategy)


class SlideshowWindow(QWidget):
    """Separate window showing one presentation step at a time.

    Keyboard: arrows, Space, Page Up / Down to move, Home / End for the
    first and last steps, Escape to leave. Mouse: left click or wheel down
    for the next step, right click or wheel up for the previous one.
    """

    def __init__(
        self,
        project: Project,
        images: Mapping[ImageRef, bytes],
        steps: Sequence[PresentationStep],
        outlines: Mapping[OperationId, ItemOutline] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        if not steps:
            raise ValueError("A slideshow needs at least one step")
        self.setWindowTitle(strings.window_title(strings.SLIDESHOW_TITLE))
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(f"background: {BACKGROUND}; color: {TEXT};")
        self._project = project
        self._images = images
        self._steps = tuple(steps)
        self._index = 0
        self.breadcrumb = _label(MUTED, 16)
        self.progress = _label(MUTED, 16)
        self.progress.setWordWrap(False)
        self.progress.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom
        )
        self._texts = QHBoxLayout()
        self._texts.setSpacing(48)
        self._pictures = QHBoxLayout()
        self._pictures.setSpacing(48)
        self.minimap = Minimap(project, self._steps, outlines or {})
        self.minimap.setVisible(bool(outlines))
        heading = QVBoxLayout()
        heading.addWidget(self.breadcrumb)
        heading.addLayout(self._texts)
        heading.addStretch(1)
        top = QHBoxLayout()
        top.setSpacing(32)
        top.addLayout(heading, 1)
        top.addWidget(self.minimap, 0, Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 24, 48, 16)
        layout.setSpacing(16)
        layout.addLayout(top)
        layout.addLayout(self._pictures, 1)
        layout.addWidget(self.progress)
        self._show_step()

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

    def go_to(self, index: int) -> None:
        """Show the step at ``index``, kept within the first and last steps."""
        index = max(0, min(index, len(self._steps) - 1))
        if index != self._index:
            self._index = index
            self._show_step()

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
        key = Key(event.key())
        if key in NEXT_KEYS:
            self.next_step()
        elif key in PREVIOUS_KEYS:
            self.previous_step()
        elif key == Key.Key_Home:
            self.first_step()
        elif key == Key.Key_End:
            self.last_step()
        elif key == Key.Key_Escape:
            self.close()
        else:
            super().keyPressEvent(event)

    @override
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.next_step()
        elif event.button() == Qt.MouseButton.RightButton:
            self.previous_step()
        else:
            super().mousePressEvent(event)

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        delta = event.angleDelta().y()
        if delta < 0:
            self.next_step()
        elif delta > 0:
            self.previous_step()

    # Display

    def _show_step(self) -> None:
        step = self.current_step
        self.breadcrumb.setText(
            strings.SLIDESHOW_BREADCRUMB_SEPARATOR.join(
                self._project.get_operation(g).label for g in step.groups
            )
        )
        self.progress.setText(
            strings.slideshow_progress(self._index + 1, len(self._steps))
        )
        _clear(self._texts)
        _clear(self._pictures)
        for operation_id in step.operation_ids:
            self._texts.addWidget(self._operation_text(operation_id), 1)
            pictures = self._operation_pictures(operation_id)
            if pictures is not None:
                self._pictures.addWidget(pictures, 1)
        self.minimap.set_step(self._index)

    def _operation_text(self, operation_id: OperationId) -> QWidget:
        """Type, label and description of the operation."""
        operation = self._project.get_operation(operation_id)
        kind = self._project.get_operation_type(operation.type_id).name
        if self._project.is_group(operation_id):
            count = len(self._project.children_of(operation_id))
            kind = strings.slideshow_group_kind(kind, count)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        kind_label = _label(ACCENT, 18)
        kind_label.setText(kind)
        title = _label(TEXT, 40, bold=True)
        title.setText(operation.label)
        description = _label(TEXT, 22)
        description.setText(operation.description)
        description.setVisible(bool(operation.description.strip()))
        layout.addWidget(kind_label)
        layout.addWidget(title)
        layout.addWidget(description)
        layout.addStretch(1)
        return panel

    def _operation_pictures(self, operation_id: OperationId) -> QWidget | None:
        """Images of the operation side by side, or None if it has none."""
        operation = self._project.get_operation(operation_id)
        pixmaps = [p for p in map(self._pixmap, operation.images) if p is not None]
        if not pixmaps:
            return None
        panel = QWidget()
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)
        for pixmap in pixmaps:
            layout.addWidget(FittedImage(pixmap), 1)
        return panel

    def _pixmap(self, ref: ImageRef) -> QPixmap | None:
        data = self._images.get(ref)
        if data is None:
            return None
        pixmap = QPixmap()
        return pixmap if pixmap.loadFromData(data) else None


class StepState(Enum):
    """Where an item of the minimap stands relative to the step shown."""

    PAST = auto()
    CURRENT = auto()
    FUTURE = auto()


class Minimap(QWidget):
    """Overview of the node view: the step shown stands out, past ones are greyed.

    Items are drawn from their outlines in the node view. A collapsed
    group stands for the operations it hides; an expanded group frame is
    current only on its own introduction step.
    """

    def __init__(
        self,
        project: Project,
        steps: Sequence[PresentationStep],
        outlines: Mapping[OperationId, ItemOutline],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setFixedSize(MINIMAP_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._project = project
        self._outlines = dict(outlines)
        self._step_of = {
            o: index for index, step in enumerate(steps) for o in step.operation_ids
        }
        shown = representatives(project)
        self._represented: dict[OperationId, list[OperationId]] = {}
        for operation_id, item_id in shown.items():
            if item_id != operation_id or not outlines.get(item_id, _NODE).frame:
                self._represented.setdefault(item_id, []).append(operation_id)
        for item_id, outline in self._outlines.items():
            if outline.frame:
                self._represented[item_id] = [
                    item_id,
                    *project.descendants_of(item_id),
                ]
        self._links = {
            (shown[d.upstream], shown[d.downstream])
            for d in project.dependencies
            if shown[d.upstream] != shown[d.downstream]
        }
        self._step = 0

    def set_step(self, index: int) -> None:
        self._step = index
        self.update()

    def state(self, item_id: OperationId) -> StepState:
        """State of the item for the step shown."""
        outline = self._outlines.get(item_id, _NODE)
        if outline.frame:
            current = self._step_of.get(item_id) == self._step
        else:
            current = any(
                self._step_of.get(o) == self._step for o in self._represented[item_id]
            )
        if current:
            return StepState.CURRENT
        if all(
            self._step_of.get(o, -1) < self._step for o in self._represented[item_id]
        ):
            return StepState.PAST
        return StepState.FUTURE

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._outlines:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(MINIMAP_BORDER), 1))
        painter.setBrush(QColor(MINIMAP_BACKGROUND))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8
        )
        bounds = QRectF()
        for outline in self._outlines.values():
            bounds = bounds.united(outline.rect)
        area = QRectF(self.rect()).adjusted(
            MINIMAP_MARGIN, MINIMAP_MARGIN, -MINIMAP_MARGIN, -MINIMAP_MARGIN
        )
        scale = min(area.width() / bounds.width(), area.height() / bounds.height())
        offset = area.center() - bounds.center() * scale
        painter.translate(offset)
        painter.scale(scale, scale)
        self._paint_links(painter, 1.0 / scale)
        frames_first = sorted(
            self._outlines,
            key=lambda o: (
                not self._outlines[o].frame,
                len(self._project.ancestors_of(o)),
            ),
        )
        for item_id in frames_first:
            self._paint_item(painter, item_id, 1.0 / scale)
        painter.end()

    def _paint_links(self, painter: QPainter, pixel: float) -> None:
        painter.setPen(QPen(QColor(MINIMAP_LINK), 1.5 * pixel))
        for upstream, downstream in self._links:
            start = self._outlines.get(upstream)
            end = self._outlines.get(downstream)
            if start is None or end is None:
                continue
            painter.drawLine(
                QPointF(start.rect.right(), start.rect.center().y()),
                QPointF(end.rect.left(), end.rect.center().y()),
            )

    def _paint_item(
        self, painter: QPainter, item_id: OperationId, pixel: float
    ) -> None:
        outline = self._outlines[item_id]
        fill_name, border = MINIMAP_COLORS[self.state(item_id)]
        fill = QColor(fill_name)
        if outline.frame:
            fill.setAlpha(60)
        painter.setPen(QPen(QColor(border), 1.5 * pixel))
        painter.setBrush(fill)
        radius = 6 * pixel
        painter.drawRoundedRect(outline.rect, radius, radius)


_NODE = ItemOutline(QRectF(), frame=False)

MINIMAP_BACKGROUND = "#f8f9fa"
MINIMAP_BORDER = "#d0d5db"
MINIMAP_LINK = "#8a96a3"
MINIMAP_COLORS = {
    StepState.PAST: ("#d5d9de", "#b8bec6"),
    StepState.CURRENT: (ACCENT, "#1d4fa8"),
    StepState.FUTURE: ("#ffffff", "#5f6b7a"),
}


class FittedImage(QLabel):
    """An image scaled to fit its place, keeping its proportions."""

    def __init__(self, pixmap: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._pixmap = pixmap
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self.setMinimumSize(QSize(1, 1))

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        size = self.size().boundedTo(self._pixmap.size())
        self.setPixmap(
            self._pixmap.scaled(
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )


def _label(color: str, point_size: int, bold: bool = False) -> QLabel:
    label = QLabel()
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    font = label.font()
    font.setPointSize(point_size)
    font.setBold(bold)
    label.setFont(font)
    label.setStyleSheet(f"color: {color}; background: transparent;")
    return label


def _clear(layout: QHBoxLayout | QVBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.hide()  # deleted later: keep it from showing meanwhile
            widget.deleteLater()
