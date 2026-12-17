"""Automatic layout of the node view.

The nodes are placed in layers, from left to right along the dependencies:
the layer of an item is the length of the longest path leading to it.
Parallel branches are stacked vertically, in an order limiting the
crossings of the arrows (barycenter heuristic). An item continues the row
of its predecessor, so that the line only changes at a fork: the first
successor goes straight on, the next ones are stacked below. At a join,
the item continues the row of its topmost predecessor. Arrows spanning
several layers keep a lane of their own, so that they do not pass behind
an item.

Expanded groups are laid out recursively: their content is arranged
inside the frame, and the frame is one block at its own level. The sizes
of the items are given by the view (``LayoutMetrics``); the computation is
pure, and the positions are applied as commands.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from baby_plm.app.commands import MoveOperation, SetLayoutMode
from baby_plm.app.operation_tree import ordered_children
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import LayoutMode, OperationId, Position, Project

ORGANIZE_TEXT = "Organiser"
ORDERING_SWEEPS = 8
"""Most down-and-up passes reordering the layers to remove crossings."""


@dataclass(frozen=True, slots=True)
class LayoutMetrics:
    """Sizes the view gives to its items, and the gaps between them."""

    node_width: float
    node_height: float
    frame_padding: float
    """Margin between a frame and its content, on every side."""
    frame_title_height: float
    """Height of the title bar of a frame, above its top margin."""
    column_gap: float
    row_gap: float


def automatic_layout(
    project: Project,
    metrics: LayoutMetrics,
    current: Mapping[OperationId, Position] | None = None,
) -> dict[OperationId, Position]:
    """Positions of the operations arranged in layers, from the origin.

    Every visible item gets a position: nodes and collapsed groups at
    their top-left corner, expanded groups at the top-left corner of their
    frame. The content hidden in a collapsed group moves with it, from its
    ``current`` position (the operations missing from ``current`` keep no
    position).
    """
    block = _layout_level(project, ordered_children(project, None), metrics)
    positions = dict(block.positions)
    current = current or {}
    for group_id in project.collapsed_groups:
        if group_id not in positions or group_id not in current:
            continue
        old, new = current[group_id], positions[group_id]
        dx, dy = new.x - old.x, new.y - old.y
        for hidden in project.descendants_of(group_id):
            if hidden in current and hidden not in positions:
                at = current[hidden]
                positions[hidden] = Position(at.x + dx, at.y + dy)
    return positions


def organize(stack: UndoStack, positions: Mapping[OperationId, Position]) -> None:
    """Move the nodes to the given positions, as one entry named « Organiser ».

    Nodes already in place are not moved; nothing is recorded if none moves.
    """
    with stack.macro(ORGANIZE_TEXT):
        _push_moves(stack, positions)


def set_layout_mode(
    stack: UndoStack,
    mode: LayoutMode,
    positions: Mapping[OperationId, Position] | None = None,
) -> None:
    """Switch the layout mode, as one history entry.

    ``positions`` (typically the automatic layout shown so far) become the
    positions of the nodes in the same entry, so that leaving the automatic
    layout starts from what was on screen. Nothing happens if the mode is
    already ``mode``.
    """
    if stack.project.layout_mode is mode:
        return
    command = SetLayoutMode(mode)
    with stack.macro(command.text):
        stack.push(command)
        _push_moves(stack, positions or {})


def _push_moves(stack: UndoStack, positions: Mapping[OperationId, Position]) -> None:
    stored = stack.project.positions
    for operation_id, position in positions.items():
        if stored.get(operation_id) != position:
            stack.push(MoveOperation(operation_id, position))


# Layout of one level


@dataclass(slots=True)
class _Block:
    """Items laid out in a rectangle, positions relative to its corner."""

    width: float = 0.0
    height: float = 0.0
    positions: dict[OperationId, Position] = field(default_factory=dict)


def _layout_item(
    project: Project, operation_id: OperationId, metrics: LayoutMetrics
) -> _Block:
    """Block of an item: a node, or a frame around its laid-out content."""
    if not project.is_group(operation_id) or project.is_collapsed(operation_id):
        return _Block(
            metrics.node_width, metrics.node_height, {operation_id: Position(0, 0)}
        )
    content = _layout_level(project, ordered_children(project, operation_id), metrics)
    left = metrics.frame_padding
    top = metrics.frame_padding + metrics.frame_title_height
    positions = {operation_id: Position(0, 0)}
    for key, at in content.positions.items():
        positions[key] = Position(at.x + left, at.y + top)
    return _Block(
        content.width + 2 * left,
        content.height + top + metrics.frame_padding,
        positions,
    )


def _layout_level(
    project: Project, members: Sequence[OperationId], metrics: LayoutMetrics
) -> _Block:
    """Lay out sibling items in layers, each one as a block."""
    if not members:
        return _Block()
    blocks = [_layout_item(project, member, metrics) for member in members]
    edges = _acyclic(len(members), _level_edges(project, members))
    main_edges = _level_main_edges(project, members)
    ranks = _ranks(len(members), edges)
    layers, links, main = _with_lanes(ranks, edges, main_edges)
    layers = _order_layers(layers, links, main)
    heights = [block.height for block in blocks]
    lane = metrics.node_height
    heights += [lane] * (sum(map(len, layers)) - len(heights))
    ys = _place_vertically(layers, links, main, heights, metrics.row_gap)
    layers = [[node for node in layer if node < len(members)] for layer in layers]
    xs = _column_starts(layers, blocks, metrics.column_gap)
    result = _Block()
    for index, block in enumerate(blocks):
        x, y = xs[ranks[index]], ys[index]
        for key, at in block.positions.items():
            result.positions[key] = Position(at.x + x, at.y + y)
        result.width = max(result.width, x + block.width)
        result.height = max(result.height, y + block.height)
    return result


def _level_edges(
    project: Project, members: Sequence[OperationId]
) -> list[tuple[int, int]]:
    """Dependencies between the members (siblings), by index."""
    index = {member: i for i, member in enumerate(members)}
    return [
        (index[d.upstream], index[d.downstream])
        for d in project.dependencies
        if d.upstream in index and d.downstream in index
    ]


def _level_main_edges(
    project: Project, members: Sequence[OperationId]
) -> set[tuple[int, int]]:
    """Main links between the members, by index."""
    index = {member: i for i, member in enumerate(members)}
    return {
        (index[d.upstream], index[d.downstream])
        for d in project.main_links
        if d.upstream in index and d.downstream in index
    }


def _acyclic(count: int, edges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Edges without those closing a cycle (back edges of a depth-first search).

    The view refuses to create cycles, but a file may hold some (crossed
    links between subgroups, lifted by the migration of an older format).
    """
    successors: list[list[int]] = [[] for _ in range(count)]
    for upstream, downstream in edges:
        successors[upstream].append(downstream)
    state = [0] * count  # 0: not visited, 1: on the current path, 2: done
    back: set[tuple[int, int]] = set()
    for root in range(count):
        if state[root]:
            continue
        state[root] = 1
        stack = [(root, iter(successors[root]))]
        while stack:
            node, pending = stack[-1]
            following = next(pending, None)
            if following is None:
                state[node] = 2
                stack.pop()
            elif state[following] == 1:
                back.add((node, following))
            elif state[following] == 0:
                state[following] = 1
                stack.append((following, iter(successors[following])))
    return [edge for edge in edges if edge not in back]


