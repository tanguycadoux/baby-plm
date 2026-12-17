"""Recent files: kept in the application settings, listed in a menu."""

from pathlib import Path

from PySide6.QtCore import QSettings, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QWidget

from baby_plm.app import RecentFiles
from baby_plm.ui import strings

SETTINGS_KEY = "recentFiles"


class SettingsRecentFilesStore:
    """``RecentFilesStore`` kept in the Qt application settings."""

    def __init__(self, settings: QSettings | None = None) -> None:
        self._settings = settings or QSettings()

    def load(self) -> list[str]:
        value = self._settings.value(SETTINGS_KEY, [])
        if isinstance(value, str):  # a single entry is read back as text
            return [value]
        if isinstance(value, list):
            return [str(item) for item in value]
        return []

    def save(self, paths: list[str]) -> None:
        self._settings.setValue(SETTINGS_KEY, paths)
        self._settings.sync()


class RecentFilesMenu(QMenu):
    """« Fichiers récents » submenu, rebuilt each time it opens.

    Choosing a file emits ``file_chosen`` with its path; « Vider la liste »
    forgets every file.
    """

    file_chosen = Signal(Path)

    def __init__(self, recent_files: RecentFiles, parent: QWidget | None = None):
        super().__init__(strings.MENU_RECENT_FILES, parent)
        self._recent_files = recent_files
        self.clear_action: QAction  # set by rebuild
        self.setToolTipsVisible(True)
        self.aboutToShow.connect(self.rebuild)
        self.rebuild()

    def rebuild(self) -> None:
        """List the existing recent files, newest first."""
        self.clear()  # deletes the previous actions, the clear one included
        paths = self._recent_files.paths
        for index, path in enumerate(paths, start=1):
            action = self.addAction(strings.recent_file_entry(index, path))
            action.setToolTip(str(path))
            action.setStatusTip(str(path))
            action.triggered.connect(lambda _=False, p=path: self.file_chosen.emit(p))
        if not paths:
            empty = self.addAction(strings.NO_RECENT_FILES)
            empty.setEnabled(False)
        self.addSeparator()
        self.clear_action = self.addAction(strings.ACTION_CLEAR_RECENT_FILES)
        self.clear_action.triggered.connect(self._recent_files.clear)
        self.clear_action.setEnabled(bool(paths))
