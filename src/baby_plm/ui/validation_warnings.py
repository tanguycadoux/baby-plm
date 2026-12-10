"""Side panel listing the validation warnings of the project."""

from collections.abc import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDockWidget,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QWidget,
)

from baby_plm.app import Document, ValidationWarning, validation_warnings
from baby_plm.ui import strings


class ValidationWarningsDock(QDockWidget):
    """List of the project's warnings (cycles, isolated operations).

    The list is rebuilt after every change of the document (undo and redo
    included). Clicking a warning, or pressing Enter on it, emits
    ``warning_activated`` with the operations it concerns, to select them.
    """

    warning_activated = Signal(list)  # list[OperationId]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(strings.WARNINGS_TITLE, parent)
        self.setObjectName("validation_warnings")
        self._document: Document | None = None
        self._unsubscribe: Callable[[], None] = lambda: None
        self._warnings: tuple[ValidationWarning, ...] = ()
        self.list = QListWidget(self)
        self.list.itemClicked.connect(self._activate)
        self.list.itemActivated.connect(self._activate)
        self.setWidget(self.list)

    def set_document(self, document: Document) -> None:
        """Show the warnings of ``document`` and follow its changes."""
        self._unsubscribe()
        self._document = document
        self._unsubscribe = document.subscribe(self.sync)
        self.sync()

    def detach(self) -> None:
        """Stop following the document."""
        self._unsubscribe()
        self._unsubscribe = lambda: None

    @property
    def warnings(self) -> tuple[ValidationWarning, ...]:
        """The listed warnings, in list order."""
        return self._warnings

    def sync(self) -> None:
        """Rebuild the list to match the project."""
        if self._document is None:
            return
        warnings = validation_warnings(self._document.project)
        if warnings == self._warnings and self.list.count():
            return
        self._warnings = warnings
        self.list.clear()
        self.setWindowTitle(strings.warnings_title(len(warnings)))
        if not warnings:
            self.list.addItem(self._placeholder())
            return
        icon = self.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
        for warning in warnings:
            item = QListWidgetItem(icon, strings.warning_text(warning))
            item.setToolTip(item.text())
            self.list.addItem(item)

    def _placeholder(self) -> QListWidgetItem:
        item = QListWidgetItem(strings.NO_WARNINGS)
        item.setFlags(Qt.ItemFlag.NoItemFlags)
        return item

    def _activate(self, item: QListWidgetItem) -> None:
        row = self.list.row(item)
        if self._warnings and 0 <= row < len(self._warnings):
            self.warning_activated.emit(self._warnings[row].operation_ids)
