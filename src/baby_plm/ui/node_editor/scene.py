"""Scene mirroring the open document's operations and dependencies."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QGraphicsScene, QGraphicsSceneMouseEvent, QWidget

from baby_plm.app import Document, MoveOperation
from baby_plm.domain import Dependency, OperationId, Position
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.edge_item import DependencyEdge
from baby_plm.ui.node_editor.node_item import OperationNode

SCENE_EXTENT = 20_000.0
MOVE_SEVERAL_TEXT = "Déplacer les opérations"


def default_position(index: int) -> Position:
    """Grid position for an operation that was never placed."""
    row, column = divmod(index, style.GRID_COLUMNS)
    return Position(column * style.GRID_SPACING_X, row * style.GRID_SPACING_Y)


class NodeScene(QGraphicsScene):
    """Keeps one node per operation and one arrow per dependency.

    The scene never edits the project directly: moving nodes pushes
    ``MoveOperation`` commands on the document's undo stack, and the scene
    updates itself when the document notifies a change.
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        half = SCENE_EXTENT / 2
        self.setSceneRect(-half, -half, SCENE_EXTENT, SCENE_EXTENT)
        self.setBackgroundBrush(style.SCENE_BACKGROUND)
        self._document: Document | None = None
        self._unsubscribe: Callable[[], None] = lambda: None
        self._nodes: dict[OperationId, OperationNode] = {}
        self._edges: dict[Dependency, DependencyEdge] = {}
        self._press_positions: dict[OperationId, QPointF] = {}

    def set_document(self, document: Document) -> None:
        """Show ``document`` and follow its changes."""
        self._unsubscribe()
        self._clear()
        self._document = document
        self._unsubscribe = document.subscribe(self.sync)
        self.sync()

    def detach(self) -> None:
        """Stop following the document."""
        self._unsubscribe()
        self._unsubscribe = lambda: None

    def node(self, operation_id: OperationId) -> OperationNode:
        return self._nodes[operation_id]

    def edge(self, dependency: Dependency) -> DependencyEdge:
        return self._edges[dependency]

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    # Synchronization

    def sync(self) -> None:
        """Update the items to match the project."""
        if self._document is None:
            return
        self._sync_nodes()
        self._sync_edges()

    def _sync_nodes(self) -> None:
        assert self._document is not None
        project = self._document.project
        for operation_id in self._nodes.keys() - project.operations.keys():
            self.removeItem(self._nodes.pop(operation_id))
        for index, operation in enumerate(project.operations.values()):
            node = self._nodes.get(operation.id)
            if node is None:
                node = self._nodes[operation.id] = OperationNode(operation)
                self.addItem(node)
            node.set_operation(operation)
            position = project.positions.get(operation.id) or default_position(index)
            node.setPos(position.x, position.y)

    def _sync_edges(self) -> None:
        assert self._document is not None
        dependencies = set(self._document.project.dependencies)
        for dependency in self._edges.keys() - dependencies:
            edge = self._edges.pop(dependency)
            edge.detach()
            self.removeItem(edge)
        for dependency in dependencies - self._edges.keys():
            edge = DependencyEdge(
                dependency,
                self._nodes[dependency.upstream],
                self._nodes[dependency.downstream],
            )
            self._edges[dependency] = edge
            self.addItem(edge)

    def _clear(self) -> None:
        self.clear()
        self._nodes.clear()
        self._edges.clear()
        self._press_positions.clear()

    # Moves

    @override
    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mousePressEvent(event)
        self.begin_moves()

    @override
    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        super().mouseReleaseEvent(event)
        self.commit_moves()

    def begin_moves(self) -> None:
        """Remember node positions, to detect which nodes the user moves."""
        self._press_positions = {i: n.pos() for i, n in self._nodes.items()}

    def commit_moves(self) -> None:
        """Record the nodes moved since the last mouse press as one command."""
        moves = [
            MoveOperation(operation_id, Position(node.pos().x(), node.pos().y()))
            for operation_id, node in self._nodes.items()
            if operation_id in self._press_positions
            and node.pos() != self._press_positions[operation_id]
        ]
        self._press_positions = {}
        if self._document is None or not moves:
            return
        stack = self._document.undo_stack
        if len(moves) == 1:
            stack.push(moves[0])
            return
        with stack.macro(MOVE_SEVERAL_TEXT):
            for move in moves:
                stack.push(move)
