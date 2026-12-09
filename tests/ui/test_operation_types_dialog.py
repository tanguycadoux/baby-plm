"""Tests for the operation types dialog."""

import pytest
from pytestqt.qtbot import QtBot

from baby_plm.app import AddOperation, Document
from baby_plm.domain import ASSEMBLY, FABRICATION, Operation, OperationTypeId
from baby_plm.ui.operation_types_dialog import OperationTypesDialog


@pytest.fixture
def document() -> Document:
    return Document.new()


@pytest.fixture
def dialog(qtbot: QtBot, document: Document) -> OperationTypesDialog:
    dialog = OperationTypesDialog(document.undo_stack)
    qtbot.addWidget(dialog)
    return dialog


def rows(dialog: OperationTypesDialog) -> list[tuple[str, str]]:
    table = dialog.table
    result = []
    for row in range(table.rowCount()):
        name, prefix = table.item(row, 0), table.item(row, 1)
        assert name is not None and prefix is not None
        result.append((name.text(), prefix.text()))
    return result


def add(dialog: OperationTypesDialog, name: str, prefix: str) -> None:
    dialog.name_edit.setText(name)
    dialog.prefix_edit.setText(prefix)
    dialog.add_button.click()


def custom_id(document: Document) -> OperationTypeId:
    (operation_type,) = document.project.custom_operation_types
    return operation_type.id


def custom_names(document: Document) -> list[str]:
    return [t.name for t in document.project.custom_operation_types]


def test_lists_built_in_types_read_only(dialog: OperationTypesDialog) -> None:
    assert rows(dialog) == [
        ("Fabrication", "OP"),
        ("Assemblage", "ASM"),
        ("Logistique", "LOG"),
    ]
    dialog.select_type(FABRICATION.id)
    assert dialog.name_edit.text() == "Fabrication"
    assert not dialog.update_button.isEnabled()
    assert not dialog.remove_button.isEnabled()
    assert dialog.add_button.isEnabled()


def test_add_type_is_one_undo_entry(
    dialog: OperationTypesDialog, document: Document
) -> None:
    add(dialog, "Contrôle", "ctl")

    assert rows(dialog)[-1] == ("Contrôle", "CTL")
    assert dialog.selected_type_id() == custom_id(document)
    assert dialog.update_button.isEnabled()
    assert document.undo_stack.undo_text == "Ajouter le type"
    assert dialog.error_text() == ""


def test_update_type(dialog: OperationTypesDialog, document: Document) -> None:
    add(dialog, "Contrôle", "CTL")

    dialog.name_edit.setText("Inspection")
    dialog.prefix_edit.setText("INS")
    dialog.update_button.click()

    assert rows(dialog)[-1] == ("Inspection", "INS")
    assert document.undo_stack.undo_text == "Modifier le type"


def test_remove_type(dialog: OperationTypesDialog, document: Document) -> None:
    add(dialog, "Contrôle", "CTL")

    dialog.remove_button.click()

    assert len(rows(dialog)) == 3
    assert dialog.selected_type_id() is None
    assert document.undo_stack.undo_text == "Supprimer le type"


@pytest.mark.parametrize(
    ("name", "prefix", "message"),
    [
        ("", "CTL", "Le nom du type ne doit pas être vide."),
        ("Contrôle", "C2", "Le préfixe doit compter de 1 à 6 lettres"),
        ("Contrôle", "ÉCL", "Le préfixe doit compter de 1 à 6 lettres"),
        ("Contrôle", "", "Le préfixe doit compter de 1 à 6 lettres"),
        ("Contrôle", "ASM", "« ASM » est déjà utilisé par le type « Assemblage »"),
    ],
)
def test_invalid_type_shows_error(
    dialog: OperationTypesDialog,
    document: Document,
    name: str,
    prefix: str,
    message: str,
) -> None:
    add(dialog, name, prefix)

    assert message in dialog.error_text()
    assert not dialog.error_label.isHidden()
    assert document.project.custom_operation_types == ()
    assert not document.undo_stack.can_undo


def test_type_in_use_cannot_be_removed(
    dialog: OperationTypesDialog, document: Document
) -> None:
    add(dialog, "Contrôle", "CTL")
    type_id = custom_id(document)
    for label in ("Check", "Test"):
        document.undo_stack.push(AddOperation(Operation(label, type_id=type_id)))
    dialog.select_type(type_id)

    dialog.remove_button.click()

    assert dialog.error_text() == (
        "Le type « Contrôle » est encore utilisé par 2 opérations."
    )
    assert type_id in document.project.operation_types


def test_selecting_another_type_clears_the_error(
    dialog: OperationTypesDialog,
) -> None:
    add(dialog, "", "CTL")

    dialog.select_type(ASSEMBLY.id)

    assert dialog.error_text() == ""
    assert dialog.error_label.isHidden()


def test_undo_after_closing_updates_the_project(
    dialog: OperationTypesDialog, document: Document
) -> None:
    add(dialog, "Contrôle", "CTL")
    add(dialog, "Peinture", "PNT")
    dialog.accept()

    document.undo_stack.undo()
    assert custom_names(document) == ["Contrôle"]
    document.undo_stack.undo()
    assert custom_names(document) == []
    document.undo_stack.redo()
    assert custom_names(document) == ["Contrôle"]


def test_undo_while_open_refreshes_the_list(
    dialog: OperationTypesDialog, document: Document
) -> None:
    add(dialog, "Contrôle", "CTL")

    document.undo_stack.undo()

    assert len(rows(dialog)) == 3
