"""Errors raised when a project file cannot be written or read."""


class ProjectFileError(Exception):
    """Base class for all project file errors."""


class UnserializableProjectError(ProjectFileError):
    """The project cannot be written to a file as is."""


class MissingImageError(UnserializableProjectError):
    """An operation references an image whose bytes were not provided."""

    def __init__(self, image_ref: str) -> None:
        super().__init__(f"No data provided for image: {image_ref}")
        self.image_ref = image_ref


class InvalidArchiveError(ProjectFileError):
    """The file is not a zip archive, or the archive is corrupted."""


class MissingProjectDataError(ProjectFileError):
    """The archive does not contain ``project.json``."""


class InvalidJsonError(ProjectFileError):
    """``project.json`` is not valid UTF-8 JSON."""


class InvalidProjectContentError(ProjectFileError):
    """``project.json`` is valid JSON but does not describe a valid project."""


class UnsupportedFormatVersionError(ProjectFileError):
    """The file format version is unknown (for example, a newer one)."""

    def __init__(self, version: object) -> None:
        super().__init__(f"Unsupported project file format version: {version!r}")
        self.version = version
