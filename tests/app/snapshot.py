"""Comparable snapshot of a project state, for undo/redo tests."""

from dataclasses import dataclass
from datetime import date

from baby_plm.domain import Dependency, Operation, OperationId, Position, Project


@dataclass(frozen=True)
class Snapshot:
    """Project content, ignoring the insertion order of its collections."""

    name: str
    start_date: date | None
    operations: dict[OperationId, Operation]
    dependencies: frozenset[Dependency]
    positions: dict[OperationId, Position]


def snapshot(project: Project) -> Snapshot:
    """Capture the current content of the project."""
    return Snapshot(
        name=project.name,
        start_date=project.start_date,
        operations=dict(project.operations),
        dependencies=frozenset(project.dependencies),
        positions=dict(project.positions),
    )
