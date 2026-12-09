"""Scene mirroring the open document's operations and dependencies."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QTransform
from PySide6.QtWidgets import (
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QMenu,
    QWidget,
)

from baby_plm.app import Document, create_operation, move_operations, remove_operations
from baby_plm.domain import Dependency, OperationId, Position
from baby_plm.ui import strings
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.edge_item import DependencyEdge
from baby_plm.ui.node_editor.node_item import OperationNode

SCENE_EXTENT = 20_000.0


def default_position(index: int) -> Position:
    """Grid position for an operation that was never placed."""
    row, column = divmod(index, style.GRID_COLUMNS)
    return Position(column * style.GRID_SPACING_X, row * style.GRID_SPACING_Y)


class NodeScene(QGraphicsScene):
    """Keeps one node per operation and one arrow per dependency.

    The scene never edits the project directly: creating, moving and
    deleting nodes push commands on the document's undo stack, and the
    scene updates itself when the document notifies a change.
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

    def selected_operation_ids(self) -> list[OperationId]:
        """Selected operations, in project order."""
        return [i for i, node in self._nodes.items() if node.isSelected()]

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
        moves = {
            operation_id: Position(node.pos().x(), node.pos().y())
            for operation_id, node in self._nodes.items()
            if operation_id in self._press_positions
            and node.pos() != self._press_positions[operation_id]
        }
        self._press_positions = {}
        if self._document is not None and moves:
            move_operations(self._document.undo_stack, moves)

    # Creation and deletion

    def create_operation_at(self, center: QPointF) -> OperationId | None:
        """Add an operation centered on ``center`` and select it."""
        if self._document is None:
            return None
        top_left = Position(
            center.x() - style.NODE_WIDTH / 2, center.y() - style.NODE_HEIGHT / 2
        )
        operation = create_operation(
            self._document.undo_stack, strings.NEW_OPERATION_LABEL, top_left
        )
        self.clearSelection()
        self._nodes[operation.id].setSelected(True)
        return operation.id

    def delete_selection(self) -> None:
        """Remove the selected operations, with their dependencies."""
        if self._document is not None:
            remove_operations(self._document.undo_stack, self.selected_operation_ids())

    @override
    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._is_background(
            event.scenePos()
        ):
            self.create_operation_at(event.scenePos())
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    @override
    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        position = event.scenePos()
        node = self._node_at(position)
        menu = QMenu()
        if node is None:
            create = menu.addAction(strings.ACTION_NEW_OPERATION)
            create.triggered.connect(lambda: self.create_operation_at(position))
        else:
            if not node.isSelected():
                self.clearSelection()
                node.setSelected(True)
            delete = menu.addAction(strings.ACTION_DELETE)
            delete.triggered.connect(self.delete_selection)
        menu.exec(event.screenPos())
        event.accept()

    def _node_at(self, position: QPointF) -> OperationNode | None:
        for item in self.items(position):
            if isinstance(item, OperationNode):
                return item
        return None

    def _is_background(self, position: QPointF) -> bool:
        return self.itemAt(position, QTransform()) is None
