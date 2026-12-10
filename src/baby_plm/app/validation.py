"""Validation warnings of the open project, ready to be listed and highlighted."""

from dataclasses import dataclass
from enum import Enum, auto

from baby_plm.domain import CycleWarning, OperationId, Project, validate


class WarningKind(Enum):
    """What a validation warning is about."""

    CYCLE = auto()
    """Operations caught in a cycle of dependencies."""
    ISOLATED = auto()
    """Operation linked to no other one."""


@dataclass(frozen=True, slots=True)
class WarnedOperation:
    """An operation named by a warning, with what it takes to name it."""

    id: OperationId
    type_prefix: str
    label: str


@dataclass(frozen=True, slots=True)
class ValidationWarning:
    """One warning of the project and the operations it concerns."""

    kind: WarningKind
    operations: tuple[WarnedOperation, ...]

    @property
    def operation_ids(self) -> list[OperationId]:
        """The operations to select or highlight."""
        return [operation.id for operation in self.operations]


def validation_warnings(project: Project) -> tuple[ValidationWarning, ...]:
    """Every warning of the project: cycles first, then isolated operations.

    The order and the operations of each warning are those of
    ``domain.validate``.
    """
    return tuple(
        ValidationWarning(
            WarningKind.CYCLE
            if isinstance(warning, CycleWarning)
            else WarningKind.ISOLATED,
            tuple(_warned(project, o) for o in warning.operation_ids),
        )
        for warning in validate(project)
    )


def warnings_by_operation(
    warnings: tuple[ValidationWarning, ...],
) -> dict[OperationId, list[ValidationWarning]]:
    """The warnings concerning each operation, for operations with any."""
    by_operation: dict[OperationId, list[ValidationWarning]] = {}
    for warning in warnings:
        for operation_id in warning.operation_ids:
            by_operation.setdefault(operation_id, []).append(warning)
    return by_operation


def _warned(project: Project, operation_id: OperationId) -> WarnedOperation:
    operation = project.operations[operation_id]
    prefix = project.get_operation_type(operation.type_id).prefix
    return WarnedOperation(operation_id, prefix, operation.label)