def _ranks(count: int, edges: list[tuple[int, int]]) -> list[int]:
    """Layer of each item: length of the longest path leading to it."""
    predecessors: list[list[int]] = [[] for _ in range(count)]
    for upstream, downstream in edges:
        predecessors[downstream].append(upstream)
    ranks: list[int | None] = [None] * count
    for root in range(count):
        stack = [root]
        while stack:
            node = stack[-1]
            if ranks[node] is not None:
                stack.pop()
                continue
            missing = [p for p in predecessors[node] if ranks[p] is None]
            if missing:
                stack.extend(missing)
                continue
            ranks[node] = max(
                (_rank(ranks, p) + 1 for p in predecessors[node]), default=0
            )
            stack.pop()
    return [_rank(ranks, node) for node in range(count)]


def _rank(ranks: list[int | None], node: int) -> int:
    rank = ranks[node]
    assert rank is not None
    return rank


# Ordering of the layers


def _with_lanes(
    ranks: list[int],
    edges: list[tuple[int, int]],
    main_edges: set[tuple[int, int]],
) -> tuple[list[list[int]], list[tuple[int, int]], set[tuple[int, int]]]:
    """Items of each layer, the links between consecutive layers, and the
    links coming from main edges.

    Arrows spanning several layers go through virtual items (indices after
    the real ones) in the layers they cross: they count in the ordering, and
    keep a lane free in the placement.
    """
    count = len(ranks)
    layers: list[list[int]] = [[] for _ in range(max(ranks) + 1)]
    for node, rank in enumerate(ranks):
        layers[rank].append(node)
    links: list[tuple[int, int]] = []
    main: set[tuple[int, int]] = set()
    next_virtual = count
    for upstream, downstream in edges:
        first = len(links)
        previous = upstream
        for rank in range(ranks[upstream] + 1, ranks[downstream]):
            layers[rank].append(next_virtual)
            links.append((previous, next_virtual))
            previous = next_virtual
            next_virtual += 1
        links.append((previous, downstream))
        if (upstream, downstream) in main_edges:
            main.update(links[first:])
    return layers, links, main


