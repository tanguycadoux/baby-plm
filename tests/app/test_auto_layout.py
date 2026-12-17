"""Tests for the automatic layout of the node view."""

import pytest

from baby_plm.app import (
    LayoutMetrics,
    UndoStack,
    automatic_layout,
    organize,
    set_layout_mode,
)
from baby_plm.domain import (
    Dependency,
    LayoutMode,
    Operation,
    OperationId,
    Position,
    Project,
)

METRICS = LayoutMetrics(
    node_width=100,
    node_height=40,
    frame_padding=10,
    frame_title_height=20,
    column_gap=50,
    row_gap=20,
)
COLUMN = 150.0  # node width + column gap
ROW = 60.0  # node height + row gap


def build(
    labels: str, links: list[str], groups: dict[str, str] | None = None
) -> tuple[Project, dict[str, OperationId]]:
    """Project with one operation per letter, ``"AB"`` linking A to B."""
    project = Project("Test")
    ids: dict[str, OperationId] = {}
    for label in labels:
        operation = Operation(label)
        project.add_operation(operation)
        ids[label] = operation.id
    for child, parent in (groups or {}).items():
        project.set_parent(ids[child], ids[parent])
    for link in links:
        project.add_dependency(Dependency(ids[link[0]], ids[link[1]]))
    return project, ids


def column(position: Position) -> int:
    return round(position.x / COLUMN)


def test_empty_project_has_no_position() -> None:
    assert automatic_layout(Project("Empty"), METRICS) == {}


def test_chain_is_one_straight_row_from_the_origin() -> None:
    project, ids = build("ABC", ["AB", "BC"])

    layout = automatic_layout(project, METRICS)

    assert layout == {
        ids["A"]: Position(0, 0),
        ids["B"]: Position(COLUMN, 0),
        ids["C"]: Position(2 * COLUMN, 0),
    }


def test_layer_is_the_longest_path() -> None:
    project, ids = build("ABCD", ["AB", "BC", "AC", "CD"])

    layout = automatic_layout(project, METRICS)

    assert [column(layout[ids[x]]) for x in "ABCD"] == [0, 1, 2, 3]


def test_fork_and_join_keep_the_main_line_straight() -> None:
    project, ids = build("ABCD", ["AB", "AC", "BD", "CD"])

    layout = automatic_layout(project, METRICS)

    a, b, c, d = (layout[ids[x]] for x in "ABCD")
    assert column(b) == column(c) == 1
    assert a.y == b.y == d.y == 0  # the first branch goes straight on
    assert c.y - b.y == ROW  # the next one is stacked below


def test_join_does_not_move_its_predecessors() -> None:
    # A -> B -> C -> D -> E, and X -> Y joining at D.
    project, ids = build("ABCDEXY", ["AB", "BC", "CD", "DE", "XY", "YD"])

    layout = automatic_layout(project, METRICS)

    assert {layout[ids[x]].y for x in "ABCDE"} == {0}
    assert {layout[ids[x]].y for x in "XY"} == {ROW}


def test_item_without_fork_stays_on_the_row_of_its_predecessor() -> None:
    # C has a single predecessor B: it stays on B's row, even though its
    # successor D also comes from Y, below.
    project, ids = build("ABCDXY", ["AB", "BC", "CD", "XY", "YD"])

    layout = automatic_layout(project, METRICS)

    assert layout[ids["C"]].y == layout[ids["B"]].y


def test_long_arrow_keeps_its_lane() -> None:
    # A -> D spans two layers: B and C, in those layers, leave its lane free.
    project, ids = build("ABCDXY", ["AD", "XB", "BC", "CD", "YB"])

    layout = automatic_layout(project, METRICS)

    lane = layout[ids["A"]].y
    assert all(abs(layout[ids[x]].y - lane) >= METRICS.node_height for x in "BC")


def test_main_link_goes_straight_on_at_a_fork() -> None:
    project, ids = build("ABC", ["AB", "AC"])
    project.set_main_link(Dependency(ids["A"], ids["C"]), True)

    layout = automatic_layout(project, METRICS)

    assert layout[ids["A"]].y == layout[ids["C"]].y == 0
    assert layout[ids["B"]].y == ROW


def test_join_follows_its_main_link() -> None:
    project, ids = build("ABXYD", ["AB", "BD", "XY", "YD"])
    project.set_main_link(Dependency(ids["Y"], ids["D"]), True)

    layout = automatic_layout(project, METRICS)

    assert layout[ids["D"]].y == layout[ids["Y"]].y == ROW
    assert layout[ids["A"]].y == layout[ids["B"]].y == 0


def test_long_main_link_keeps_its_row() -> None:
    # A -> D skips a layer; B -> C -> D is the other way in.
    project, ids = build("ABCD", ["AB", "BC", "CD", "AD"])
    project.set_main_link(Dependency(ids["A"], ids["D"]), True)

    layout = automatic_layout(project, METRICS)

    assert layout[ids["A"]].y == layout[ids["D"]].y


def test_independent_chains_stay_on_their_own_rows() -> None:
    project, ids = build("ABCD", ["AB", "CD"])

    layout = automatic_layout(project, METRICS)

    assert layout[ids["A"]].y == layout[ids["B"]].y
    assert layout[ids["C"]].y == layout[ids["D"]].y
    assert layout[ids["C"]].y - layout[ids["A"]].y == ROW


