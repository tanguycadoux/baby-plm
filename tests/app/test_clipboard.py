"""Tests for copying, cutting, pasting and duplicating operations."""

import pytest

from baby_plm.app import (
    AddDependency,
    AddOperation,
    AddOperationType,
    ClipboardContent,
    Document,
    SetCollapsed,
    copy_operations,
    cut_operations,
    decode_clipboard,
    duplicate_operations,
    encode_clipboard,
    group_operations,
    image_ref,
    paste_operations,
)
from baby_plm.domain import (
    Dependency,
    ImageRef,
    Operation,
    OperationId,
    OperationType,
    OperationTypeId,
    Position,
)
from tests.app.snapshot import snapshot

PNG = b"\x89PNG\r\n\x1a\n cut"
PNG_REF = image_ref(PNG)
CONTROL = OperationType(OperationTypeId("control"), "Contrôle", "CTL")

DRILL = Operation("Drill")
CUT = Operation("Cut", images=(PNG_REF,))
WELD = Operation("Weld", type_id=CONTROL.id)
PAINT = Operation("Paint")


@pytest.fixture
def document() -> Document:
    """Drill -> [Cut -> Weld] -> Paint; the group is expanded."""
    document = Document.new()
    document.store_image(PNG_REF, PNG)
    stack = document.undo_stack
    stack.push(AddOperationType(CONTROL))
    stack.push(AddOperation(DRILL, Position(-300, 200)))
    stack.push(AddOperation(CUT, Position(0, 0)))
    stack.push(AddOperation(WELD, Position(300, 0)))
    stack.push(AddOperation(PAINT, Position(600, 200)))
    stack.push(AddDependency(Dependency(CUT.id, WELD.id)))
    group = group_operations(stack, [CUT.id, WELD.id])
    stack.push(AddDependency(Dependency(DRILL.id, group.id)))
    stack.push(AddDependency(Dependency(group.id, PAINT.id)))
    stack.set_clean()
    return document


@pytest.fixture
def group(document: Document) -> OperationId:
    return document.project.parent_of(CUT.id) or pytest.fail("no group")


def labels(document: Document, ids: list[OperationId]) -> list[str]:
    return [document.project.operations[o].label for o in ids]


def copy(document: Document, ids: list[OperationId]) -> ClipboardContent:
    content = copy_operations(document, ids)
    assert content is not None
    return content


# Copy


def test_copy_nothing_returns_none(document: Document) -> None:
    assert copy_operations(document, []) is None


def test_copying_a_group_copies_its_content(
    document: Document, group: OperationId
) -> None:
    content = copy(document, [group])

    clip = content.project
    assert content.roots == (group,)
    assert clip.children_of(group) == (CUT.id, WELD.id)
    assert clip.dependencies == (Dependency(CUT.id, WELD.id),)
    assert set(content.images) == {PNG_REF}
    assert clip.custom_operation_types == (CONTROL,)


def test_copy_skips_operations_nested_in_another_copied_one(
    document: Document, group: OperationId
) -> None:
    content = copy(document, [CUT.id, group])

    assert content.roots == (group,)


def test_copy_keeps_only_dependencies_inside_the_selection(
    document: Document, group: OperationId
) -> None:
    content = copy(document, [DRILL.id, group])

    assert content.roots == (DRILL.id, group)
    assert content.project.dependencies == (
        Dependency(CUT.id, WELD.id),
        Dependency(DRILL.id, group),
    )


def test_copy_does_not_change_the_document(
    document: Document, group: OperationId
) -> None:
    before = snapshot(document.project)

    copy(document, [group, DRILL.id])

    assert snapshot(document.project) == before
    assert document.undo_stack.is_clean


def test_copy_fills_missing_positions(document: Document) -> None:
    lone = Operation("Lone")
    document.undo_stack.push(AddOperation(lone))

    content = copy_operations(
        document,
        [lone.id, DRILL.id],
        {lone.id: Position(5, 6), DRILL.id: Position(1, 1)},
    )

    assert content is not None
    assert content.project.positions[lone.id] == Position(5, 6)
    assert content.project.positions[DRILL.id] == Position(-300, 200)


def test_clipboard_bytes_round_trip(document: Document, group: OperationId) -> None:
    content = copy(document, [group, DRILL.id])

    decoded = decode_clipboard(encode_clipboard(content))

    assert snapshot(decoded.project) == snapshot(content.project)
    assert decoded.images == content.images


# Paste


def test_paste_inserts_copies_with_new_ids(
    document: Document, group: OperationId
) -> None:
    content = copy(document, [group])

    roots = paste_operations(document, content)

    project = document.project
    (copy_id,) = roots
    assert copy_id != group
    assert project.parent_of(copy_id) is None
    assert labels(document, roots) == ["Nouveau groupe"]
    cut_copy, weld_copy = project.children_of(copy_id)
    assert labels(document, [cut_copy, weld_copy]) == ["Cut", "Weld"]
    assert {cut_copy, weld_copy}.isdisjoint({CUT.id, WELD.id})
    assert Dependency(cut_copy, weld_copy) in project.dependencies
    assert project.operations[cut_copy].images == (PNG_REF,)
    assert project.operations[weld_copy].type_id == CONTROL.id
    assert len(project.operations) == 8


