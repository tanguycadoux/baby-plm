"""Images of an operation in the details panel, and their enlarged view."""

from pathlib import Path
from typing import override

from PySide6.QtCore import (
    QBuffer,
    QByteArray,
    QIODevice,
    QMimeData,
    QPoint,
    QSize,
    Qt,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QClipboard,
    QContextMenuEvent,
    QDrag,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QGuiApplication,
    QIcon,
    QImage,
    QImageWriter,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPixmap,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QDialog,
    QGraphicsPixmapItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLabel,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from baby_plm.app import (
    Document,
    InvalidImageError,
    add_operation_images,
    is_supported_image,
    move_operation_image,
    read_image_file,
    remove_operation_images,
)
from baby_plm.domain import ImageRef, OperationId
from baby_plm.ui import strings
from baby_plm.ui.prompts import Prompts

THUMBNAIL_SIZE = 96
LIST_HEIGHT = THUMBNAIL_SIZE + 34
VIEWER_SIZE = (900, 700)
ZOOM_STEP = 1.25
MIN_ZOOM, MAX_ZOOM = 0.05, 20.0
GRID_PADDING = QSize(12, 12)
LIST_STYLE = (
    "QListView::item { border-radius: 4px; padding: 2px; }"
    "QListView::item:selected { background: palette(highlight); }"
)
REF_ROLE = Qt.ItemDataRole.UserRole
REORDER_MIME_TYPE = "application/x-baby-plm-image-ref"


class ImageList(QListWidget):
    """Thumbnails of the images, where images and image files can be dropped.

    A thumbnail dragged onto another one takes its place (``reordered``);
    dropped on the empty area, it goes last.
    """

    mime_dropped = Signal(QMimeData)
    reordered = Signal(str, int)  # ImageRef, new index

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(_thumbnail_size())
        self.setMovement(QListView.Movement.Static)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setWrapping(True)
        self.setGridSize(_thumbnail_size() + GRID_PADDING)
        self.setUniformItemSizes(True)
        self.setStyleSheet(LIST_STYLE)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDragDropMode(QListWidget.DragDropMode.DragDrop)
        self.setDragEnabled(True)
        self.setMinimumHeight(LIST_HEIGHT)

    def selected_refs(self) -> list[ImageRef]:
        """References of the selected thumbnails, in display order."""
        return [
            self.item(row).data(REF_ROLE)
            for row in range(self.count())
            if self.item(row).isSelected()
        ]

    def target_row(self, position: QPoint) -> int:
        """Row where a thumbnail dropped at ``position`` (viewport) is placed."""
        item = self.itemAt(position)
        return self.row(item) if item is not None else max(0, self.count() - 1)

    @override
    def startDrag(self, supportedActions: Qt.DropAction) -> None:
        item = self.currentItem()
        if item is None:
            return
        mime = QMimeData()
        mime.setData(REORDER_MIME_TYPE, QByteArray(str(item.data(REF_ROLE)).encode()))
        drag = QDrag(self)
        drag.setMimeData(mime)
        drag.setPixmap(item.icon().pixmap(_thumbnail_size()))
        drag.exec(Qt.DropAction.MoveAction)

    @override
    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasFormat(REORDER_MIME_TYPE) or _may_be_dropped(
            event.mimeData()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    @override
    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if event.mimeData().hasFormat(REORDER_MIME_TYPE) or _may_be_dropped(
            event.mimeData()
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    @override
    def dropEvent(self, event: QDropEvent) -> None:
        mime = event.mimeData()
        if mime.hasFormat(REORDER_MIME_TYPE):
            event.acceptProposedAction()
            ref = bytes(mime.data(REORDER_MIME_TYPE).data()).decode()
            self.reordered.emit(ref, self.target_row(event.position().toPoint()))
        elif _may_be_dropped(event.mimeData()):
            event.acceptProposedAction()
            self.mime_dropped.emit(event.mimeData())
        else:
            event.ignore()

    @override
    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.count() == 0:
            painter = QPainter(self.viewport())
            painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(
                self.viewport().rect().adjusted(8, 8, -8, -8),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                strings.IMAGES_EMPTY_HINT,
            )


class OperationImagesWidget(QWidget):
    """Thumbnails of the operation's images, with buttons to edit them.

    Images are added from files (« Ajouter… », or dropped from the file
    manager), or pasted from the clipboard (« Coller », or Ctrl+V while
    the images have the focus). « Retirer » (or Delete) removes the
    selected ones; double-clicking a thumbnail opens it enlarged. Every
    change goes through ``app`` as one history entry.
    """

    def __init__(self, prompts: Prompts, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._prompts = prompts
        self._document: Document | None = None
        self._operation_id: OperationId | None = None
        self._label = ""
        self._refs: tuple[ImageRef, ...] = ()
        self._thumbnails: dict[ImageRef, QIcon] = {}
        self.list = ImageList(self)
        self.list.itemActivated.connect(self._open_item)
        self.list.itemSelectionChanged.connect(self._refresh_buttons)
        self.list.mime_dropped.connect(self._add_from_drop)
        self.list.reordered.connect(self._move_to)
        self.add_button = self._button(strings.IMAGE_ADD, strings.IMAGE_ADD_TOOLTIP)
        self.add_button.clicked.connect(self.add_from_files)
        self.paste_button = self._button(
            strings.IMAGE_PASTE, strings.IMAGE_PASTE_TOOLTIP
        )
        self.paste_button.clicked.connect(self.paste)
        self.remove_button = self._button(
            strings.IMAGE_REMOVE, strings.IMAGE_REMOVE_TOOLTIP
        )
        self.remove_button.clicked.connect(self.remove_selected)
        self.paste_action = self._local_action(QKeySequence.StandardKey.Paste)
        self.paste_action.triggered.connect(self.paste)
        self.remove_action = self._local_action(QKeySequence.StandardKey.Delete)
        self.remove_action.triggered.connect(self.remove_selected)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.paste_button)
        buttons.addWidget(self.remove_button)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.list)
        layout.addLayout(buttons)
        self._refresh_buttons()

    def set_document(self, document: Document) -> None:
        """Show images of ``document`` from now on."""
        self._document = document
        self._operation_id = None
        self._refs = ()
        self._thumbnails.clear()
        self.list.clear()

    def show_operation(
        self, operation_id: OperationId, label: str, refs: tuple[ImageRef, ...]
    ) -> None:
        """Show these images of the operation, keeping the selection if possible."""
        self._label = label
        if operation_id == self._operation_id and refs == self._refs:
            return
        selected = (
            set(self.list.selected_refs())
            if operation_id == self._operation_id
            else set()
        )
        self._operation_id = operation_id
        self._refs = refs
        self.list.clear()
        for ref in refs:
            item = QListWidgetItem(self._thumbnail(ref), "")
            item.setData(REF_ROLE, ref)
            item.setToolTip(strings.IMAGE_TOOLTIP)
            self.list.addItem(item)
            item.setSelected(ref in selected)
        self._refresh_buttons()

    # Actions

    def add_from_files(self) -> None:
        """Ask for image files and add them to the operation."""
        self._add_files(self._prompts.ask_image_paths())

    def paste(self) -> None:
        """Add the image (or the image files) held by the clipboard."""
        clipboard = QGuiApplication.clipboard()
        mime = clipboard.mimeData(QClipboard.Mode.Clipboard)
        if mime is None or not _may_hold_images(mime):
            self._show_error(strings.ERROR_CLIPBOARD_NO_IMAGE)
            return
        self._add_from_mime(mime)

    def remove_selected(self) -> None:
        """Remove the selected images from the operation."""
        refs = self.list.selected_refs()
        if self._document is not None and self._operation_id is not None and refs:
            remove_operation_images(self._document, self._operation_id, refs)

    def open_image(self, ref: ImageRef) -> "ImageViewerDialog | None":
        """Show the image enlarged, in a window of its own."""
        pixmap = self._pixmap(ref)
        if pixmap is None:
            return None
        index = self._refs.index(ref)
        title = strings.image_viewer_title(index, len(self._refs), self._label)
        dialog = ImageViewerDialog(pixmap, title, self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.show()
        return dialog

    # Adding

    def _add_from_drop(self, mime: QMimeData) -> None:
        if _may_hold_images(mime):
            self._add_from_mime(mime)
        else:
            self._show_error(strings.dropped_nothing(mime.formats()))

    def _add_from_mime(self, mime: QMimeData) -> None:
        paths = _local_paths(mime)
        if paths:
            self._add_files(paths)
        elif raw := _raw_image_bytes(mime):
            self._add_images(raw[:1])
        elif mime.hasImage():
            image = QImage(mime.imageData())
            data = _png_bytes(image)
            if data is None:
                self._show_error(strings.ERROR_CLIPBOARD_NO_IMAGE)
            else:
                self._add_images([data])
        else:
            self._show_error(strings.ERROR_CLIPBOARD_NO_IMAGE)

    def _add_files(self, paths: list[Path]) -> None:
        images: list[bytes] = []
        errors: list[str] = []
        unsupported: list[str] = []
        for path in paths:
            try:
                images.append(read_image_file(path))
            except InvalidImageError:
                unsupported.append(path.name)
            except OSError as error:
                errors.append(strings.unreadable_file(path.name, error.strerror or ""))
        if unsupported:
            errors.append(strings.unsupported_image_files(unsupported))
        self._add_images(images)
        if errors:
            self._show_error("\n\n".join(errors))

    def _add_images(self, images: list[bytes]) -> None:
        if self._document is not None and self._operation_id is not None and images:
            add_operation_images(self._document, self._operation_id, images)

    # Other edits

    def _move_selected(self, offset: int) -> None:
        refs = self.list.selected_refs()
        if self._document is None or self._operation_id is None or len(refs) != 1:
            return
        index = self._refs.index(refs[0]) + offset
        move_operation_image(self._document, self._operation_id, refs[0], index)

    def _move_to(self, ref: str, index: int) -> None:
        image = ImageRef(ref)
        if (
            self._document is not None
            and self._operation_id is not None
            and image in self._refs
        ):
            move_operation_image(self._document, self._operation_id, image, index)

    def _open_item(self, item: QListWidgetItem) -> None:
        self.open_image(item.data(REF_ROLE))

    @override
    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        item = self.list.itemAt(self.list.viewport().mapFrom(self, event.pos()))
        if item is None:
            return
        self.list.setCurrentItem(item)
        row = self.list.row(item)
        menu = QMenu(self)
        menu.addAction(strings.IMAGE_OPEN, lambda: self._open_item(item))
        before = menu.addAction(strings.IMAGE_MOVE_BEFORE)
        before.setEnabled(row > 0)
        before.triggered.connect(lambda: self._move_selected(-1))
        after = menu.addAction(strings.IMAGE_MOVE_AFTER)
        after.setEnabled(row < self.list.count() - 1)
        after.triggered.connect(lambda: self._move_selected(1))
        menu.addSeparator()
        menu.addAction(strings.IMAGE_REMOVE, self.remove_selected)
        menu.exec(event.globalPos())

    # Helpers

    def _button(self, text: str, tooltip: str) -> QPushButton:
        button = QPushButton(text, self)
        button.setToolTip(tooltip)
        return button

    def _local_action(self, key: QKeySequence.StandardKey) -> QAction:
        """Shortcut active only while the images have the focus."""
        action = QAction(self)
        action.setShortcut(key)
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.addAction(action)
        return action

    def _refresh_buttons(self) -> None:
        has_selection = bool(self.list.selectedItems())
        self.remove_button.setEnabled(has_selection)
        self.remove_action.setEnabled(has_selection)

    def _show_error(self, message: str) -> None:
        self._prompts.show_error(strings.IMAGE_ERROR_TITLE, message)

    def _pixmap(self, ref: ImageRef) -> QPixmap | None:
        data = self._document.images.get(ref) if self._document else None
        if data is None:
            return None
        pixmap = QPixmap()
        return pixmap if pixmap.loadFromData(data) else None

    def _thumbnail(self, ref: ImageRef) -> QIcon:
        icon = self._thumbnails.get(ref)
        if icon is None:
            pixmap = self._pixmap(ref)
            if pixmap is None:
                icon = self.style().standardIcon(
                    QStyle.StandardPixmap.SP_MessageBoxWarning
                )
            else:
                icon = QIcon(
                    pixmap.scaled(
                        _thumbnail_size(),
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
            self._thumbnails[ref] = icon
        return icon


class ImageView(QGraphicsView):
    """An image fitted to the view; the wheel zooms, double-click fits again."""

    def __init__(self, pixmap: QPixmap, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self._item = QGraphicsPixmapItem(pixmap)
        self._item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(self._item)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self._fitted = True

    @property
    def zoom(self) -> float:
        """Current scale of the image (1: actual size)."""
        return self.transform().m11()

    def fit(self) -> None:
        """Show the whole image, at most at its actual size."""
        self._fitted = True
        self.resetTransform()
        rect = self._item.boundingRect()
        view = self.viewport().rect()
        if rect.width() > view.width() or rect.height() > view.height():
            self.fitInView(self._item, Qt.AspectRatioMode.KeepAspectRatio)
        self.centerOn(self._item)

    def zoom_by(self, factor: float) -> None:
        """Zoom in (factor > 1) or out, within limits."""
        factor = max(MIN_ZOOM / self.zoom, min(factor, MAX_ZOOM / self.zoom))
        self._fitted = False
        self.scale(factor, factor)

    @override
    def wheelEvent(self, event: QWheelEvent) -> None:
        steps = event.angleDelta().y() / 120
        if steps:
            self.zoom_by(ZOOM_STEP**steps)
        event.accept()

    @override
    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.fit()
        event.accept()

    @override
    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self._fitted:
            self.fit()

    @override
    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._fitted:
            self.fit()


class ImageViewerDialog(QDialog):
    """Window showing one image enlarged."""

    def __init__(self, pixmap: QPixmap, title: str, parent: QWidget | None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(*VIEWER_SIZE)
        self.view = ImageView(pixmap, self)
        help_label = QLabel(strings.IMAGE_VIEWER_HELP, self)
        help_label.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view)
        layout.addWidget(help_label)


def _thumbnail_size() -> QSize:
    return QSize(THUMBNAIL_SIZE, THUMBNAIL_SIZE)


_PATH_FORMATS = (
    "text/uri-list",
    "text/x-moz-url",
    "application/x-kde-urilist",
    "x-special/gnome-copied-files",
    "text/plain;charset=utf-8",
    "text/plain",
    "UTF8_STRING",
    "STRING",
)


def _path_from_line(line: str) -> Path | None:
    line = line.strip().strip("\x00")
    if not line or line.startswith("#") or line in ("copy", "cut"):
        return None
    url = QUrl(line)
    if url.isLocalFile():
        return Path(url.toLocalFile())
    if line.startswith("/"):
        return Path(line)
    return None


def _local_paths(mime: QMimeData) -> list[Path]:
    """Local files named by the mime data.

    Some platforms (Wayland) hand the file list over in other formats than
    ``text/uri-list`` (or not as ``urls()`` at all): look through them.
    """
    paths = [Path(u.toLocalFile()) for u in mime.urls() if u.isLocalFile()]
    if paths:
        return paths
    for fmt in _PATH_FORMATS:
        if not mime.hasFormat(fmt):
            continue
        raw = bytes(mime.data(fmt).data())
        text = (
            raw.decode("utf-16", "replace")
            if raw[:2] in (b"\xff\xfe", b"\xfe\xff")
            else raw.decode("utf-8", "replace")
        )
        found = [p for line in text.splitlines() if (p := _path_from_line(line))]
        if found:
            return found
    return []


def _raw_image_bytes(mime: QMimeData) -> list[bytes]:
    """Image files offered as raw bytes in an ``image/*`` format."""
    return [
        data
        for fmt in mime.formats()
        if fmt.startswith("image/")
        if is_supported_image(data := bytes(mime.data(fmt).data()))
    ]


def _may_hold_images(mime: QMimeData) -> bool:
    return mime.hasImage() or bool(_local_paths(mime)) or bool(_raw_image_bytes(mime))


def _may_be_dropped(mime: QMimeData) -> bool:
    """Lenient check for drag events: the content may only be fetched on drop."""
    return (
        _may_hold_images(mime)
        or mime.hasUrls()
        or mime.hasFormat("text/uri-list")
        or mime.hasText()
    )


def _png_bytes(image: QImage) -> bytes | None:
    """``image`` encoded as PNG, None if it is empty."""
    if image.isNull():
        return None
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not QImageWriter(buffer, QByteArray(b"png")).write(image):
        return None
    return bytes(buffer.data().data())