def _crossings(
    layout: dict[OperationId, Position],
    links: list[tuple[str, str]],
    ids: dict[str, OperationId],
) -> int:
    segments = [(layout[ids[a]].y, layout[ids[b]].y) for a, b in links]
    return sum(
        1
        for i, (a1, b1) in enumerate(segments)
        for a2, b2 in segments[i + 1 :]
        if (a1 - a2) * (b1 - b2) < 0
    )


def test_branches_are_ordered_to_avoid_crossings() -> None:
    # A and B come first in the project, but A feeds D and B feeds C.
    project, ids = build("ABCD", ["AD", "BC"])
    project.reorder_operation(ids["D"], 2)

    layout = automatic_layout(project, METRICS)

    assert _crossings(layout, [("A", "D"), ("B", "C")], ids) == 0


def test_items_do_not_overlap() -> None:
    project, _ = build("ABCDEFG", ["AB", "AC", "AD", "BE", "CE", "DF", "FG", "EG"])

    layout = automatic_layout(project, METRICS)

    boxes = list(layout.values())
    for i, first in enumerate(boxes):
        for second in boxes[i + 1 :]:
            assert (
                abs(first.x - second.x) >= METRICS.node_width
                or abs(first.y - second.y) >= METRICS.node_height
            )


def test_expanded_group_content_is_laid_out_inside_its_frame() -> None:
    project, ids = build("XGAB", ["XG", "AB"], {"A": "G", "B": "G"})

    layout = automatic_layout(project, METRICS)

    # The frame is 10 + 20 + 40 + 10 high: X is centered on it.
    assert layout[ids["X"]] == Position(0, 20)
    assert layout[ids["G"]] == Position(COLUMN, 0)
    assert layout[ids["A"]] == Position(COLUMN + 10, 30)  # padding, title bar
    assert layout[ids["B"]] == Position(COLUMN + 10 + COLUMN, 30)


def test_frame_is_one_block_of_its_size() -> None:
    # The frame holds two nodes in a row: 10 + 100 + 50 + 100 + 10 wide.
    project, ids = build("GABY", ["AB", "GY"], {"A": "G", "B": "G"})

    layout = automatic_layout(project, METRICS)

    assert layout[ids["Y"]].x == 270 + METRICS.column_gap
    # The frame (80 high) and the node are centered on the same line.
    assert layout[ids["Y"]].y - layout[ids["G"]].y == (80 - 40) / 2


def test_collapsed_group_is_a_node_and_moves_its_hidden_content() -> None:
    project, ids = build("XGA", ["XG"], {"A": "G"})
    project.set_collapsed(ids["G"], True)
    current = {
        ids["X"]: Position(500, 500),
        ids["G"]: Position(800, 500),
        ids["A"]: Position(820, 540),
    }

    layout = automatic_layout(project, METRICS, current)

    assert layout[ids["G"]] == Position(COLUMN, 0)
    assert layout[ids["A"]] == Position(COLUMN + 20, 40)


def test_crossed_links_between_groups_do_not_break_the_layout() -> None:
    # A -> B and B -> A: a cycle between the groups A and B.
    project, ids = build(
        "ABCDEF", ["AB", "BA"], {"C": "A", "D": "A", "E": "B", "F": "B"}
    )

    layout = automatic_layout(project, METRICS)

    assert set(layout) == set(ids.values())
    assert layout[ids["A"]].x != layout[ids["B"]].x


@pytest.fixture
def stack() -> UndoStack:
    project, _ = build("AB", ["AB"])
    stack = UndoStack(project)
    stack.set_clean()
    return stack


def test_organize_moves_nodes_as_one_entry(stack: UndoStack) -> None:
    layout = automatic_layout(stack.project, METRICS)

    organize(stack, layout)

    assert dict(stack.project.positions) == layout
    assert stack.undo_text == "Organiser"
    stack.undo()
    assert dict(stack.project.positions) == {}


def test_organize_records_nothing_when_nodes_are_in_place(stack: UndoStack) -> None:
    organize(stack, automatic_layout(stack.project, METRICS))
    stack.set_clean()

    organize(stack, automatic_layout(stack.project, METRICS))

    assert stack.is_clean


def test_switching_to_automatic_keeps_the_positions(stack: UndoStack) -> None:
    set_layout_mode(stack, LayoutMode.AUTOMATIC)

    assert stack.project.layout_mode is LayoutMode.AUTOMATIC
    assert stack.undo_text == "Disposition automatique"
    assert dict(stack.project.positions) == {}


def test_switching_to_manual_starts_from_the_layout_shown(stack: UndoStack) -> None:
    set_layout_mode(stack, LayoutMode.AUTOMATIC)
    layout = automatic_layout(stack.project, METRICS)

    set_layout_mode(stack, LayoutMode.MANUAL, layout)

    assert stack.project.layout_mode is LayoutMode.MANUAL
    assert dict(stack.project.positions) == layout
    assert stack.undo_text == "Disposition manuelle"
    stack.undo()
    assert stack.project.layout_mode.value == "automatic"
    assert dict(stack.project.positions) == {}


def test_setting_the_current_mode_records_nothing(stack: UndoStack) -> None:
    set_layout_mode(stack, LayoutMode.MANUAL)

    assert stack.is_clean
