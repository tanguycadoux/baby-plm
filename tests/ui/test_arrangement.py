"""Tests for aligning and distributing nodes in the node editor."""

import pytest
from PySide6.QtWidgets import QMenu
from pytestqt.qtbot import QtBot

from baby_plm.app import (
    AddOperation,
    Alignment,
    Distribution,
    Document,
    group_operations,
    set_group_collapsed,
)
from baby_plm.domain import Operation, OperationId, Position
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.node_editor.style import NODE_HEIGHT, NODE_WIDTH

ONE = Operation("One")
TWO = Operation("Two")
THREE = Operation("Three")
OUTSIDE = Operation("Outside")


@pytest.fixture
def document() -> Document:
    document = Document.new()
    stack = document.undo_stack
    stack.push(AddOperation(ONE, Position(0, 0)))
    stack.push(AddOperation(TWO, Position(500, 300)))
    stack.push(AddOperation(THREE, Position(200, 90)))
    stack.push(AddOperation(OUTSIDE, Position(-700, 700)))
    stack.set_clean()
    return document


@pytest.fixture
def scene(qtbot: QtBot, document: Document) -> NodeScene:
    scene = NodeScene()
    scene.set_document(document)
    return scene


def positions(document: Document, *operations: Operation) -> list[tuple[float, float]]:
    stored = document.project.positions
    return [(stored[o.id].x, stored[o.id].y) for o in operations]


def test_align_left_moves_selection_only(scene: NodeScene, document: Document) -> None:
    scene.select_operations([ONE.id, TWO.id, THREE.id])
    scene.align_selection(Alignment.LEFT)
    assert positions(document, ONE, TWO, THREE) == [(0, 0), (0, 300), (0, 90)]
    assert positions(document, OUTSIDE) == [(-700, 700)]


def test_align_is_one_undoable_entry(scene: NodeScene, document: Document) -> None:
    scene.select_operations([ONE.id, TWO.id, THREE.id])
    scene.align_selection(Alignment.TOP)
    assert document.undo_stack.undo_text == Alignment.TOP.text
    document.undo_stack.undo()
    assert positions(document, ONE, TWO, THREE) == [(0, 0), (500, 300), (200, 90)]


def test_align_right_uses_node_width(scene: NodeScene, document: Document) -> None:
    scene.select_operations([ONE.id, TWO.id])
    scene.align_selection(Alignment.RIGHT)
    assert positions(document, ONE, TWO) == [(500, 0), (500, 300)]
    assert NODE_WIDTH > 0 and NODE_HEIGHT > 0


def test_distribute_horizontally(scene: NodeScene, document: Document) -> None:
    scene.select_operations([ONE.id, TWO.id, THREE.id])
    scene.distribute_selection(Distribution.HORIZONTAL)
    assert positions(document, ONE, TWO, THREE)[2][0] == pytest.approx(250)
    assert positions(document, ONE, TWO, THREE)[0] == (0, 0)
    assert document.undo_stack.undo_text == Distribution.HORIZONTAL.text


def test_actions_need_enough_items(scene: NodeScene) -> None:
    scene.select_operations([ONE.id])
    assert not scene.can_align_selection()
    scene.select_operations([ONE.id, TWO.id])
    assert scene.can_align_selection()
    assert not scene.can_distribute_selection()
    scene.select_operations([ONE.id, TWO.id, THREE.id])
    assert scene.can_distribute_selection()


def test_too_few_items_change_nothing(scene: NodeScene, document: Document) -> None:
    scene.select_operations([ONE.id])
    scene.align_selection(Alignment.LEFT)
    assert not document.undo_stack.can_undo or document.undo_stack.undo_text != (
        Alignment.LEFT.text
    )
    assert positions(document, ONE) == [(0, 0)]


def _group(document: Document, members: list[Operation]) -> OperationId:
    return group_operations(document.undo_stack, [m.id for m in members]).id


def test_frame_carries_its_content(scene: NodeScene, document: Document) -> None:
    group = _group(document, [TWO, THREE])
    scene.sync()
    before = positions(document, TWO, THREE)
    scene.select_operations([group, ONE.id])
    scene.align_selection(Alignment.LEFT)
    after = positions(document, TWO, THREE)
    shifts = {round(a[0] - b[0], 6) for a, b in zip(after, before, strict=True)}
    assert len(shifts) == 1  # the whole frame moved by the same amount
    frame = scene.item(group).sceneBoundingRect()
    assert frame.left() == pytest.approx(scene.item(ONE.id).sceneBoundingRect().left())


def test_collapsed_group_carries_hidden_content(
    scene: NodeScene, document: Document
) -> None:
    group = _group(document, [TWO, THREE])
    set_group_collapsed(document.undo_stack, group, True)
    scene.sync()
    before = positions(document, TWO, THREE)
    scene.select_operations([group, ONE.id])
    scene.align_selection(Alignment.TOP)
    after = positions(document, TWO, THREE)
    shifts = {round(a[1] - b[1], 6) for a, b in zip(after, before, strict=True)}
    assert len(shifts) == 1
    top = scene.item(group).sceneBoundingRect().top()
    assert top == pytest.approx(scene.item(ONE.id).sceneBoundingRect().top())


def test_selected_child_of_selected_frame_is_ignored(
    scene: NodeScene, document: Document
) -> None:
    group = _group(document, [TWO, THREE])
    scene.sync()
    scene.select_operations([group, TWO.id, ONE.id])
    assert not scene.can_distribute_selection()  # frame and One only
    assert scene.can_align_selection()


def test_arrange_menu_entries(scene: NodeScene) -> None:
    scene.select_operations([ONE.id, TWO.id])
    menu = QMenu()
    scene.fill_arrange_menu(menu)
    actions = [a for a in menu.actions() if not a.isSeparator()]
    assert len(actions) == 2 + len(Alignment) + len(Distribution)
    enabled = {a.text(): a.isEnabled() for a in actions}
    assert enabled[Alignment.LEFT.text]
    assert not enabled[Distribution.HORIZONTAL.text]
