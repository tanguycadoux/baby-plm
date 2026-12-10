"""Tests for the loading of Qt's own French translation."""

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QLocale, Qt, QTranslator
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
from pytestqt.qtbot import QtBot

from baby_plm.ui.prompts import build_save_changes_box
from baby_plm.ui.translations import install_qt_translations


@pytest.fixture
def translated(qapp: QApplication) -> Iterator[QApplication]:
    """Install the French translation, then remove it after the test."""
    before = set(qapp.findChildren(QTranslator))
    assert install_qt_translations(qapp)
    yield qapp
    for translator in qapp.findChildren(QTranslator):
        if translator not in before:
            qapp.removeTranslator(translator)
            translator.deleteLater()
    QLocale.setDefault(QLocale.c())


def _button_text(box: QMessageBox, which: QMessageBox.StandardButton) -> str:
    button = box.button(which)
    assert button is not None
    return button.text().replace("&", "")


@pytest.mark.usefixtures("translated")
def test_confirmation_buttons_are_in_french(qtbot: QtBot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    box = build_save_changes_box(parent, "Projet")
    assert _button_text(box, QMessageBox.StandardButton.Save) == "Enregistrer"
    assert _button_text(box, QMessageBox.StandardButton.Discard) == "Ne pas enregistrer"
    assert _button_text(box, QMessageBox.StandardButton.Cancel) == "Annuler"
    assert box.defaultButton() is box.button(QMessageBox.StandardButton.Save)


@pytest.mark.usefixtures("translated")
def test_shortcuts_are_shown_in_french() -> None:
    native = QKeySequence.SequenceFormat.NativeText
    assert QKeySequence(Qt.Key.Key_Delete).toString(native) == "Suppr"
    assert QKeySequence(Qt.Key.Key_Insert).toString(native) == "Inser"


def test_missing_translation_is_not_an_error(qapp: QApplication) -> None:
    unknown = QLocale(QLocale.Language.Abkhazian)
    try:
        assert install_qt_translations(qapp, unknown) is False
    finally:
        QLocale.setDefault(QLocale.c())
