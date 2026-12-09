"""Questions asked to the user, behind an interface so they can be faked."""

from enum import Enum, auto
from pathlib import Path
from typing import Protocol

from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from baby_plm.ui import strings


class SaveChoice(Enum):
    """Answer to « save the changes? »."""

    SAVE = auto()
    DISCARD = auto()
    CANCEL = auto()


class Prompts(Protocol):
    """Dialogs used by the main window and its panels."""

    def ask_save_changes(self, document_name: str) -> SaveChoice: ...

    def ask_open_path(self) -> Path | None: ...

    def ask_save_path(self, suggested: Path | None) -> Path | None: ...

    def ask_image_paths(self) -> list[Path]: ...

    def show_error(self, title: str, message: str) -> None: ...


class QtPrompts:
    """``Prompts`` implemented with Qt standard dialogs."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent

    def ask_save_changes(self, document_name: str) -> SaveChoice:
        buttons = (
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel
        )
        answer = QMessageBox.question(
            self._parent,
            strings.UNSAVED_TITLE,
            strings.UNSAVED_MESSAGE.format(name=document_name),
            buttons,
            QMessageBox.StandardButton.Save,
        )
        if answer == QMessageBox.StandardButton.Save:
            return SaveChoice.SAVE
        if answer == QMessageBox.StandardButton.Discard:
            return SaveChoice.DISCARD
        return SaveChoice.CANCEL

    def ask_open_path(self) -> Path | None:
        path, _ = QFileDialog.getOpenFileName(
            self._parent, strings.DIALOG_OPEN_TITLE, "", strings.FILE_FILTER
        )
        return Path(path) if path else None

    def ask_save_path(self, suggested: Path | None) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            self._parent,
            strings.DIALOG_SAVE_TITLE,
            str(suggested or ""),
            strings.FILE_FILTER,
        )
        return Path(path) if path else None

    def ask_image_paths(self) -> list[Path]:
        paths, _ = QFileDialog.getOpenFileNames(
            self._parent, strings.DIALOG_IMAGES_TITLE, "", strings.IMAGE_FILE_FILTER
        )
        return [Path(path) for path in paths]

    def show_error(self, title: str, message: str) -> None:
        QMessageBox.critical(self._parent, title, message)
