"""Application entry point."""

import sys

from PySide6.QtWidgets import QApplication

from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.strings import APP_NAME
from baby_plm.ui.translations import install_qt_translations


def main() -> int:
    """Start the application and return its exit code."""
    app = QApplication(sys.argv)
    app.setOrganizationName(APP_NAME)
    app.setApplicationName(APP_NAME)
    install_qt_translations(app)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
