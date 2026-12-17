"""Tests for the conversion between projects and JSON data."""

import json
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest

from baby_plm.domain import (
    ImageRef,
    LayoutMode,
    Operation,
    OperationId,
    Position,
    Project,
)
from baby_plm.persistence import (
    FORMAT_VERSION,
    InvalidProjectContentError,
    UnserializableProjectError,
    project_from_dict,
    project_to_dict,
)
from baby_plm.persistence.serialization import is_valid_image_ref, referenced_images
from tests.persistence.conftest import CUT_IMAGE, WELD_IMAGE, assert_same_project


def _by_label(project: Project, label: str) -> OperationId:
    return next(o.id for o in project.operations.values() if o.label == label)


# Writing


def test_data_is_versioned(project: Project) -> None:
    assert project_to_dict(project)["format_version"] == FORMAT_VERSION


def test_operation_fields_are_written(project: Project) -> None:
    cut = next(iter(project.operations.values()))

    written = project_to_dict(project)["project"]["operations"][0]

    assert written == {
        "id": str(cut.id),
        "type": "fabrication",
        "parent": str(_by_label(project, "Joints")),
        "label": "Cut tubes",
        "description": "Saw the tubes to length",
        "estimated_duration_seconds": 5400,
        "duration_mode": "manual",
        "resource": "Saw",
        "images": ["cut.png"],
    }


def test_group_fields_are_written(project: Project) -> None:
    written = project_to_dict(project)["project"]["operations"][5]

    assert written["label"] == "Frame"
    assert written["type"] == "assembly"
    assert written["parent"] is None
    assert written["duration_mode"] == "computed"


def test_only_custom_operation_types_are_written(project: Project) -> None:
    written = project_to_dict(project)["project"]["operation_types"]

    assert written == [
        {"id": "control", "name": "Contrôle", "prefix": "CTL"},
        {"id": "coating", "name": "Revêtement", "prefix": "RVT"},
    ]


def test_collapsed_groups_are_kept_apart_in_layout(project: Project) -> None:
    frame = _by_label(project, "Frame")
    project.set_collapsed(frame, True)

    data = project_to_dict(project)

    assert data["layout"]["collapsed"] == [
        str(_by_label(project, "Joints")),
        str(frame),
    ]


def test_project_fields_are_written(project: Project) -> None:
    written = project_to_dict(project)["project"]

    assert written["name"] == "Frame"
    assert written["start_date"] == "2026-03-02"


def test_missing_values_are_written_as_null() -> None:
    project = Project("Empty")
    project.add_operation(Operation("Cut"))

    written = project_to_dict(project)["project"]

    assert written["start_date"] is None
    assert written["operations"][0]["estimated_duration_seconds"] is None


def test_positions_are_kept_apart_in_layout(project: Project) -> None:
    data = project_to_dict(project)
    ids = [str(i) for i in project.operations]

    assert "positions" not in data["project"]
    assert data["layout"]["positions"] == {
        ids[0]: {"x": 0, "y": 0},
        ids[1]: {"x": 150.5, "y": -20.25},
        ids[3]: {"x": 300, "y": 40},
        ids[5]: {"x": -50, "y": 10},
    }


def test_positions_follow_operation_order(project: Project) -> None:
    first_id = next(iter(project.operations))
    project.move_operation(first_id, Position(1, 1))

    positions = project_to_dict(project)["layout"]["positions"]

    assert next(iter(positions)) == str(first_id)


def test_data_is_json_serializable(project: Project) -> None:
    text = json.dumps(project_to_dict(project))

    assert json.loads(text) == project_to_dict(project)


def test_sub_second_durations_are_refused() -> None:
    project = Project("Frame")
    project.add_operation(Operation("Cut", estimated_duration=timedelta(seconds=1.5)))

    with pytest.raises(UnserializableProjectError):
        project_to_dict(project)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_non_finite_positions_are_refused(value: float) -> None:
    project = Project("Frame")
    project.add_operation(Operation("Cut"), Position(value, 0))

    with pytest.raises(UnserializableProjectError):
        project_to_dict(project)


@pytest.mark.parametrize("ref", ["", ".", "..", "a/b.png", "a\\b.png", "a\0.png"])
def test_unsafe_image_refs_are_refused(ref: str) -> None:
    project = Project("Frame")
    project.add_operation(Operation("Cut", images=(ImageRef(ref),)))

    assert not is_valid_image_ref(ref)
    with pytest.raises(UnserializableProjectError):
        project_to_dict(project)


def test_referenced_images_are_unique_and_ordered(project: Project) -> None:
    assert referenced_images(project) == [CUT_IMAGE, WELD_IMAGE]


