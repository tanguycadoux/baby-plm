"""Tests for operations and dependencies."""

from dataclasses import FrozenInstanceError, replace
from datetime import timedelta

import pytest

from baby_plm.domain import Dependency, Operation, new_operation_id


def test_operations_get_unique_ids() -> None:
    assert Operation("Cut").id != Operation("Cut").id


def test_operation_is_immutable() -> None:
    operation = Operation("Cut")

    with pytest.raises(FrozenInstanceError):
        operation.label = "Weld"  # type: ignore[misc]


def test_replace_keeps_the_id() -> None:
    operation = Operation("Cut")

    edited = replace(operation, label="Laser cut")

    assert edited.id == operation.id
    assert edited.label == "Laser cut"


def test_negative_duration_is_rejected() -> None:
    with pytest.raises(ValueError):
        Operation("Cut", estimated_duration=timedelta(hours=-1))


def test_dependency_involves_both_ends() -> None:
    upstream, downstream, other = (
        new_operation_id(),
        new_operation_id(),
        new_operation_id(),
    )
    dependency = Dependency(upstream, downstream)

    assert dependency.involves(upstream)
    assert dependency.involves(downstream)
    assert not dependency.involves(other)
