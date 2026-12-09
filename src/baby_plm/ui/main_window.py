"""Application main window."""

from PySide6.QtWidgets import QMainWindow, QWidget

APP_NAME = "baby-plm"
DEFAULT_SIZE = (1280, 800)


class MainWindow(QMainWindow):
    """Top-level window hosting the project views."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_NAME)
        self.resize(*DEFAULT_SIZE)
