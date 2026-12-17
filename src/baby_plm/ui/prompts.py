"""Questions asked to the user, behind an interface so they can be faked."""

from enum import Enum, auto
from pathlib import Path
from typing import Protocol

from PySide6.QtWidgets import QFileDialog, QMessageBox, QWidget

from baby_plm.ui import strings
from baby_plm.ui.slideshow import SlideshowOptions, SlideshowOptionsDialog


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

    def ask_slideshow_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None: ...

    def ask_camera_tour_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None: ...

    def ask_export_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None: ...

    def ask_pptx_path(self, suggested: Path) -> Path | None: ...


class QtPrompts:
    """``Prompts`` implemented with Qt standard dialogs."""

    def __init__(self, parent: QWidget) -> None:
        self._parent = parent

    def ask_save_changes(self, document_name: str) -> SaveChoice:
        box = build_save_changes_box(self._parent, document_name)
        box.exec()
        answer = box.standardButton(box.clickedButton())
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

    def ask_slideshow_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None:
        return self._ask_options(current, strings.SLIDESHOW_OPTIONS_TITLE)

    def ask_camera_tour_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None:
        return self._ask_options(current, strings.CAMERA_TOUR_OPTIONS_TITLE)

    def ask_export_options(self, current: SlideshowOptions) -> SlideshowOptions | None:
        return self._ask_options(current, strings.PPTX_OPTIONS_TITLE)

    def _ask_options(
        self, current: SlideshowOptions, title: str
    ) -> SlideshowOptions | None:
        dialog = SlideshowOptionsDialog(current, self._parent, title)
        if dialog.exec() != SlideshowOptionsDialog.DialogCode.Accepted:
            return None
        return dialog.options()

    def ask_pptx_path(self, suggested: Path) -> Path | None:
        path, _ = QFileDialog.getSaveFileName(
            self._parent,
            strings.PPTX_DIALOG_TITLE,
            str(suggested),
            strings.PPTX_FILE_FILTER,
        )
        return Path(path) if path else None


def build_save_changes_box(parent: QWidget, document_name: str) -> QMessageBox:
    """Build the « save the changes? » box, with Save as default button.

    Qt translates « Discard » as « Ne pas tenir compte »; the clearer
    « Ne pas enregistrer » is set here instead.
    """
    box = QMessageBox(
        QMessageBox.Icon.Question,
        strings.UNSAVED_TITLE,
        strings.UNSAVED_MESSAGE.format(name=document_name),
        QMessageBox.StandardButton.Save
        | QMessageBox.StandardButton.Discard
        | QMessageBox.StandardButton.Cancel,
        parent,
    )
    box.setDefaultButton(QMessageBox.StandardButton.Save)
    discard = box.button(QMessageBox.StandardButton.Discard)
    if discard is not None:
        discard.setText(strings.BUTTON_DONT_SAVE)
    return box
