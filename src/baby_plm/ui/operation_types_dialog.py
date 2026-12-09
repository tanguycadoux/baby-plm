"""Dialog listing the operation types of the project, to edit the custom ones."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from baby_plm.app import (
    UndoStack,
    add_operation_type,
    remove_operation_type,
    update_operation_type,
)
from baby_plm.domain import (
    PREFIX_MAX_LENGTH,
    BuiltInOperationTypeError,
    DomainError,
    DuplicatePrefixError,
    InvalidOperationTypeNameError,
    InvalidPrefixError,
    OperationType,
    OperationTypeId,
    OperationTypeInUseError,
    Project,
    UnknownOperationTypeError,
    is_built_in_operation_type,
)
from baby_plm.ui import strings

NAME_COLUMN = 0
PREFIX_COLUMN = 1
TYPE_ID_ROLE = Qt.ItemDataRole.UserRole
MINIMUM_SIZE = (420, 380)


def operation_type_error_message(project: Project, error: DomainError) -> str:
    """French message explaining why an operation type could not be changed."""
    if isinstance(error, InvalidOperationTypeNameError):
        return strings.ERROR_TYPE_NAME_EMPTY
    if isinstance(error, InvalidPrefixError):
        return strings.ERROR_TYPE_PREFIX_INVALID.format(max_length=PREFIX_MAX_LENGTH)
    if isinstance(error, DuplicatePrefixError):
        other = project.operation_types.get(OperationTypeId(error.type_id))
        name = other.name if other is not None else error.type_id
        return strings.ERROR_TYPE_PREFIX_USED.format(prefix=error.prefix, name=name)
    if isinstance(error, OperationTypeInUseError):
        used = project.operation_types.get(OperationTypeId(error.type_id))
        name = used.name if used is not None else error.type_id
        return strings.type_in_use(name, len(error.operation_ids))
    if isinstance(error, BuiltInOperationTypeError):
        return strings.ERROR_TYPE_BUILT_IN
    if isinstance(error, UnknownOperationTypeError):
        return strings.ERROR_TYPE_UNKNOWN
    return strings.ERROR_TYPE_GENERIC


class OperationTypesDialog(QDialog):
    """Lists the built-in and custom types; adds, edits and removes custom ones.

    Every change is pushed at once on the undo stack, as one history
    entry: there is nothing to apply or cancel when the dialog closes.
    Errors are shown in the dialog, which stays open.
    """

    def __init__(self, stack: UndoStack, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._stack = stack
        self.setWindowTitle(strings.OPERATION_TYPES_TITLE)
        self.setMinimumSize(*MINIMUM_SIZE)
        self._create_widgets()
        self._layout_widgets()
        self._unsubscribe: Callable[[], None] = stack.subscribe(self._refresh)
        self._refresh()
        self._on_selection_changed()

    # Selection

    def selected_type_id(self) -> OperationTypeId | None:
        """Id of the selected type, if any."""
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self._type_id_at(rows[0].row())

    def select_type(self, type_id: OperationTypeId | None) -> None:
        """Select the row of the type, or clear the selection (None)."""
        row = self._row_of(type_id) if type_id is not None else None
        if row is None:
            self.table.clearSelection()
        else:
            self.table.selectRow(row)

    # Actions

    def add_type(self) -> None:
        """Add a custom type from the name and prefix fields."""
        added = self._apply(
            lambda: add_operation_type(
                self._stack, self.name_edit.text(), self.prefix_edit.text()
            )
        )
        if added is not None:
            self.select_type(added.id)

    def update_type(self) -> None:
        """Give the name and prefix of the fields to the selected type."""
        type_id = self.selected_type_id()
        if type_id is not None:
            self._apply(
                lambda: update_operation_type(
                    self._stack,
                    type_id,
                    self.name_edit.text(),
                    self.prefix_edit.text(),
                )
            )

    def remove_type(self) -> None:
        """Remove the selected type."""
        type_id = self.selected_type_id()
        if type_id is not None:
            self._apply(lambda: remove_operation_type(self._stack, type_id))

    def error_text(self) -> str:
        """Message currently shown for the last failed change, or ``""``."""
        return self.error_label.text()

    # Qt overrides

    @override
    def done(self, result: int) -> None:
        self._unsubscribe()
        super().done(result)

    # Setup

    def _create_widgets(self) -> None:
        self.table = QTableWidget(0, 2, self)
        self.table.setHorizontalHeaderLabels(
            [strings.COLUMN_TYPE_NAME, strings.COLUMN_TYPE_PREFIX]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(NAME_COLUMN, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            PREFIX_COLUMN, QHeaderView.ResizeMode.ResizeToContents
        )
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        self.name_edit = QLineEdit(self)
        self.prefix_edit = QLineEdit(self)
        self.prefix_edit.setMaxLength(PREFIX_MAX_LENGTH)
        self.add_button = QPushButton(strings.TYPE_ADD, self)
        self.add_button.clicked.connect(self.add_type)
        self.update_button = QPushButton(strings.TYPE_UPDATE, self)
        self.update_button.clicked.connect(self.update_type)
        self.remove_button = QPushButton(strings.TYPE_REMOVE, self)
        self.remove_button.clicked.connect(self.remove_type)
        self.error_label = QLabel(self)
        self.error_label.setWordWrap(True)
        self.error_label.setStyleSheet("color: #c0392b;")
        self.error_label.hide()

    def _layout_widgets(self) -> None:
        help_label = QLabel(strings.OPERATION_TYPES_HELP, self)
        help_label.setWordWrap(True)
        form = QFormLayout()
        name_label = QLabel(strings.TYPE_NAME_LABEL, self)
        name_label.setBuddy(self.name_edit)
        prefix_label = QLabel(strings.TYPE_PREFIX_LABEL, self)
        prefix_label.setBuddy(self.prefix_edit)
        form.addRow(name_label, self.name_edit)
        form.addRow(prefix_label, self.prefix_edit)
        edit_buttons = QHBoxLayout()
        for button in (self.add_button, self.update_button, self.remove_button):
            edit_buttons.addWidget(button)
        edit_buttons.addStretch()
        close_box = QDialogButtonBox(self)
        close_button = close_box.addButton(
            strings.TYPE_CLOSE, QDialogButtonBox.ButtonRole.RejectRole
        )
        close_button.setAutoDefault(False)
        close_box.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(help_label)
        layout.addWidget(self.table)
        layout.addLayout(form)
        layout.addLayout(edit_buttons)
        layout.addWidget(self.error_label)
        layout.addWidget(close_box)

    # Synchronization

    def _refresh(self) -> None:
        """Fill the table from the project, keeping the selected type."""
        selected = self.selected_type_id()
        types = list(self._stack.project.operation_types.values())
        self.table.blockSignals(True)
        self.table.setRowCount(len(types))
        for row, operation_type in enumerate(types):
            self._fill_row(row, operation_type)
        self.table.blockSignals(False)
        self.select_type(selected)
        self._on_selection_changed()

    def _fill_row(self, row: int, operation_type: OperationType) -> None:
        built_in = is_built_in_operation_type(operation_type.id)
        for column, text in (
            (NAME_COLUMN, operation_type.name),
            (PREFIX_COLUMN, operation_type.prefix),
        ):
            item = QTableWidgetItem(text)
            item.setData(TYPE_ID_ROLE, operation_type.id)
            if built_in:
                item.setToolTip(strings.BUILT_IN_TYPE_TOOLTIP)
                item.setForeground(
                    self.palette().color(QPalette.ColorRole.PlaceholderText)
                )
            self.table.setItem(row, column, item)

    def _row_of(self, type_id: OperationTypeId) -> int | None:
        for row in range(self.table.rowCount()):
            if self._type_id_at(row) == type_id:
                return row
        return None

    def _type_id_at(self, row: int) -> OperationTypeId | None:
        item = self.table.item(row, NAME_COLUMN)
        return OperationTypeId(item.data(TYPE_ID_ROLE)) if item is not None else None

    def _on_selection_changed(self) -> None:
        type_id = self.selected_type_id()
        editable = type_id is not None and not is_built_in_operation_type(type_id)
        self.update_button.setEnabled(editable)
        self.remove_button.setEnabled(editable)
        self._show_error("")
        if type_id is not None:
            operation_type = self._stack.project.operation_types[type_id]
            self.name_edit.setText(operation_type.name)
            self.prefix_edit.setText(operation_type.prefix)

    def _apply[T](self, change: Callable[[], T]) -> T | None:
        """Run the change, showing the error message if it is refused."""
        try:
            result = change()
        except DomainError as error:
            self._show_error(operation_type_error_message(self._stack.project, error))
            return None
        self._show_error("")
        return result

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))
