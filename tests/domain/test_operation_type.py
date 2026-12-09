"""Tests for operation types and their management in a project."""

from dataclasses import FrozenInstanceError, replace

import pytest

from baby_plm.domain import (
    ASSEMBLY,
    BUILT_IN_OPERATION_TYPES,
    DEFAULT_OPERATION_TYPE_ID,
    FABRICATION,
    LOGISTICS,
    BuiltInOperationTypeError,
    DomainError,
    DuplicateOperationTypeError,
    DuplicatePrefixError,
    InvalidOperationTypeNameError,
    InvalidPrefixError,
    Operation,
    OperationType,
    OperationTypeId,
    OperationTypeInUseError,
    Project,
    RemovedOperationType,
    UnknownOperationTypeError,
    is_built_in_operation_type,
    new_operation_type_id,
)


def custom(name: str, prefix: str) -> OperationType:
    return OperationType(new_operation_type_id(), name, prefix)


@pytest.fixture
def project() -> Project:
    return Project("Frame")


# Value object


def test_built_in_types() -> None:
    assert [(t.id, t.name, t.prefix) for t in BUILT_IN_OPERATION_TYPES] == [
        ("fabrication", "Fabrication", "OP"),
        ("assembly", "Assemblage", "ASM"),
        ("logistics", "Logistique", "LOG"),
    ]
    assert BUILT_IN_OPERATION_TYPES == (FABRICATION, ASSEMBLY, LOGISTICS)


def test_default_type_is_fabrication() -> None:
    assert FABRICATION.id == DEFAULT_OPERATION_TYPE_ID
    assert Operation("Cut").type_id == FABRICATION.id


def test_operation_type_is_immutable() -> None:
    operation_type = custom("Contrôle", "CTL")

    with pytest.raises(FrozenInstanceError):
        operation_type.prefix = "QC"  # type: ignore[misc]


def test_new_operation_type_ids_are_unique() -> None:
    assert new_operation_type_id() != new_operation_type_id()


def test_is_built_in_operation_type() -> None:
    assert all(is_built_in_operation_type(t.id) for t in BUILT_IN_OPERATION_TYPES)
    assert not is_built_in_operation_type(new_operation_type_id())


@pytest.mark.parametrize("prefix", ["A", "CTL", "ABCDEF"])
def test_valid_prefixes(prefix: str) -> None:
    assert custom("Contrôle", prefix).prefix == prefix


@pytest.mark.parametrize(
    "prefix", ["", "ABCDEFG", "ctl", "Ctl", "CT1", "C-T", "C T", " CTL", "ÉTU"]
)
def test_invalid_prefixes_are_rejected(prefix: str) -> None:
    with pytest.raises(InvalidPrefixError) as error:
        custom("Contrôle", prefix)
    assert error.value.prefix == prefix


@pytest.mark.parametrize("name", ["", "   "])
def test_empty_name_is_rejected(name: str) -> None:
    with pytest.raises(InvalidOperationTypeNameError):
        custom(name, "CTL")


def test_validation_errors_are_domain_errors() -> None:
    assert issubclass(InvalidPrefixError, DomainError)
    assert issubclass(InvalidOperationTypeNameError, DomainError)


# Project: listing


def test_new_project_has_built_in_types_only(project: Project) -> None:
    assert tuple(project.operation_types.values()) == BUILT_IN_OPERATION_TYPES
    assert project.custom_operation_types == ()


def test_operation_types_view_is_read_only(project: Project) -> None:
    operation_type = custom("Contrôle", "CTL")

    with pytest.raises(TypeError):
        project.operation_types[operation_type.id] = operation_type  # type: ignore[index]


def test_get_operation_type(project: Project) -> None:
    assert project.get_operation_type(ASSEMBLY.id) == ASSEMBLY


def test_get_unknown_operation_type_is_rejected(project: Project) -> None:
    unknown = new_operation_type_id()

    with pytest.raises(UnknownOperationTypeError) as error:
        project.get_operation_type(unknown)
    assert error.value.type_id == unknown


# Project: adding