# Round trip


def test_layout_mode_is_written_in_layout(project: Project) -> None:
    assert project_to_dict(project)["layout"]["mode"] == "manual"
    project.layout_mode = LayoutMode.AUTOMATIC
    assert project_to_dict(project)["layout"]["mode"] == "automatic"


def test_round_trip_keeps_the_automatic_layout_mode(project: Project) -> None:
    project.layout_mode = LayoutMode.AUTOMATIC
    assert_same_project(project_from_dict(project_to_dict(project)), project)


def test_missing_layout_mode_reads_as_manual(project: Project) -> None:
    project.layout_mode = LayoutMode.AUTOMATIC
    data = project_to_dict(project)
    del data["layout"]["mode"]

    assert project_from_dict(data).layout_mode is LayoutMode.MANUAL


def test_main_links_are_written_in_layout(project: Project) -> None:
    dependency = project.dependencies[0]
    project.set_main_link(dependency, True)

    written = project_to_dict(project)["layout"]["main_links"]

    assert written == [
        {"upstream": str(dependency.upstream), "downstream": str(dependency.downstream)}
    ]


def test_round_trip_keeps_the_main_links(project: Project) -> None:
    project.set_main_link(project.dependencies[0], True)

    assert_same_project(project_from_dict(project_to_dict(project)), project)


def test_missing_main_links_read_as_none(project: Project) -> None:
    project.set_main_link(project.dependencies[0], True)
    data = project_to_dict(project)
    del data["layout"]["main_links"]

    assert project_from_dict(data).main_links == frozenset()


def test_main_link_of_an_unknown_dependency_is_rejected(project: Project) -> None:
    data = project_to_dict(project)
    first = data["project"]["operations"][0]["id"]
    data["layout"]["main_links"] = [{"upstream": first, "downstream": first}]

    with pytest.raises(InvalidProjectContentError):
        project_from_dict(data)


def test_round_trip_keeps_everything(project: Project) -> None:
    assert_same_project(project_from_dict(project_to_dict(project)), project)


def test_round_trip_keeps_groups_declared_after_their_children(
    project: Project,
) -> None:
    loaded = project_from_dict(project_to_dict(project))
    frame = _by_label(loaded, "Frame")

    assert loaded.children_of(frame) == (
        _by_label(loaded, "Paint"),
        _by_label(loaded, "Joints"),
    )


def test_round_trip_of_empty_project() -> None:
    project = Project("Empty")

    assert_same_project(project_from_dict(project_to_dict(project)), project)


# Reading invalid data


Mutation = Callable[[dict[str, Any]], None]


def _first_operation(data: dict[str, Any]) -> dict[str, Any]:
    operation: dict[str, Any] = data["project"]["operations"][0]
    return operation


def _first_type(data: dict[str, Any]) -> dict[str, Any]:
    operation_type: dict[str, Any] = data["project"]["operation_types"][0]
    return operation_type