def _order_layers(
    layers: list[list[int]],
    links: list[tuple[int, int]],
    main: set[tuple[int, int]],
) -> list[list[int]]:
    """Items of each layer, top to bottom, with few crossings of the arrows.

    Among successors of the same items, the end of a main link comes
    first, so that it goes straight on while the others are stacked below.
    """
    above, below = _neighbours(links)
    layers = [list(layer) for layer in layers]
    best = [list(layer) for layer in layers]
    best_crossings = _crossings(best, below)
    for _ in range(ORDERING_SWEEPS):
        if best_crossings == 0:
            break
        for index in range(1, len(layers)):
            _sort_by_barycenter(layers[index], layers[index - 1], above)
        for index in range(len(layers) - 2, -1, -1):
            _sort_by_barycenter(layers[index], layers[index + 1], below)
        crossings = _crossings(layers, below)
        if crossings < best_crossings:
            best, best_crossings = [list(layer) for layer in layers], crossings
    _main_first(best, above, below, main)
    return best


def _main_first(
    layers: list[list[int]],
    above: dict[int, list[int]],
    below: dict[int, list[int]],
    main: set[tuple[int, int]],
) -> None:
    """Move each end of a main link before the items sharing its predecessors.

    Such items are next to each other in their layer; a move adding
    crossings further down is undone.
    """
    ends = {downstream for _, downstream in main}
    for layer in layers:
        for node in [n for n in layer if n in ends]:
            preds = sorted(above.get(node, []))
            start = layer.index(node)
            while start > 0 and sorted(above.get(layer[start - 1], [])) == preds:
                start -= 1
            if start == layer.index(node):
                continue
            before = list(layer)
            crossings = _crossings(layers, below)
            layer.remove(node)
            layer.insert(start, node)
            if _crossings(layers, below) > crossings:
                layer[:] = before


def _neighbours(
    links: list[tuple[int, int]],
) -> tuple[dict[int, list[int]], dict[int, list[int]]]:
    """Items linked to each item, in the previous and in the next layer."""
    above: dict[int, list[int]] = {}
    below: dict[int, list[int]] = {}
    for upstream, downstream in links:
        below.setdefault(upstream, []).append(downstream)
        above.setdefault(downstream, []).append(upstream)
    return above, below


def _sort_by_barycenter(
    layer: list[int], fixed: list[int], neighbours: dict[int, list[int]]
) -> None:
    """Sort ``layer`` by the mean place of each item's neighbours in ``fixed``.

    An item without neighbours there keeps its place.
    """
    place = {node: i for i, node in enumerate(fixed)}

    def key(item: tuple[int, int]) -> float:
        index, node = item
        around = [place[n] for n in neighbours.get(node, []) if n in place]
        return sum(around) / len(around) if around else float(index)

    layer[:] = [node for _, node in sorted(enumerate(layer), key=key)]


