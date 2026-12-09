"""Tests for the open document."""

from pathlib import Path

import pytest

from baby_plm.app import AddOperation, Document, with_project_extension
from baby_plm.domain import Operation
from baby_plm.persistence import ProjectFileError


def test_new_document_is_untitled_and_unmodified() -> None:
    document = Document.new()

    assert document.path is None
    assert document.display_name == "Sans titre"
    assert not document.is_modified
    assert document.project.operations == {}


def test_change_marks_document_as_modified() -> None:
    document = Document.new()

    document.undo_stack.push(AddOperation(Operation("Cut")))

    assert document.is_modified


def test_undo_back_to_saved_state_is_unmodified() -> None:
    document = Document.new()
    document.undo_stack.push(AddOperation(Operation("Cut")))

    document.undo_stack.undo()

    assert not document.is_modified


def test_save_without_file_is_rejected() -> None:
    with pytest.raises(ValueError):
        Document.new().save()


def test_save_as_then_open_round_trip(tmp_path: Path) -> None:
    document = Document.new()
    cut = Operation("Cut")
    document.undo_stack.push(AddOperation(cut))

    document.save_as(tmp_path / "frame")

    assert document.path == tmp_path / "frame.bplm"
    assert document.display_name == "frame.bplm"
    assert not document.is_modified
    reopened = Document.open(tmp_path / "frame.bplm")
    assert reopened.project.get_operation(cut.id) == cut
    assert reopened.path == tmp_path / "frame.bplm"
    assert not reopened.is_modified


def test_save_writes_to_current_file(tmp_path: Path) -> None:
    document = Document.new()
    document.save_as(tmp_path / "frame.bplm")
    cut = Operation("Cut")
    document.undo_stack.push(AddOperation(cut))

    document.save()

    assert not document.is_modified
    assert cut.id in Document.open(tmp_path / "frame.bplm").project.operations


def test_failed_save_keeps_document_modified_and_its_file(tmp_path: Path) -> None:
    document = Document.new()
    document.undo_stack.push(AddOperation(Operation("Cut")))

    with pytest.raises(OSError):
        document.save_as(tmp_path / "missing-dir" / "frame.bplm")

    assert document.path is None
    assert document.is_modified


def test_open_invalid_file_raises(tmp_path: Path) -> None:
    path = tmp_path / "broken.bplm"
    path.write_bytes(b"not a zip")

    with pytest.raises(ProjectFileError):
        Document.open(path)


def test_listeners_are_notified_on_save(tmp_path: Path) -> None:
    document = Document.new()
    calls: list[None] = []
    document.subscribe(lambda: calls.append(None))

    document.save_as(tmp_path / "frame.bplm")

    assert calls


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("frame", "frame.bplm"),
        ("frame.bplm", "frame.bplm"),
        ("frame.BPLM", "frame.BPLM"),
        ("v1.2", "v1.2.bplm"),
    ],
)
def test_with_project_extension(given: str, expected: str) -> None:
    assert with_project_extension(Path(given)) == Path(expected)