def test_add_operation_type_after_built_in_types(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    paint = custom("Peinture", "PNT")
    project.add_operation_type(control)
    project.add_operation_type(paint)

    assert tuple(project.operation_types.values()) == (
        *BUILT_IN_OPERATION_TYPES,
        control,
        paint,
    )
    assert project.custom_operation_types == (control, paint)
    assert project.get_operation_type(control.id) == control


def test_add_operation_type_at_index(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    paint = custom("Peinture", "PNT")
    project.add_operation_type(control)

    project.add_operation_type(paint, index=0)

    assert project.custom_operation_types == (paint, control)
    assert tuple(project.operation_types.values())[:3] == BUILT_IN_OPERATION_TYPES


def test_add_operation_type_twice_is_rejected(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)

    with pytest.raises(DuplicateOperationTypeError):
        project.add_operation_type(replace(control, prefix="QC"))


def test_add_built_in_type_is_rejected(project: Project) -> None:
    with pytest.raises(DuplicateOperationTypeError):
        project.add_operation_type(replace(FABRICATION, prefix="FAB"))


def test_add_operation_type_with_built_in_prefix_is_rejected(
    project: Project,
) -> None:
    with pytest.raises(DuplicatePrefixError) as error:
        project.add_operation_type(custom("Opération", "OP"))
    assert error.value.prefix == "OP"
    assert error.value.type_id == FABRICATION.id
    assert project.custom_operation_types == ()


def test_add_operation_type_with_custom_prefix_is_rejected(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)

    with pytest.raises(DuplicatePrefixError):
        project.add_operation_type(custom("Contrôle final", "CTL"))
    assert project.custom_operation_types == (control,)


def test_prefixes_sharing_a_start_are_distinct(project: Project) -> None:
    project.add_operation_type(custom("Opération spéciale", "OPS"))

    assert len(project.custom_operation_types) == 1


# Project: updating


def test_update_operation_type_returns_previous_value(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)
    edited = replace(control, name="Contrôle qualité", prefix="QC")

    previous = project.update_operation_type(edited)

    assert previous == control
    assert project.get_operation_type(control.id) == edited
    assert project.custom_operation_types == (edited,)


def test_update_operation_type_keeps_its_prefix(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)

    project.update_operation_type(replace(control, name="Contrôle qualité"))

    assert project.get_operation_type(control.id).name == "Contrôle qualité"


def test_update_operation_type_keeps_order(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    paint = custom("Peinture", "PNT")
    project.add_operation_type(control)
    project.add_operation_type(paint)

    edited = replace(control, prefix="QC")
    project.update_operation_type(edited)

    assert project.custom_operation_types == (edited, paint)


def test_update_operation_type_with_used_prefix_is_rejected(
    project: Project,
) -> None:
    control = custom("Contrôle", "CTL")
    paint = custom("Peinture", "PNT")
    project.add_operation_type(control)
    project.add_operation_type(paint)

    with pytest.raises(DuplicatePrefixError):
        project.update_operation_type(replace(control, prefix="PNT"))
    with pytest.raises(DuplicatePrefixError):
        project.update_operation_type(replace(control, prefix="ASM"))
    assert project.get_operation_type(control.id) == control


def test_update_unknown_operation_type_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationTypeError):
        project.update_operation_type(custom("Contrôle", "CTL"))


@pytest.mark.parametrize("built_in", BUILT_IN_OPERATION_TYPES)
def test_update_built_in_type_is_rejected(
    project: Project, built_in: OperationType
) -> None:
    with pytest.raises(BuiltInOperationTypeError) as error:
        project.update_operation_type(replace(built_in, name="Autre"))
    assert error.value.type_id == built_in.id
    assert project.get_operation_type(built_in.id) == built_in


# Project: removing


def test_remove_operation_type_returns_what_restores_it(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    paint = custom("Peinture", "PNT")
    project.add_operation_type(control)
    project.add_operation_type(paint)

    removed = project.remove_operation_type(control.id)

    assert removed == RemovedOperationType(control, 0)
    assert project.custom_operation_types == (paint,)
    assert control.id not in project.operation_types


def test_restore_operation_type_puts_it_back_in_place(project: Project) -> None:
    types = [custom("Contrôle", "CTL"), custom("Peinture", "PNT"), custom("X", "X")]
    for operation_type in types:
        project.add_operation_type(operation_type)
    before = tuple(project.operation_types.values())

    project.restore_operation_type(project.remove_operation_type(types[1].id))

    assert tuple(project.operation_types.values()) == before


def test_removed_prefix_can_be_reused(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)
    project.remove_operation_type(control.id)

    project.add_operation_type(custom("Contrôle final", "CTL"))


def test_remove_unknown_operation_type_is_rejected(project: Project) -> None:
    with pytest.raises(UnknownOperationTypeError):
        project.remove_operation_type(new_operation_type_id())


@pytest.mark.parametrize("built_in", BUILT_IN_OPERATION_TYPES)
def test_remove_built_in_type_is_rejected(
    project: Project, built_in: OperationType
) -> None:
    with pytest.raises(BuiltInOperationTypeError):
        project.remove_operation_type(built_in.id)
    assert project.get_operation_type(built_in.id) == built_in


def test_remove_used_operation_type_is_rejected(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)
    first = Operation("Check size", type_id=control.id)
    second = Operation("Check welds", type_id=control.id)
    project.add_operation(first)
    project.add_operation(Operation("Cut"))
    project.add_operation(second)

    with pytest.raises(OperationTypeInUseError) as error:
        project.remove_operation_type(control.id)
    assert error.value.type_id == control.id
    assert error.value.operation_ids == (first.id, second.id)
    assert project.custom_operation_types == (control,)


def test_type_can_be_removed_once_no_longer_used(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)
    check = Operation("Check", type_id=control.id)
    project.add_operation(check)

    project.update_operation(replace(check, type_id=FABRICATION.id))
    project.remove_operation_type(control.id)

    assert project.custom_operation_types == ()


# Project: operations refer to known types


def test_add_operation_with_custom_type(project: Project) -> None:
    control = custom("Contrôle", "CTL")
    project.add_operation_type(control)
    check = Operation("Check", type_id=control.id)

    project.add_operation(check)

    assert project.get_operation(check.id).type_id == control.id


def test_add_operation_with_built_in_type(project: Project) -> None:
    delivery = Operation("Deliver", type_id=LOGISTICS.id)

    project.add_operation(delivery)

    assert project.get_operation(delivery.id).type_id == LOGISTICS.id


def test_add_operation_with_unknown_type_is_rejected(project: Project) -> None:
    unknown = OperationTypeId("unknown")

    with pytest.raises(UnknownOperationTypeError) as error:
        project.add_operation(Operation("Check", type_id=unknown))
    assert error.value.type_id == unknown
    assert project.operations == {}


def test_update_operation_with_unknown_type_is_rejected(project: Project) -> None:
    cut = Operation("Cut")
    project.add_operation(cut)

    with pytest.raises(UnknownOperationTypeError):
        project.update_operation(replace(cut, type_id=new_operation_type_id()))
    assert project.get_operation(cut.id) == cut


def test_update_operation_type_of_operation(project: Project) -> None:
    cut = Operation("Cut")
    project.add_operation(cut)

    project.update_operation(replace(cut, type_id=ASSEMBLY.id))

    assert project.get_operation(cut.id).type_id == ASSEMBLY.id
