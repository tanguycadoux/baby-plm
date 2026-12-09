"""Tests for the format version migration mechanism."""

from typing import Any

import pytest

from baby_plm.persistence import FORMAT_VERSION, UnsupportedFormatVersionError, migrate
from baby_plm.persistence.migration import JsonObject
from tests.persistence.conftest import V1_CUT_ID, v1_data


def test_current_version_is_left_unchanged() -> None:
    data: dict[str, Any] = {"format_version": FORMAT_VERSION, "project": {}}

    assert migrate(dict(data)) == data


def test_migrations_are_applied_in_sequence() -> None:
    def v1_to_v2(data: JsonObject) -> JsonObject:
        return {**data, "steps": [*data["steps"], 1]}

    def v2_to_v3(data: JsonObject) -> JsonObject:
        return {**data, "steps": [*data["steps"], 2]}

    migrated = migrate(
        {"format_version": 1, "steps": []},
        migrations={1: v1_to_v2, 2: v2_to_v3},
        target_version=3,
    )

    assert migrated == {"format_version": 3, "steps": [1, 2]}


def test_migration_starts_from_the_file_version() -> None:
    def v2_to_v3(data: JsonObject) -> JsonObject:
        return {**data, "migrated": True}

    migrated = migrate(
        {"format_version": 2}, migrations={2: v2_to_v3}, target_version=3
    )

    assert migrated == {"format_version": 3, "migrated": True}


def test_missing_migration_is_rejected() -> None:
    with pytest.raises(UnsupportedFormatVersionError):
        migrate({"format_version": 1}, migrations={}, target_version=2)


@pytest.mark.parametrize("version", [FORMAT_VERSION + 1, 0, -1])
def test_unknown_version_is_rejected(version: int) -> None:
    with pytest.raises(UnsupportedFormatVersionError) as info:
        migrate({"format_version": version})

    assert info.value.version == version


@pytest.mark.parametrize("version", [None, "1", 1.0, True])
def test_invalid_version_is_rejected(version: object) -> None:
    with pytest.raises(UnsupportedFormatVersionError):
        migrate({"format_version": version})


def test_missing_version_is_rejected() -> None:
    with pytest.raises(UnsupportedFormatVersionError):
        migrate({"project": {}})


# Version 1 to version 2


def test_v1_operations_become_top_level_fabrication_operations() -> None:
    migrated = migrate(v1_data())

    assert migrated["format_version"] == 2
    for operation in migrated["project"]["operations"]:
        assert operation["type"] == "fabrication"
        assert operation["parent"] is None
        assert operation["duration_mode"] == "manual"


def test_v1_project_has_no_custom_type_nor_collapsed_group() -> None:
    migrated = migrate(v1_data())

    assert migrated["project"]["operation_types"] == []
    assert migrated["layout"]["collapsed"] == []


def test_v1_content_is_kept() -> None:
    original = v1_data()

    migrated = migrate(v1_data())

    assert migrated["project"]["dependencies"] == original["project"]["dependencies"]
    assert migrated["layout"]["positions"] == original["layout"]["positions"]
    assert migrated["project"]["operations"][0]["label"] == "Cut"


def test_v1_migration_does_not_modify_its_input() -> None:
    data = v1_data()

    migrate(data)

    assert data["project"] == v1_data()["project"]
    assert data["layout"] == v1_data()["layout"]


def test_malformed_v1_data_is_left_for_the_reader() -> None:
    data: JsonObject = {
        "format_version": 1,
        "project": {"operations": [1, {"id": V1_CUT_ID}]},
        "layout": [],
    }

    migrated = migrate(data)

    assert migrated["project"]["operations"][0] == 1
    assert migrated["project"]["operations"][1]["type"] == "fabrication"
    assert migrated["layout"] == []
