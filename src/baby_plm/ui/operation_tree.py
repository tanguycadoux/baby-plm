"""Side panel listing every operation, groups showing their content."""

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QAbstractItemView, QDockWidget, QTreeWidget, QWidget
from PySide6.QtWidgets import QTreeWidgetItem as TreeItem
from shiboken6 import isValid

from baby_plm.app import Document, OperationTreeNode, operation_tree
from baby_plm.domain import OperationId
from baby_plm.ui import strings
from baby_plm.ui.node_editor import NodeScene

TYPE_COLUMN = 0
LABEL_COLUMN = 1


class OperationTreeDock(QDockWidget):
    """Tree of the operations, its selection following the node editor's.

    The tree is rebuilt after every change of the document (undo and redo
    included), keeping the expanded rows, the selection and the scroll
    position. Expanding a row is view state only: it does not collapse or
    expand the group in the node editor.

    Selecting rows selects the matching items of the node editor; an
    operation hidden in a collapsed group selects that group there. The
    other way round, the rows follow the node editor's selection.

    ``operations_selected`` gives the operations of the rows the user
    selects (not those following the node editor), hidden ones included.
    """

    operations_selected = Signal(list)  # list[OperationId]

    def __init__(self, scene: NodeScene, parent: QWidget | None = None) -> None:
        super().__init__(strings.OPERATION_TREE_TITLE, parent)
        self.setObjectName("operation_tree")
        self._scene = scene
        self._document: Document | None = None
        self._unsubscribe: Callable[[], None] = lambda: None
        self._items: dict[OperationId, TreeItem] = {}
        self._updating = False  # guards against selection feedback loops
        self.tree = QTreeWidget(self)
        self.tree.setHeaderLabels(list(strings.OPERATION_TREE_HEADERS))
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.itemSelectionChanged.connect(self._select_in_scene)
        self.setWidget(self.tree)
        scene.selectionChanged.connect(self._follow_scene)

    def set_document(self, document: Document) -> None:
        """Show ``document`` and follow its changes."""
        self._unsubscribe()
        self._document = document
        self._items.clear()
        self.tree.clear()
        self._unsubscribe = document.subscribe(self.sync)
        self.sync()

    def detach(self) -> None:
        """Stop following the document."""
        self._unsubscribe()
        self._unsubscribe = lambda: None

    def item(self, operation_id: OperationId) -> TreeItem:
        """Row of the operation."""
        return self._items[operation_id]

    def selected_operation_ids(self) -> list[OperationId]:
        """Selected operations, in list order."""
        return [o for o, item in self._items.items() if item.isSelected()]

    def select_operations(self, operation_ids: list[OperationId]) -> None:
        """Select exactly the rows of these operations."""
        wanted = set(operation_ids)
        for operation_id, item in self._items.items():
            item.setSelected(operation_id in wanted)

    # Synchronization

    def sync(self) -> None:
        """Rebuild the rows to match the project."""
        if self._document is None:
            return
        folded = {o for o, i in self._items.items() if not i.isExpanded()}
        selected = self.selected_operation_ids()
        scroll = self.tree.verticalScrollBar().value()
        self._updating = True
        try:
            self._items.clear()
            self.tree.clear()
            for node in operation_tree(self._document.project):
                self.tree.addTopLevelItem(self._new_item(node))
            for operation_id, item in self._items.items():
                item.setExpanded(operation_id not in folded)
            self.select_operations(selected)
        finally:
            self._updating = False
        self.tree.resizeColumnToContents(TYPE_COLUMN)
        self.tree.verticalScrollBar().setValue(scroll)

    def _new_item(self, node: OperationTreeNode) -> TreeItem:
        item = TreeItem()
        item.setText(TYPE_COLUMN, node.type_prefix)
        item.setText(LABEL_COLUMN, node.label)
        self._items[node.id] = item
        item.addChildren([self._new_item(child) for child in node.children])
        return item

    def _select_in_scene(self) -> None:
        if self._updating:
            return
        selection = self.selected_operation_ids()
        self._updating = True
        try:
            self._scene.select_operations(selection)
        finally:
            self._updating = False
        self.operations_selected.emit(selection)  # after the node editor's

    def _follow_scene(self) -> None:
        if self._updating or not isValid(self._scene):
            return  # the scene also signals while it is being destroyed
        self._updating = True
        try:
            self.select_operations(self._scene.selected_operation_ids())
        finally:
            self._updating = False
