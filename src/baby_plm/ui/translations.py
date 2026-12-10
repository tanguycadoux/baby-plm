"""Loading of the translations shipped with Qt (standard buttons, shortcuts...)."""

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QLocale, QTranslator

QT_TRANSLATION_NAME = "qtbase"
APP_LOCALE = QLocale(QLocale.Language.French, QLocale.Country.France)


def install_qt_translations(
    app: QCoreApplication, locale: QLocale = APP_LOCALE
) -> bool:
    """Install Qt's own translation for ``locale`` into ``app``.

    The translator is parented to the application so it stays alive as long
    as it does. Returns False, leaving Qt's English texts, when the
    translation file is not available.
    """
    QLocale.setDefault(locale)
    translator = QTranslator(app)
    directory = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if not translator.load(locale, QT_TRANSLATION_NAME, "_", directory):
        translator.deleteLater()
        return False
    return app.installTranslator(translator)
