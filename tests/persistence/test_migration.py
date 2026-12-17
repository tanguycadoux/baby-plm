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

    assert migrated["format_version"] == FORMAT_VERSION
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


# Version 2 to version 3

A = "a0000000-0000-4000-8000-000000000001"
A1 = "a0000000-0000-4000-8000-000000000011"
A2 = "a0000000-0000-4000-8000-000000000012"
B = "b0000000-0000-4000-8000-000000000001"
B1 = "b0000000-0000-4000-8000-000000000011"
B2 = "b0000000-0000-4000-8000-000000000012"
X = "c0000000-0000-4000-8000-000000000001"


def v2_data(*links: tuple[str, str]) -> JsonObject:
    """Groups A (A1, A2) and B (B1, B2), and X at top level."""
    parents = {A: None, A1: A, A2: A, B: None, B1: B, B2: B, X: None}
    return {
        "format_version": 2,
        "project": {
            "operations": [{"id": o, "parent": p} for o, p in parents.items()],
            "dependencies": [{"upstream": u, "downstream": d} for u, d in links],
        },
        "layout": {},
    }


def dependencies(data: JsonObject) -> list[tuple[str, str]]:
    return [(d["upstream"], d["downstream"]) for d in data["project"]["dependencies"]]


def test_v2_links_between_siblings_are_kept() -> None:
    migrated = migrate(v2_data((A1, A2), (A, X), (X, B)))

    assert migrated["format_version"] == 3
    assert dependencies(migrated) == [(A1, A2), (A, X), (X, B)]


def test_v2_links_between_levels_are_lifted_without_duplicates() -> None:
    migrated = migrate(v2_data((X, A1), (A2, B1), (X, A2), (A, B), (B2, X)))

    assert dependencies(migrated) == [(X, A), (A, B), (B, X)]


def test_v2_crossed_links_between_subgroups_are_kept_as_a_cycle() -> None:
    migrated = migrate(v2_data((A1, B1), (B2, A2)))

    assert dependencies(migrated) == [(A, B), (B, A)]


def test_v2_migration_does_not_modify_its_input() -> None:
    data = v2_data((X, A1))

    migrate(data)

    assert dependencies(data) == [(X, A1)]


def test_malformed_v2_dependencies_are_left_for_the_reader() -> None:
    data = v2_data((X, A1))
    data["project"]["dependencies"].append({"upstream": 1})

    migrated = migrate(data)

    assert migrated["project"]["dependencies"] == data["project"]["dependencies"]
