"""Shared fixtures for the persistence tests."""

from datetime import date, timedelta
from typing import Any

import pytest

from baby_plm.domain import (
    ASSEMBLY,
    Dependency,
    DurationMode,
    ImageRef,
    Operation,
    OperationType,
    OperationTypeId,
    Position,
    Project,
)

CUT_IMAGE = ImageRef("cut.png")
WELD_IMAGE = ImageRef("weld.jpg")
CONTROL = OperationType(OperationTypeId("control"), "Contrôle", "CTL")
COATING = OperationType(OperationTypeId("coating"), "Revêtement", "RVT")


@pytest.fixture
def project() -> Project:
    """A small routing using every field of the model."""
    project = Project("Frame", date(2026, 3, 2))
    cut = Operation(
        "Cut tubes",
        description="Saw the tubes to length",
        estimated_duration=timedelta(hours=1, minutes=30),
        resource="Saw",
        images=(CUT_IMAGE,),
    )
    weld = Operation(
        "Weld",
        estimated_duration=timedelta(days=2, seconds=5),
        images=(WELD_IMAGE, CUT_IMAGE),
    )
    paint = Operation("Paint", type_id=COATING.id)
    inspect = Operation("Inspect", estimated_duration=timedelta(0), type_id=CONTROL.id)
    frame = Operation("Frame", duration_mode=DurationMode.COMPUTED, type_id=ASSEMBLY.id)
    joints = Operation("Joints", type_id=ASSEMBLY.id)
    project.add_operation_type(CONTROL)
    project.add_operation_type(COATING)
    project.add_operation(cut, Position(0, 0))
    project.add_operation(weld, Position(150.5, -20.25))
    project.add_operation(paint)
    project.add_operation(inspect, Position(300, 40))
    # Groups come after their children in the insertion order.
    project.add_operation(joints)
    project.add_operation(frame, Position(-50, 10))
    project.set_parent(joints.id, frame.id)
    project.set_parent(cut.id, joints.id)
    project.set_parent(weld.id, joints.id)
    project.set_parent(paint.id, frame.id)
    project.set_collapsed(joints.id, True)
    project.add_dependency(Dependency(joints.id, paint.id))
    project.add_dependency(Dependency(cut.id, weld.id))
    project.add_dependency(Dependency(frame.id, inspect.id))
    return project


V1_CUT_ID = "8c1e3d2a-0000-4000-8000-000000000001"
V1_WELD_ID = "8c1e3d2a-0000-4000-8000-000000000002"


def v1_data() -> dict[str, Any]:
    """Project data as written by version 1 of the format."""
    return {
        "format_version": 1,
        "project": {
            "name": "Frame",
            "start_date": "2026-03-02",
            "operations": [
                {
                    "id": V1_CUT_ID,
                    "label": "Cut",
                    "description": "Saw the tubes",
                    "estimated_duration_seconds": 5400,
                    "resource": "Saw",
                    "images": ["cut.png"],
                },
                {
                    "id": V1_WELD_ID,
                    "label": "Weld",
                    "description": "",
                    "estimated_duration_seconds": None,
                    "resource": "",
                    "images": [],
                },
            ],
            "dependencies": [{"upstream": V1_CUT_ID, "downstream": V1_WELD_ID}],
        },
        "layout": {"positions": {V1_CUT_ID: {"x": 0.0, "y": 120.5}}},
    }


def assert_same_project(actual: Project, expected: Project) -> None:
    """Compare two projects field by field, including orders."""
    assert actual.name == expected.name
    assert actual.start_date == expected.start_date
    assert list(actual.operations.items()) == list(expected.operations.items())
    assert actual.dependencies == expected.dependencies
    assert dict(actual.positions) == dict(expected.positions)
    assert list(actual.operation_types) == list(expected.operation_types)
    assert {o: actual.parent_of(o) for o in actual.operations} == {
        o: expected.parent_of(o) for o in expected.operations
    }
    assert actual.collapsed_groups == expected.collapsed_groups
    assert actual.main_links == expected.main_links
    assert actual.layout_mode is expected.layout_mode
