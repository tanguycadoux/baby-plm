"""Shared fixtures for the persistence tests."""

from datetime import date, timedelta

import pytest

from baby_plm.domain import Dependency, ImageRef, Operation, Position, Project

CUT_IMAGE = ImageRef("cut.png")
WELD_IMAGE = ImageRef("weld.jpg")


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
    paint = Operation("Paint")
    inspect = Operation("Inspect", estimated_duration=timedelta(0))
    project.add_operation(cut, Position(0, 0))
    project.add_operation(weld, Position(150.5, -20.25))
    project.add_operation(paint)
    project.add_operation(inspect, Position(300, 40))
    project.add_dependency(Dependency(weld.id, paint.id))
    project.add_dependency(Dependency(cut.id, weld.id))
    project.add_dependency(Dependency(weld.id, inspect.id))
    return project


def assert_same_project(actual: Project, expected: Project) -> None:
    """Compare two projects field by field, including orders."""
    assert actual.name == expected.name
    assert actual.start_date == expected.start_date
    assert list(actual.operations.items()) == list(expected.operations.items())
    assert actual.dependencies == expected.dependencies
    assert dict(actual.positions) == dict(expected.positions)
