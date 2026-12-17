"""Conversion between a ``Project`` and the JSON data of ``project.json``.

This module is pure: no file access. Durations are stored as an integer
number of seconds (``estimated_duration_seconds``), dates as ISO 8601
strings and ids as UUID strings. Only custom operation types are
written: built-in ones exist in every project. Node positions and the
collapsed state of groups live in a separate ``layout`` section, with the
layout mode and the main links of the automatic layout: they are
presentation data, not business data.
"""

import math
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any
from uuid import UUID

from baby_plm.domain import (
    Dependency,
    DomainError,
    DurationMode,
    ImageRef,
    LayoutMode,
    Operation,
    OperationId,
    OperationType,
    OperationTypeId,
    Position,
    Project,
)
from baby_plm.persistence.errors import (
    InvalidProjectContentError,
    UnserializableProjectError,
)
from baby_plm.persistence.migration import FORMAT_VERSION, JsonObject

# Writing


def project_to_dict(project: Project) -> JsonObject:
    """Return the JSON data describing the project, in a stable order."""
    return {
        "format_version": FORMAT_VERSION,
        "project": {
            "name": project.name,
            "start_date": _date_to_json(project.start_date),
            "operation_types": [
                _operation_type_to_dict(t) for t in project.custom_operation_types
            ],
            "operations": [
                _operation_to_dict(o, project.parent_of(o.id))
                for o in project.operations.values()
            ],
            "dependencies": [_dependency_to_dict(d) for d in project.dependencies],
        },
        "layout": {
            "mode": project.layout_mode.value,
            "positions": _positions_to_dict(project),
            "collapsed": _collapsed_to_list(project),
            "main_links": [
                _dependency_to_dict(d)
                for d in project.dependencies
                if d in project.main_links
            ],
        },
    }


def referenced_images(project: Project) -> list[ImageRef]:
    """Images referenced by the operations, without duplicates, in order."""
    refs = (ref for o in project.operations.values() for ref in o.images)
    return list(dict.fromkeys(refs))


def is_valid_image_ref(ref: str) -> bool:
    """Whether the reference can be used as a file name in ``images/``."""
    forbidden = ("/", "\\", "\0")
    return ref not in ("", ".", "..") and not any(c in ref for c in forbidden)


def _date_to_json(value: date | None) -> str | None:
    return None if value is None else value.isoformat()


def _operation_type_to_dict(operation_type: OperationType) -> JsonObject:
    return {
        "id": operation_type.id,
        "name": operation_type.name,
        "prefix": operation_type.prefix,
    }


def _operation_to_dict(operation: Operation, parent: OperationId | None) -> JsonObject:
    for ref in operation.images:
        if not is_valid_image_ref(ref):
            raise UnserializableProjectError(f"Invalid image reference: {ref!r}")
    return {
        "id": str(operation.id),
        "type": operation.type_id,
        "parent": None if parent is None else str(parent),
        "label": operation.label,
        "description": operation.description,
        "estimated_duration_seconds": _duration_to_json(operation.estimated_duration),
        "duration_mode": operation.duration_mode.value,
        "resource": operation.resource,
        "images": list(operation.images),
    }


def _duration_to_json(duration: timedelta | None) -> int | None:
    if duration is None:
        return None
    if duration.microseconds:
        raise UnserializableProjectError(
            f"Durations are stored in whole seconds: {duration}"
        )
    return duration.days * 86_400 + duration.seconds


def _dependency_to_dict(dependency: Dependency) -> JsonObject:
    return {
        "upstream": str(dependency.upstream),
        "downstream": str(dependency.downstream),
    }


def _positions_to_dict(project: Project) -> JsonObject:
    # Follow the operation order so that the output does not depend on
    # the order in which nodes were moved.
    positions = project.positions
    return {
        str(operation_id): _position_to_dict(positions[operation_id])
        for operation_id in project.operations
        if operation_id in positions
    }


def _collapsed_to_list(project: Project) -> list[str]:
    # Follow the operation order, as for positions.
    collapsed = project.collapsed_groups
    return [str(o) for o in project.operations if o in collapsed]


def _position_to_dict(position: Position) -> JsonObject:
    if not (math.isfinite(position.x) and math.isfinite(position.y)):
        raise UnserializableProjectError(f"Invalid node position: {position}")
    return {"x": position.x, "y": position.y}


# Reading


def project_from_dict(data: JsonObject) -> Project:
    """Build the project described by JSON data of the current format version.

    Raises ``InvalidProjectContentError`` if the data is malformed or breaks
    a domain rule (duplicate operation, dangling dependency...).
    """
    try:
        return _build_project(data)
    except (DomainError, ValueError, OverflowError) as error:
        raise InvalidProjectContentError(str(error)) from error


