"""Side panel showing and editing the selected operation."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFocusEvent, QPalette
from PySide6.QtWidgets import (
    QComboBox,
    QDockWidget,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QStackedWidget,
    QWidget,
)
from shiboken6 import isValid

from baby_plm.app import (
    Document,
    OperationDetails,
    operation_details,
    set_operation_description,
    set_operation_duration,
    set_operation_duration_mode,
    set_operation_label,
    set_operations_type,
)
from baby_plm.domain import DurationMode, OperationId, OperationTypeId
from baby_plm.ui import strings
from baby_plm.ui.formatting import DurationFormatError, format_duration, parse_duration
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.operation_images import OperationImagesWidget
from baby_plm.ui.prompts import Prompts

HELP_FONT_SCALE = 0.9
ERROR_STYLE = "QLineEdit { background-color: #ffd6d6; }"
DURATION_MODES = (
    (DurationMode.MANUAL, strings.DURATION_MANUAL),
    (DurationMode.COMPUTED, strings.DURATION_COMPUTED),
)


class DescriptionEdit(QPlainTextEdit):
    """Multi-line text whose edit is finished when it loses the focus."""

    editing_finished = Signal()

    @override
    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.editing_finished.emit()


class OperationDetailsDock(QDockWidget):
    """Fields of the operation the user selected last.

    The panel shows the operations of the user's last selection action,
    in the node editor (followed by itself) or in another view, which
    passes them to ``show_operations``: an operation hidden in a collapsed
    group, selected in the list, is shown itself, not the group standing
    for it in the node editor.

    With no selection or several selected operations, a placeholder text
    replaces the fields. Each field is committed as one history entry when
    its edit is finished (Enter or focus lost; the description on focus
    lost only); the type and the duration mode as soon as they are chosen.
    The images are shown and edited by ``OperationImagesWidget``.

    The fields are refreshed after every change of the document (undo and
    redo included). A field that has the focus keeps the text being typed
    in it, unless that text was just committed.
    """

    def __init__(
        self, scene: NodeScene, prompts: Prompts, parent: QWidget | None = None
    ) -> None:
        super().__init__(strings.OPERATION_DETAILS_TITLE, parent)
        self.setObjectName("operation_details")
        self._scene = scene
        self._prompts = prompts
        self._document: Document | None = None
        self._unsubscribe: Callable[[], None] = lambda: None
        self._shown: OperationDetails | None = None
        self._selection: list[OperationId] = []
        self._duration_error = False
        self.placeholder = QLabel(strings.NO_OPERATION_SELECTED)
        self.placeholder.setWordWrap(True)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._create_fields()
        self._pages = QStackedWidget(self)
        self._pages.addWidget(self.placeholder)
        self._pages.addWidget(self._form)
        self.setWidget(self._pages)
        scene.selectionChanged.connect(self._follow_scene)

    def set_document(self, document: Document) -> None:
        """Show the selection of ``document`` and follow its changes."""
        self._unsubscribe()
        self._document = document
        self._shown = None
        self.images.set_document(document)
        self._unsubscribe = document.subscribe(self.refresh)
        self._follow_scene()

    def detach(self) -> None:
        """Stop following the document."""
        self._unsubscribe()
        self._unsubscribe = lambda: None

    @property
    def operation_id(self) -> OperationId | None:
        """Operation whose fields are shown, if any."""
        return self._shown.id if self._shown is not None else None

    @property
    def has_duration_error(self) -> bool:
        """Whether the duration field holds text that is not a duration."""
        return self._duration_error

    def show_operations(self, operation_ids: list[OperationId]) -> None:
        """Show these operations, selected by the user in another view."""
        self._selection = list(operation_ids)
        self.refresh()

    def edit(self, operation_id: OperationId) -> None:
        """Show the panel and put the focus on the operation's label."""
        self.show()
        self.raise_()
        if self.operation_id == operation_id:
            self.label_edit.setFocus()
            self.label_edit.selectAll()

    # Fields

    def _create_fields(self) -> None:
        self._form = QWidget()
        layout = QFormLayout(self._form)
        self.label_edit = QLineEdit()
        self.label_edit.editingFinished.connect(self._commit_label)
        self.type_combo = QComboBox()
        self.type_combo.activated.connect(self._commit_type)
        self.mode_combo = QComboBox()
        for mode, text in DURATION_MODES:
            self.mode_combo.addItem(text, mode)
        self.mode_combo.activated.connect(self._commit_duration_mode)
        self.duration_edit = QLineEdit()
        self.duration_edit.setToolTip(strings.DURATION_HELP)
        self.duration_edit.textEdited.connect(self._check_duration)
        self.duration_edit.editingFinished.connect(self._commit_duration)
        self.duration_help = QLabel(strings.DURATION_EXAMPLES)
        self.duration_help.setWordWrap(True)
        self.duration_help.setForegroundRole(QPalette.ColorRole.PlaceholderText)
        help_font = self.duration_help.font()
        if help_font.pointSizeF() > 0:
            help_font.setPointSizeF(help_font.pointSizeF() * HELP_FONT_SCALE)
        self.duration_help.setFont(help_font)
        self.description_edit = DescriptionEdit()
        self.description_edit.editing_finished.connect(self._commit_description)
        layout.addRow(strings.DETAILS_LABEL, self.label_edit)
        layout.addRow(strings.DETAILS_TYPE, self.type_combo)
        layout.addRow(strings.DETAILS_DURATION_MODE, self.mode_combo)
        layout.addRow(strings.DETAILS_DURATION, self.duration_edit)
        layout.addRow("", self.duration_help)
        self.images = OperationImagesWidget(self._prompts)
        layout.addRow(strings.DETAILS_DESCRIPTION, self.description_edit)
        layout.addRow(strings.DETAILS_IMAGES, self.images)
        images_label = layout.labelForField(self.images)
        if isinstance(images_label, QLabel):
            images_label.setBuddy(self.images.list)
        # The resource (workstation) is kept in the model but not shown for now.
        self._layout = layout

    # Synchronization

    def refresh(self) -> None:
        """Show the selected operation as it is in the project."""
        if self._document is None:
            return
        operations = self._document.project.operations
        selection = [o for o in self._selection if o in operations]
        if len(selection) != 1:
            self._show_placeholder(len(selection))
            return
        details = operation_details(self._document.project, selection[0])
        previous = self._shown if self.operation_id == details.id else None
        self._shown = details
        self._pages.setCurrentWidget(self._form)
        self._show_texts(details, previous)
        self._show_type(details)
        self._show_duration(details, previous)
        self.images.show_operation(details.id, details.label, details.images)

    def _follow_scene(self) -> None:
        if not isValid(self._scene):
            return  # the scene also signals while it is being destroyed
        self.show_operations(self._scene.selected_operation_ids())

    def _show_placeholder(self, count: int) -> None:
        self._shown = None
        self._set_duration_error(False)
        self.placeholder.setText(
            strings.operations_selected(count)
            if count
            else strings.NO_OPERATION_SELECTED
        )
        self._pages.setCurrentWidget(self.placeholder)

    def _show_texts(
        self, details: OperationDetails, previous: OperationDetails | None
    ) -> None:
        _update_line(
            self.label_edit, details.label, previous.label if previous else None
        )
        edit = self.description_edit
        typing = (
            previous is not None
            and edit.hasFocus()
            and edit.toPlainText() != previous.description
        )
        if not typing and edit.toPlainText() != details.description:
            edit.setPlainText(details.description)

    def _show_type(self, details: OperationDetails) -> None:
        assert self._document is not None
        combo = self.type_combo
        combo.clear()
        for operation_type in self._document.project.operation_types.values():
            combo.addItem(
                strings.type_entry(operation_type.name, operation_type.prefix),
                operation_type.id,
            )
        combo.setCurrentIndex(combo.findData(details.type_id))

    def _show_duration(
        self, details: OperationDetails, previous: OperationDetails | None
    ) -> None:
        self._layout.setRowVisible(self.mode_combo, details.is_group)
        self._layout.setRowVisible(self.duration_help, not details.is_duration_computed)
        self.mode_combo.setCurrentIndex(self.mode_combo.findData(details.duration_mode))
        edit = self.duration_edit
        if details.is_duration_computed:
            self._set_duration_error(False)
            edit.setReadOnly(True)
            edit.setToolTip(strings.DURATION_COMPUTED_HELP)
            text = (
                format_duration(details.duration)
                if details.duration is not None
                else strings.DURATION_CYCLE
            )
            edit.setText(text)
            return
        edit.setReadOnly(False)
        edit.setToolTip(strings.DURATION_HELP)
        edit.setPlaceholderText(strings.DURATION_PLACEHOLDER)
        if previous is None or previous.is_duration_computed:
            self._set_duration_error(False)
            _update_line(edit, _duration_text(details), None)
        elif not self._duration_error:  # else keep the invalid text to fix
            _update_line(edit, _duration_text(details), _duration_text(previous))

    # Commits

    def _commit_label(self) -> None:
        if self._document is not None and self._shown is not None:
            set_operation_label(
                self._document.undo_stack, self._shown.id, self.label_edit.text()
            )
            self._show_committed(self.label_edit, self._shown.label)

    def _commit_description(self) -> None:
        if self._document is not None and self._shown is not None:
            set_operation_description(
                self._document.undo_stack,
                self._shown.id,
                self.description_edit.toPlainText(),
            )

    def _commit_type(self, index: int) -> None:
        type_id: OperationTypeId | None = self.type_combo.itemData(index)
        if self._document is not None and self._shown is not None and type_id:
            set_operations_type(self._document.undo_stack, [self._shown.id], type_id)

    def _commit_duration_mode(self, index: int) -> None:
        mode: DurationMode | None = self.mode_combo.itemData(index)
        if self._document is not None and self._shown is not None and mode:
            set_operation_duration_mode(self._document.undo_stack, self._shown.id, mode)

    def _commit_duration(self) -> None:
        if (
            self._document is None
            or self._shown is None
            or self._shown.is_duration_computed
        ):
            return
        try:
            duration = parse_duration(self.duration_edit.text())
        except DurationFormatError:
            self._set_duration_error(True)
            return
        self._set_duration_error(False)
        set_operation_duration(self._document.undo_stack, self._shown.id, duration)
        if self._shown is not None:
            self._show_committed(self.duration_edit, _duration_text(self._shown))

    def _check_duration(self, text: str) -> None:
        try:
            parse_duration(text)
        except DurationFormatError:
            self._set_duration_error(True)
        else:
            self._set_duration_error(False)

    def _show_committed(self, edit: QLineEdit, text: str) -> None:
        """Show the committed value, normalized or refused by the project."""
        if edit.text() != text:
            edit.setText(text)

    def _set_duration_error(self, error: bool) -> None:
        self._duration_error = error
        self.duration_edit.setStyleSheet(ERROR_STYLE if error else "")
        self.duration_edit.setToolTip(
            strings.DURATION_INVALID if error else strings.DURATION_HELP
        )


def _update_line(edit: QLineEdit, text: str, previous: str | None) -> None:
    """Show ``text``, unless the user is typing something else in ``edit``.

    ``previous`` is the value shown before for the same operation (None
    for another operation): text differing from it is being typed.
    """
    typing = previous is not None and edit.hasFocus() and edit.text() != previous
    if not typing and edit.text() != text:
        edit.setText(text)


def _duration_text(details: OperationDetails) -> str:
    return format_duration(details.duration) if details.duration is not None else ""