INVALID_CONTENT: dict[str, Mutation] = {
    "missing project": lambda d: d.pop("project"),
    "missing layout": lambda d: d.pop("layout"),
    "project not an object": lambda d: d.update(project=[]),
    "missing name": lambda d: d["project"].pop("name"),
    "name not a string": lambda d: d["project"].update(name=3),
    "invalid start date": lambda d: d["project"].update(start_date="2026-13-45"),
    "start date not a string": lambda d: d["project"].update(start_date=20260302),
    "operations not a list": lambda d: d["project"].update(operations={}),
    "operation not an object": lambda d: d["project"].update(operations=[1]),
    "missing operation id": lambda d: _first_operation(d).pop("id"),
    "invalid operation id": lambda d: _first_operation(d).update(id="nope"),
    "missing label": lambda d: _first_operation(d).pop("label"),
    "duration not an int": lambda d: _first_operation(d).update(
        estimated_duration_seconds=1.5
    ),
    "duration is a bool": lambda d: _first_operation(d).update(
        estimated_duration_seconds=True
    ),
    "negative duration": lambda d: _first_operation(d).update(
        estimated_duration_seconds=-1
    ),
    "huge duration": lambda d: _first_operation(d).update(
        estimated_duration_seconds=10**20
    ),
    "images not a list": lambda d: _first_operation(d).update(images="cut.png"),
    "image ref not a string": lambda d: _first_operation(d).update(images=[1]),
    "unsafe image ref": lambda d: _first_operation(d).update(images=["../x"]),
    "duplicate operation": lambda d: d["project"]["operations"].append(
        _first_operation(d)
    ),
    "dependency on unknown operation": lambda d: d["project"]["dependencies"][0].update(
        upstream="00000000-0000-0000-0000-000000000000"
    ),
    "self dependency": lambda d: d["project"]["dependencies"][0].update(
        upstream=d["project"]["dependencies"][0]["downstream"]
    ),
    "duplicate dependency": lambda d: d["project"]["dependencies"].append(
        d["project"]["dependencies"][0]
    ),
    "missing dependency end": lambda d: d["project"]["dependencies"][0].pop("upstream"),
    "missing operation types": lambda d: d["project"].pop("operation_types"),
    "operation types not a list": lambda d: d["project"].update(operation_types={}),
    "operation type not an object": lambda d: d["project"].update(
        operation_types=["control"]
    ),
    "missing operation type prefix": lambda d: _first_type(d).pop("prefix"),
    "invalid operation type prefix": lambda d: _first_type(d).update(prefix="ctl"),
    "blank operation type name": lambda d: _first_type(d).update(name=" "),
    "duplicate operation type": lambda d: d["project"]["operation_types"].append(
        _first_type(d)
    ),
    "custom type with a built-in id": lambda d: _first_type(d).update(id="fabrication"),
    "duplicate prefix": lambda d: _first_type(d).update(prefix="OP"),
    "missing operation type": lambda d: _first_operation(d).pop("type"),
    "unknown operation type": lambda d: _first_operation(d).update(type="nope"),
    "operation type not a string": lambda d: _first_operation(d).update(type=1),
    "missing parent": lambda d: _first_operation(d).pop("parent"),
    "parent not a string": lambda d: _first_operation(d).update(parent=1),
    "invalid parent id": lambda d: _first_operation(d).update(parent="nope"),
    "unknown parent": lambda d: _first_operation(d).update(
        parent="00000000-0000-0000-0000-000000000000"
    ),
    "own parent": lambda d: _first_operation(d).update(
        parent=_first_operation(d)["id"]
    ),
    "hierarchy cycle": lambda d: d["project"]["operations"][5].update(
        parent=_first_operation(d)["id"]
    ),
    "dependency on an ancestor": lambda d: d["project"]["dependencies"].append(
        {
            "upstream": _first_operation(d)["id"],
            "downstream": _first_operation(d)["parent"],
        }
    ),
    "dependency between levels": lambda d: d["project"]["dependencies"].append(
        {
            "upstream": _first_operation(d)["id"],
            "downstream": d["project"]["operations"][3]["id"],
        }
    ),
    "missing duration mode": lambda d: _first_operation(d).pop("duration_mode"),
    "unknown duration mode": lambda d: _first_operation(d).update(duration_mode="auto"),
    "missing collapsed": lambda d: d["layout"].pop("collapsed"),
    "unknown layout mode": lambda d: d["layout"].update(mode="diagonal"),
    "layout mode not a string": lambda d: d["layout"].update(mode=1),
    "collapsed not a list": lambda d: d["layout"].update(collapsed={}),
    "collapsed id not a string": lambda d: d["layout"].update(collapsed=[1]),
    "invalid collapsed id": lambda d: d["layout"].update(collapsed=["nope"]),
    "collapsed unknown operation": lambda d: d["layout"].update(
        collapsed=["00000000-0000-0000-0000-000000000000"]
    ),
    "positions not an object": lambda d: d["layout"].update(positions=[]),
    "position not an object": lambda d: d["layout"]["positions"].update(
        {_first_operation(d)["id"]: [0, 0]}
    ),
    "position of unknown operation": lambda d: d["layout"]["positions"].update(
        {"00000000-0000-0000-0000-000000000000": {"x": 0, "y": 0}}
    ),
    "invalid position key": lambda d: d["layout"]["positions"].update(
        {"nope": {"x": 0, "y": 0}}
    ),
    "position coordinate not a number": lambda d: d["layout"]["positions"].update(
        {_first_operation(d)["id"]: {"x": "0", "y": 0}}
    ),
    "position coordinate is a bool": lambda d: d["layout"]["positions"].update(
        {_first_operation(d)["id"]: {"x": True, "y": 0}}
    ),
    "position coordinate not finite": lambda d: d["layout"]["positions"].update(
        {_first_operation(d)["id"]: {"x": float("nan"), "y": 0}}
    ),
    "missing position coordinate": lambda d: d["layout"]["positions"].update(
        {_first_operation(d)["id"]: {"x": 0}}
    ),
}


@pytest.mark.parametrize("mutation", INVALID_CONTENT.values(), ids=INVALID_CONTENT)
def test_invalid_content_is_rejected(project: Project, mutation: Mutation) -> None:
    data = project_to_dict(project)
    mutation(data)

    with pytest.raises(InvalidProjectContentError):
        project_from_dict(data)
