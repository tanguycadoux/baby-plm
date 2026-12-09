"""Upgrade ``project.json`` data written by older versions of the format.

Each migration turns the data of version ``n`` into the data of version
``n + 1``; they are applied in sequence up to ``FORMAT_VERSION``.
"""

from collections.abc import Callable, Mapping
from typing import Any

from baby_plm.persistence.errors import UnsupportedFormatVersionError

FORMAT_VERSION = 2
"""Version of the format written by this version of the application."""

JsonObject = dict[str, Any]
Migration = Callable[[JsonObject], JsonObject]


def _v1_to_v2(data: JsonObject) -> JsonObject:
    """Version 2 adds operation types, groups and their collapsed state.

    Version 1 operations become top-level fabrication operations with a
    manual duration; the project has no custom type and no collapsed group.
    Malformed parts are left as they are, for the reader to reject.
    """
    migrated = dict(data)
    project = data.get("project")
    if isinstance(project, dict):
        migrated["project"] = _v1_to_v2_project(project)
    layout = data.get("layout")
    if isinstance(layout, dict):
        migrated["layout"] = {**layout, "collapsed": []}
    return migrated


def _v1_to_v2_project(project: JsonObject) -> JsonObject:
    migrated = {**project, "operation_types": []}
    operations = project.get("operations")
    if isinstance(operations, list):
        migrated["operations"] = [
            _v1_to_v2_operation(o) if isinstance(o, dict) else o for o in operations
        ]
    return migrated


def _v1_to_v2_operation(operation: JsonObject) -> JsonObject:
    # Literal values: a migration describes the format as it was, whatever
    # the current names in the domain.
    return {
        **operation,
        "type": "fabrication",
        "parent": None,
        "duration_mode": "manual",
    }


MIGRATIONS: Mapping[int, Migration] = {1: _v1_to_v2}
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