def test_paste_does_not_copy_dependencies_to_the_outside(
    document: Document, group: OperationId
) -> None:
    before = len(document.project.dependencies)

    paste_operations(document, copy(document, [group]))

    assert len(document.project.dependencies) == before + 1


def test_paste_is_one_history_entry(document: Document, group: OperationId) -> None:
    before = snapshot(document.project)
    paste_operations(document, copy(document, [group, DRILL.id]))
    after = snapshot(document.project)
    stack = document.undo_stack

    assert stack.undo_text == "Coller"
    stack.undo()
    assert snapshot(document.project) == before
    stack.redo()
    assert snapshot(document.project) == after


def test_paste_twice_gives_distinct_copies(document: Document) -> None:
    content = copy(document, [DRILL.id])

    first = paste_operations(document, content)
    second = paste_operations(document, content)

    assert first != second
    assert labels(document, first + second) == ["Drill", "Drill"]


def test_paste_at_moves_the_center_of_the_nodes(
    document: Document, group: OperationId
) -> None:
    content = copy(document, [DRILL.id, group])

    drill_copy, group_copy = paste_operations(
        document, content, at=Position(10, 20), node_size=(100, 50)
    )

    project = document.project
    cut_copy, weld_copy = project.children_of(group_copy)
    # The nodes span x from -300 to 400 (Weld's right) and y from 0 to 250
    # (Drill's bottom): their center (50, 125) goes to (10, 20).
    assert project.positions[drill_copy] == Position(-340, 95)
    assert project.positions[cut_copy] == Position(-40, -105)
    assert project.positions[weld_copy] == Position(260, -105)


def test_paste_without_target_shifts_from_the_originals(document: Document) -> None:
    (drill_copy,) = paste_operations(document, copy(document, [DRILL.id]))

    assert document.project.positions[drill_copy] == Position(-270, 230)


def test_paste_in_a_group(document: Document, group: OperationId) -> None:
    (drill_copy,) = paste_operations(document, copy(document, [DRILL.id]), group)

    assert document.project.parent_of(drill_copy) == group


def test_paste_keeps_collapsed_groups(document: Document, group: OperationId) -> None:
    document.undo_stack.push(SetCollapsed(group, True))

    (group_copy,) = paste_operations(document, copy(document, [group]))

    assert document.project.is_collapsed(group_copy)


def test_paste_stores_the_images(document: Document) -> None:
    content = copy(document, [CUT.id])
    other = Document.new()

    (cut_copy,) = paste_operations(other, content)

    assert other.project.operations[cut_copy].images == (PNG_REF,)
    assert other.images[PNG_REF] == PNG


def test_paste_in_another_project_adds_missing_types(document: Document) -> None:
    other = Document.new()

    (weld_copy,) = paste_operations(other, copy(document, [WELD.id]))

    assert other.project.custom_operation_types == (CONTROL,)
    assert other.project.operations[weld_copy].type_id == CONTROL.id
    other.undo_stack.undo()
    assert not other.project.custom_operation_types


def test_paste_uses_the_type_with_the_same_prefix(document: Document) -> None:
    other = Document.new()
    local = OperationType(OperationTypeId("local"), "Contrôle qualité", "CTL")
    other.undo_stack.push(AddOperationType(local))

    (weld_copy,) = paste_operations(other, copy(document, [WELD.id]))

    assert other.project.custom_operation_types == (local,)
    assert other.project.operations[weld_copy].type_id == local.id


# Cut


def test_cut_removes_as_one_entry(document: Document, group: OperationId) -> None:
    before = snapshot(document.project)

    cut_operations(document.undo_stack, [group, DRILL.id])

    assert set(document.project.operations) == {PAINT.id}
    assert document.undo_stack.undo_text == "Couper"
    document.undo_stack.undo()
    assert snapshot(document.project) == before


def test_cut_then_paste_brings_the_operations_back(
    document: Document, group: OperationId
) -> None:
    content = copy(document, [group])
    cut_operations(document.undo_stack, [group])

    (group_copy,) = paste_operations(document, content)

    assert len(document.project.descendants_of(group_copy)) == 2


# Duplicate


def test_duplicate_next_to_the_originals(
    document: Document, group: OperationId
) -> None:
    copies = duplicate_operations(document, [CUT.id, DRILL.id])

    project = document.project
    drill_copy, cut_copy = copies
    assert labels(document, copies) == ["Drill", "Cut"]
    assert project.parent_of(cut_copy) == group
    assert project.parent_of(drill_copy) is None
    assert project.positions[cut_copy] == Position(30, 30)
    assert document.undo_stack.undo_text == "Dupliquer"


def test_duplicate_keeps_links_between_the_copies(
    document: Document, group: OperationId
) -> None:
    drill_copy, group_copy = duplicate_operations(document, [DRILL.id, group])

    assert Dependency(drill_copy, group_copy) in document.project.dependencies


def test_duplicate_nothing(document: Document) -> None:
    assert duplicate_operations(document, []) == []
    assert document.undo_stack.is_clean


def test_duplicate_keeps_image_refs(document: Document) -> None:
    (cut_copy,) = duplicate_operations(document, [CUT.id])

    assert document.project.operations[cut_copy].images == (ImageRef(PNG_REF),)
