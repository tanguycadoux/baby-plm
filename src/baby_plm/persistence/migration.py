"""Upgrade ``project.json`` data written by older versions of the format.

Each migration turns the data of version ``n`` into the data of version
``n + 1``; they are applied in sequence up to ``FORMAT_VERSION``.
"""

from collections.abc import Callable, Mapping
from typing import Any

from baby_plm.persistence.errors import UnsupportedFormatVersionError

FORMAT_VERSION = 1
"""Version of the format written by this version of the application."""

JsonObject = dict[str, Any]
Migration = Callable[[JsonObject], JsonObject]

MIGRATIONS: Mapping[int, Migration] = {}
"""Migration from version ``n`` (the key) to version ``n + 1``."""


def read_format_version(data: JsonObject) -> int:
    """Return the ``format_version`` field of the data."""
    version = data.get("format_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise UnsupportedFormatVersionError(version)
    return version


def migrate(
    data: JsonObject,
    migrations: Mapping[int, Migration] = MIGRATIONS,
    target_version: int = FORMAT_VERSION,
) -> JsonObject:
    """Bring the data up to ``target_version``, one version at a time."""
    version = read_format_version(data)
    if not 1 <= version <= target_version:
        raise UnsupportedFormatVersionError(version)
    while version < target_version:
        if version not in migrations:
            raise UnsupportedFormatVersionError(version)
        data = migrations[version](data)
        version += 1
        data["format_version"] = version
    return data
