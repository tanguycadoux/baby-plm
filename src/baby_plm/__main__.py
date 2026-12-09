"""Application entry point."""

import sys

from PySide6.QtWidgets import QApplication

from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.strings import APP_NAME


def main() -> int:
    """Start the application and return its exit code."""
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
