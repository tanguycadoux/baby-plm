"""Tests for the validation warnings of the open project."""

from baby_plm.app import (
    ValidationWarning,
    WarnedOperation,
    WarningKind,
    validation_warnings,
    warnings_by_operation,
)
from baby_plm.domain import LOGISTICS, Dependency, Operation, Project

CUT = Operation("Cut")
WELD = Operation("Weld")
SHIP = Operation("Ship", type_id=LOGISTICS.id)
PAINT = Operation("Paint")


def project_with(*operations: Operation) -> Project:
    project = Project("Bike")
    for operation in operations:
        project.add_operation(operation)
    return project


def warned(operation: Operation, prefix: str = "OP") -> WarnedOperation:
    return WarnedOperation(operation.id, prefix, operation.label)


def test_linked_project_has_no_warning() -> None:
    project = project_with(CUT, WELD)
    project.add_dependency(Dependency(CUT.id, WELD.id))
    assert validation_warnings(project) == ()


def test_warnings_name_their_operations_with_prefix_and_label() -> None:
    project = project_with(CUT, WELD, SHIP, PAINT)
    project.add_dependency(Dependency(CUT.id, WELD.id))
    project.add_dependency(Dependency(WELD.id, CUT.id))
    assert validation_warnings(project) == (
        ValidationWarning(WarningKind.CYCLE, (warned(CUT), warned(WELD))),
        ValidationWarning(WarningKind.ISOLATED, (warned(SHIP, "LOG"),)),
        ValidationWarning(WarningKind.ISOLATED, (warned(PAINT),)),
    )


def test_warning_gives_its_operation_ids() -> None:
    warning = ValidationWarning(WarningKind.CYCLE, (warned(CUT), warned(WELD)))
    assert warning.operation_ids == [CUT.id, WELD.id]


def test_warnings_by_operation() -> None:
    project = project_with(CUT, WELD, SHIP)
    project.add_dependency(Dependency(CUT.id, WELD.id))
    project.add_dependency(Dependency(WELD.id, CUT.id))
    cycle, isolated = validation_warnings(project)
    assert warnings_by_operation((cycle, isolated)) == {
        CUT.id: [cycle],
        WELD.id: [cycle],
        SHIP.id: [isolated],
    }
