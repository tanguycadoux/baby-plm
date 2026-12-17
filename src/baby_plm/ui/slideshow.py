"""Fullscreen slideshow presenting the routing step by step.

The window only displays: the order of the steps is computed by the
domain (``presentation_order``) and the project is not edited while the
slideshow is shown (the window is modal).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import override

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent, QPixmap, QResizeEvent, QWheelEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGraphicsOpacityEffect,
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

TRANSITION_MS = 250
BACKGROUND = "#1e2228"
TEXT = "#f0f0f0"
MUTED = "#9aa3ad"
ACCENT = "#6fa8dc"

Key = Qt.Key
NEXT_KEYS = frozenset({Key.Key_Right, Key.Key_Down, Key.Key_Space, Key.Key_PageDown})
PREVIOUS_KEYS = frozenset({Key.Key_Left, Key.Key_Up, Key.Key_Backspace, Key.Key_PageUp})


@dataclass(frozen=True, slots=True)
class SlideshowOptions:
    """Choices made when starting the slideshow."""

    strategy: PresentationStrategy = PresentationStrategy.BY_BRANCH
    transitions: bool = True


class SlideshowOptionsDialog(QDialog):
    """Asks for the order of the steps and whether to animate transitions."""

    def __init__(self, options: SlideshowOptions, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(strings.SLIDESHOW_OPTIONS_TITLE)
        self.by_branch = QRadioButton(strings.SLIDESHOW_BY_BRANCH)
        self.by_level = QRadioButton(strings.SLIDESHOW_BY_LEVEL)
        strategies = QButtonGroup(self)
        strategies.addButton(self.by_branch)
        strategies.addButton(self.by_level)
        by_branch = options.strategy is PresentationStrategy.BY_BRANCH
        self.by_branch.setChecked(by_branch)
        self.by_level.setChecked(not by_branch)
        self.transitions = QCheckBox(strings.SLIDESHOW_TRANSITIONS)
        self.transitions.setChecked(options.transitions)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(strings.SLIDESHOW_ORDER))
        layout.addWidget(self.by_branch)
        layout.addWidget(self.by_level)
        layout.addSpacing(8)
        layout.addWidget(self.transitions)
        layout.addWidget(buttons)

    def options(self) -> SlideshowOptions:
        """The options as currently chosen in the dialog."""
        strategy = (
            PresentationStrategy.BY_BRANCH
            if self.by_branch.isChecked()
            else PresentationStrategy.BY_LEVEL
        )
        return SlideshowOptions(strategy, self.transitions.isChecked())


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
        transitions: bool = True,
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
        self.transitions = transitions
        self._animation: QPropertyAnimation | None = None
        self.breadcrumb = _label(MUTED, 16)
        self.progress = _label(MUTED, 16)
        self.progress.setAlignment(Qt.AlignmentFlag.AlignRight)
        self._slide = QWidget()
        self._slide_layout = QHBoxLayout(self._slide)
        self._slide_layout.setSpacing(48)
        help_label = _label(MUTED, 12)
        help_label.setText(strings.SLIDESHOW_HELP)
        help_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header = QHBoxLayout()
        header.addWidget(self.breadcrumb, 1)
        header.addWidget(self.progress)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(48, 24, 48, 16)
        layout.addLayout(header)
        layout.addWidget(self._slide, 1)
        layout.addWidget(help_label)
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
        _clear(self._slide_layout)
        for operation_id in step.operation_ids:
            self._slide_layout.addWidget(self._operation_panel(operation_id), 1)
        self._animate()

    def _operation_panel(self, operation_id: OperationId) -> QWidget:
        operation = self._project.get_operation(operation_id)
        kind = self._project.get_operation_type(operation.type_id).name
        if self._project.is_group(operation_id):
            count = len(self._project.children_of(operation_id))
            kind = strings.slideshow_group_kind(kind, count)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setSpacing(16)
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
        pixmaps = [p for p in map(self._pixmap, operation.images) if p is not None]
        if pixmaps:
            images = QHBoxLayout()
            images.setSpacing(24)
            for pixmap in pixmaps:
                images.addWidget(FittedImage(pixmap), 1)
            layout.addLayout(images, 1)
        else:
            layout.addStretch(1)
        return panel

    def _pixmap(self, ref: ImageRef) -> QPixmap | None:
        data = self._images.get(ref)
        if data is None:
            return None
        pixmap = QPixmap()
        return pixmap if pixmap.loadFromData(data) else None

    def _animate(self) -> None:
        """Fade the new step in, if transitions are on."""
        if self._animation is not None:
            self._animation.stop()
            self._animation = None
        if not self.transitions:
            self._slide.setGraphicsEffect(None)  # type: ignore[arg-type]
            return
        effect = QGraphicsOpacityEffect(self._slide)
        self._slide.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", self)
        animation.setDuration(TRANSITION_MS)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.start()
        self._animation = animation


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


def _clear(layout: QHBoxLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.hide()  # deleted later: keep it from showing meanwhile
            widget.deleteLater()