def _build_project(data: JsonObject) -> Project:
    content = _get_object(data, "project", "file")
    project = Project(
        _get_str(content, "name", "project"),
        _parse_date(_get_optional_str(content, "start_date", "project")),
    )
    for item in _get_objects(content, "operation_types", "project"):
        project.add_operation_type(_operation_type_from_dict(item))
    operations = _get_objects(content, "operations", "project")
    for item in operations:
        project.add_operation(_operation_from_dict(item))
    # Parents are set once every operation exists: a group may come after
    # its children in the insertion order.
    for item in operations:
        parent = _get_optional_str(item, "parent", "operation")
        if parent is not None:
            child = _parse_id(_get_str(item, "id", "operation"))
            project.set_parent(child, _parse_id(parent))
    for item in _get_objects(content, "dependencies", "project"):
        project.add_dependency(_dependency_from_dict(item))
    layout = _get_object(data, "layout", "file")
    for key, value in _get_object(layout, "positions", "layout").items():
        project.move_operation(_parse_id(key), _position_from_json(value, key))
    for value in _get_list(layout, "collapsed", "layout"):
        project.set_collapsed(_parse_id_json(value, "collapsed group"), True)
    for dependency in _main_links_from_json(layout):
        project.set_main_link(dependency, True)
    project.layout_mode = _layout_mode_from_json(layout)
    return project


def _main_links_from_json(layout: JsonObject) -> list[Dependency]:
    # Optional: files written before main links existed have none.
    if "main_links" not in layout:
        return []
    return [
        _dependency_from_dict(item)
        for item in _get_objects(layout, "main_links", "layout")
    ]


def _layout_mode_from_json(layout: JsonObject) -> LayoutMode:
    # Optional: files written before the layout mode existed are manual.
    if "mode" not in layout:
        return LayoutMode.MANUAL
    return LayoutMode(_get_str(layout, "mode", "layout"))


def _operation_type_from_dict(data: JsonObject) -> OperationType:
    where = "operation type"
    return OperationType(
        id=OperationTypeId(_get_str(data, "id", where)),
        name=_get_str(data, "name", where),
        prefix=_get_str(data, "prefix", where),
    )


def _operation_from_dict(data: JsonObject) -> Operation:
    where = "operation"
    seconds = _get_optional_int(data, "estimated_duration_seconds", where)
    return Operation(
        id=_parse_id(_get_str(data, "id", where)),
        label=_get_str(data, "label", where),
        description=_get_str(data, "description", where),
        estimated_duration=None if seconds is None else timedelta(seconds=seconds),
        resource=_get_str(data, "resource", where),
        images=tuple(_parse_image_refs(_get_list(data, "images", where))),
        duration_mode=DurationMode(_get_str(data, "duration_mode", where)),
        type_id=OperationTypeId(_get_str(data, "type", where)),
    )


def _dependency_from_dict(data: JsonObject) -> Dependency:
    return Dependency(
        upstream=_parse_id(_get_str(data, "upstream", "dependency")),
        downstream=_parse_id(_get_str(data, "downstream", "dependency")),
    )


def _position_from_json(value: object, where: str) -> Position:
    if not isinstance(value, dict):
        raise InvalidProjectContentError(f"Position of {where} must be an object")
    return Position(_get_number(value, "x", where), _get_number(value, "y", where))


def _parse_date(value: str | None) -> date | None:
    return None if value is None else date.fromisoformat(value)


def _parse_id(value: str) -> OperationId:
    return OperationId(UUID(value))


def _parse_id_json(value: object, where: str) -> OperationId:
    if not isinstance(value, str):
        raise InvalidProjectContentError(f"Id of {where} must be a string")
    return _parse_id(value)


def _parse_image_refs(values: Iterable[object]) -> Iterable[ImageRef]:
    for value in values:
        if not isinstance(value, str) or not is_valid_image_ref(value):
            raise InvalidProjectContentError(f"Invalid image reference: {value!r}")
        yield ImageRef(value)


# Typed access to JSON fields


def _get(data: JsonObject, key: str, where: str) -> Any:
    if key not in data:
        raise InvalidProjectContentError(f"Missing field {key!r} in {where}")
    return data[key]


def _type_error(key: str, where: str, expected: str) -> InvalidProjectContentError:
    return InvalidProjectContentError(f"Field {key!r} in {where} must be {expected}")


def _get_str(data: JsonObject, key: str, where: str) -> str:
    value = _get(data, key, where)
    if not isinstance(value, str):
        raise _type_error(key, where, "a string")
    return value


def _get_optional_str(data: JsonObject, key: str, where: str) -> str | None:
    value = _get(data, key, where)
    if value is not None and not isinstance(value, str):
        raise _type_error(key, where, "a string or null")
    return value


def _get_optional_int(data: JsonObject, key: str, where: str) -> int | None:
    value = _get(data, key, where)
    if value is not None and (not isinstance(value, int) or isinstance(value, bool)):
        raise _type_error(key, where, "an integer or null")
    return value


def _get_number(data: JsonObject, key: str, where: str) -> float:
    value = _get(data, key, where)
    if not isinstance(value, int | float) or isinstance(value, bool):
        raise _type_error(key, where, "a number")
    if not math.isfinite(value):
        raise _type_error(key, where, "a finite number")
    return float(value)


def _get_object(data: JsonObject, key: str, where: str) -> JsonObject:
    value = _get(data, key, where)
    if not isinstance(value, dict):
        raise _type_error(key, where, "an object")
    return value


def _get_list(data: JsonObject, key: str, where: str) -> list[Any]:
    value = _get(data, key, where)
    if not isinstance(value, list):
        raise _type_error(key, where, "a list")
    return value


def _get_objects(data: JsonObject, key: str, where: str) -> list[JsonObject]:
    values = _get_list(data, key, where)
    if not all(isinstance(value, dict) for value in values):
        raise _type_error(key, where, "a list of objects")
    return values
