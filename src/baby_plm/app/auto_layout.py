"""Automatic layout of the node view.

The nodes are placed in layers, from left to right along the dependencies:
the layer of an item is the length of the longest path leading to it.
Parallel branches are stacked vertically, in an order limiting the
crossings of the arrows (barycenter heuristic), and each item is moved
toward its neighbours so that chains stay straight.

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
PLACEMENT_SWEEPS = 2
"""Down-and-up passes moving items toward their neighbours."""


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
    ranks = _ranks(len(members), edges)
    layers = _order_layers(ranks, edges)
    heights = [block.height for block in blocks]
    ys = _place_vertically(layers, edges, heights, metrics.row_gap)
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
    """Dependencies between the members, by index, without duplicates.

    A dependency from or to an operation nested in a member counts for the
    member; dependencies leaving the level, or inside one member, are left
    out.
    """
    index = {member: i for i, member in enumerate(members)}

    def member_of(operation_id: OperationId) -> int | None:
        for candidate in (operation_id, *project.ancestors_of(operation_id)):
            if candidate in index:
                return index[candidate]
        return None

    edges: dict[tuple[int, int], None] = {}
    for dependency in project.dependencies:
        upstream = member_of(dependency.upstream)
        downstream = member_of(dependency.downstream)
        if upstream is not None and downstream is not None and upstream != downstream:
            edges[upstream, downstream] = None
    return list(edges)


def _acyclic(count: int, edges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Edges without those closing a cycle (back edges of a depth-first search).

    Cycles cannot come from the dependencies themselves, but crossed links
    between computed groups make one at the level of the groups.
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


def _order_layers(ranks: list[int], edges: list[tuple[int, int]]) -> list[list[int]]:
    """Items of each layer, top to bottom, with few crossings of the arrows.

    Arrows spanning several layers go through virtual items (indices after
    the real ones) in the layers they cross, so that they count in the
    ordering; the virtual items are left out of the result.
    """
    count = len(ranks)
    layer_count = max(ranks) + 1
    layers: list[list[int]] = [[] for _ in range(layer_count)]
    for node, rank in enumerate(ranks):
        layers[rank].append(node)
    links: list[tuple[int, int]] = []
    next_virtual = count
    for upstream, downstream in edges:
        previous = upstream
        for rank in range(ranks[upstream] + 1, ranks[downstream]):
            layers[rank].append(next_virtual)
            links.append((previous, next_virtual))
            previous = next_virtual
            next_virtual += 1
        links.append((previous, downstream))
    above: dict[int, list[int]] = {}
    below: dict[int, list[int]] = {}
    for upstream, downstream in links:
        below.setdefault(upstream, []).append(downstream)
        above.setdefault(downstream, []).append(upstream)
    best = [list(layer) for layer in layers]
    best_crossings = _crossings(best, below)
    for _ in range(ORDERING_SWEEPS):
        if best_crossings == 0:
            break
        for index in range(1, layer_count):
            _sort_by_barycenter(layers[index], layers[index - 1], above)
        for index in range(layer_count - 2, -1, -1):
            _sort_by_barycenter(layers[index], layers[index + 1], below)
        crossings = _crossings(layers, below)
        if crossings < best_crossings:
            best, best_crossings = [list(layer) for layer in layers], crossings
    return [[node for node in layer if node < count] for layer in best]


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
    edges: list[tuple[int, int]],
    heights: list[float],
    gap: float,
) -> list[float]:
    """Top edge of each item, keeping the order of the layers.

    The layers start centered on a common line. Each item is then pulled
    toward the mean height of its neighbours in the previous layers (down
    the layers) and the next ones (back up), without overlapping its
    neighbours in its own layer.
    """
    above: dict[int, list[int]] = {}
    below: dict[int, list[int]] = {}
    for upstream, downstream in edges:
        below.setdefault(upstream, []).append(downstream)
        above.setdefault(downstream, []).append(upstream)
    tops = [0.0] * len(heights)
    tallest = max(_stack_height(layer, heights, gap) for layer in layers)
    for layer in layers:
        y = (tallest - _stack_height(layer, heights, gap)) / 2
        for node in layer:
            tops[node] = y
            y += heights[node] + gap
    for _ in range(PLACEMENT_SWEEPS):
        for layer in layers[1:]:
            _pull_toward(layer, above, tops, heights, gap)
        for layer in reversed(layers[:-1]):
            _pull_toward(layer, below, tops, heights, gap)
    lowest = min(tops)
    return [top - lowest for top in tops]


def _stack_height(layer: list[int], heights: list[float], gap: float) -> float:
    return sum(heights[node] for node in layer) + gap * (len(layer) - 1)


def _pull_toward(
    layer: list[int],
    neighbours: dict[int, list[int]],
    tops: list[float],
    heights: list[float],
    gap: float,
) -> None:
    """Move the items of a layer toward the middle of their neighbours.

    The items are stacked in order, each at its wanted place or just below
    the previous one; then the layer is shifted as a whole so that, on
    average, the items are where they want to be.
    """

    def middle(node: int) -> float:
        return tops[node] + heights[node] / 2

    wanted: list[float] = []
    for node in layer:
        around = neighbours.get(node, [])
        if around:
            center = sum(middle(n) for n in around) / len(around)
            wanted.append(center - heights[node] / 2)
        else:
            wanted.append(tops[node])
    placed: list[float] = []
    for i, top in enumerate(wanted):
        if placed:
            top = max(top, placed[-1] + heights[layer[i - 1]] + gap)
        placed.append(top)
    shift = sum(w - p for w, p in zip(wanted, placed, strict=True)) / len(layer)
    for node, top in zip(layer, placed, strict=True):
        tops[node] = top + shift