def _crossings(layers: list[list[int]], below: dict[int, list[int]]) -> int:
    """Number of crossings between the links of consecutive layers."""
    total = 0
    for upper, lower in pairwise(layers):
        place = {node: i for i, node in enumerate(lower)}
        links = [
            (i, place[n])
            for i, node in enumerate(upper)
            for n in below.get(node, [])
            if n in place
        ]
        total += sum(
            1
            for a, (top_a, bottom_a) in enumerate(links)
            for top_b, bottom_b in links[a + 1 :]
            if (top_a - top_b) * (bottom_a - bottom_b) < 0
        )
    return total


# Placement


def _column_starts(
    layers: list[list[int]], blocks: list[_Block], gap: float
) -> list[float]:
    """Left edge of each layer: the widest block of a layer sets its width."""
    starts: list[float] = []
    x = 0.0
    for layer in layers:
        starts.append(x)
        x += max((blocks[node].width for node in layer), default=0.0) + gap
    return starts


def _place_vertically(
    layers: list[list[int]],
    links: list[tuple[int, int]],
    main: set[tuple[int, int]],
    heights: list[float],
    gap: float,
) -> list[float]:
    """Top edge of each item, keeping the order of the layers.

    Each item is aligned (centered) on one of its predecessors, so that
    chains of items form straight rows; then the rows are stacked as high
    as the items above them in the layers allow.
    """
    row = _align(layers, links, main)
    # Item right above each item of a row, in its layer.
    stacked: dict[int, list[tuple[int, int]]] = {}
    for layer in layers:
        for over, node in pairwise(layer):
            stacked.setdefault(row[node], []).append((over, node))
    centers: dict[int, float] = {}
    for layer in layers:
        for node in layer:
            pending = [row[node]]
            while pending:
                current = pending[-1]
                waiting = [
                    row[over]
                    for over, _ in stacked.get(current, [])
                    if row[over] not in centers
                ]
                if waiting:
                    pending.extend(waiting)
                    continue
                pending.pop()
                centers[current] = max(
                    (
                        centers[row[over]] + (heights[over] + heights[node]) / 2 + gap
                        for over, node in stacked.get(current, [])
                    ),
                    default=0.0,
                )
    tops = [centers[row[node]] - heights[node] / 2 for node in range(len(heights))]
    lowest = min(tops)
    return [top - lowest for top in tops]


def _align(
    layers: list[list[int]],
    links: list[tuple[int, int]],
    main: set[tuple[int, int]],
) -> list[int]:
    """Row of each item, named by its first item.

    Main links are aligned first. Then, going down each layer, an item
    continues the row of its topmost predecessor that still goes on
    straight, unless that crosses a row already continued: at a fork, the
    first successor goes straight on. The rows never cross, so stacking
    them terminates.
    """
    above, _ = _neighbours(links)
    row = list(range(sum(len(layer) for layer in layers)))
    continued: set[int] = set()
    for upper, lower in pairwise(layers):
        for predecessor, node in _alignments(upper, lower, above, main, continued):
            row[node] = row[predecessor]
    return row


def _alignments(
    upper: list[int],
    lower: list[int],
    above: dict[int, list[int]],
    main: set[tuple[int, int]],
    continued: set[int],
) -> list[tuple[int, int]]:
    """Pairs of aligned items between two layers, main links first.

    The predecessors chosen are added to ``continued``.
    """
    place = {node: i for i, node in enumerate(upper)}
    chosen: list[tuple[int, int]] = []  # (place in upper, place in lower)

    def free(index: int, at: int) -> bool:
        return upper[index] not in continued and all(
            (index - i) * (at - j) > 0 for i, j in chosen
        )

    def candidates(at: int, main_only: bool) -> list[int]:
        node = lower[at]
        return sorted(
            place[p] for p in above.get(node, []) if not main_only or (p, node) in main
        )

    for main_only in (True, False):
        aligned = {at for _, at in chosen}
        for at in range(len(lower)):
            if at in aligned:
                continue
            index = next((i for i in candidates(at, main_only) if free(i, at)), None)
            if index is not None:
                continued.add(upper[index])
                chosen.append((index, at))
    return [(upper[index], lower[at]) for index, at in chosen]
