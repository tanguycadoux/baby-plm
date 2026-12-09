"""Reading and writing project files (``.bplm``)."""

from baby_plm.persistence.archive import (
    FILE_EXTENSION,
    LoadedProject,
    load_project,
    project_from_bytes,
    project_to_bytes,
    save_project,
)
from baby_plm.persistence.errors import (
    InvalidArchiveError,
    InvalidJsonError,
    InvalidProjectContentError,
    MissingImageError,
    MissingProjectDataError,
    ProjectFileError,
    UnserializableProjectError,
    UnsupportedFormatVersionError,
)
from baby_plm.persistence.migration import FORMAT_VERSION, migrate
from baby_plm.persistence.serialization import project_from_dict, project_to_dict

__all__ = [
    "FILE_EXTENSION",
    "FORMAT_VERSION",
    "InvalidArchiveError",
    "InvalidJsonError",
    "InvalidProjectContentError",
    "LoadedProject",
    "MissingImageError",
    "MissingProjectDataError",
    "ProjectFileError",
    "UnserializableProjectError",
    "UnsupportedFormatVersionError",
    "load_project",
    "migrate",
    "project_from_bytes",
    "project_from_dict",
    "project_to_bytes",
    "project_to_dict",
    "save_project",
]
