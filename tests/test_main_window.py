"""Smoke tests for the main window."""

from pytestqt.qtbot import QtBot

from baby_plm.ui.main_window import APP_NAME, MainWindow


def test_main_window_shows_app_name(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)

    window.show()

    assert window.isVisible()
    assert window.windowTitle() == APP_NAME
