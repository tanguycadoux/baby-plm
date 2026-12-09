"""Comparable snapshot of a project state, for undo/redo tests."""

from dataclasses import dataclass
from datetime import date

from baby_plm.domain import Dependency, Operation, OperationId, Position, Project


@dataclass(frozen=True)
class Snapshot:
    """Project content, including the insertion order of operations and dependencies.

    Positions are compared as a mapping: their order carries no meaning.
    """

    name: str
    start_date: date | None
    operations: tuple[tuple[OperationId, Operation], ...]
    dependencies: tuple[Dependency, ...]
    positions: dict[OperationId, Position]


def snapshot(project: Project) -> Snapshot:
    """Capture the current content of the project."""
    return Snapshot(
        name=project.name,
        start_date=project.start_date,
        operations=tuple(project.operations.items()),
        dependencies=project.dependencies,
        positions=dict(project.positions),
    )
