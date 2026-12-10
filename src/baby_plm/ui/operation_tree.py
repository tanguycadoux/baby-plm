"""Side panel listing every operation, groups showing their content."""

from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDockWidget,
    QMenu,
    QTreeWidget,
    QWidget,
)
from PySide6.QtWidgets import QTreeWidgetItem as TreeItem
from shiboken6 import isValid

from baby_plm.app import Document, OperationTreeNode, operation_tree
from baby_plm.domain import OperationId
from baby_plm.ui import strings
from baby_plm.ui.node_editor import NodeScene
from baby_plm.ui.node_editor.scene import (
    COPY_SHORTCUT,
    CUT_SHORTCUT,
    DUPLICATE_SHORTCUT,
    GROUP_SHORTCUT,
    PASTE_SHORTCUT,
    UNGROUP_SHORTCUT,
)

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

    The context menu of a row and the editing shortcuts (delete, clipboard,
    group, ungroup) act through the node editor on the selected rows, an
    operation hidden in a collapsed group included.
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
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_context_menu)
        self._add_shortcuts()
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

    # Actions

    def fill_context_menu(self, menu: QMenu, operation_id: OperationId) -> None:
        """Fill ``menu`` for the row of ``operation_id``, selecting it if needed.

        A row outside the selection is selected alone, as in the node editor.
        """
        if not self._items[operation_id].isSelected():
            self.select_operations([operation_id])
        self._scene.fill_operation_menu(
            menu, operation_id, self.selected_operation_ids()
        )

    def operation_at(self, position: QPoint) -> OperationId | None:
        """Operation of the row at ``position``, in the list's viewport."""
        item = self.tree.itemAt(position)
        return next((o for o, i in self._items.items() if i is item), None)

    def _show_context_menu(self, position: QPoint) -> None:
        operation_id = self.operation_at(position)
        if operation_id is None:
            return
        menu = QMenu(self)
        self.fill_context_menu(menu, operation_id)
        menu.exec(self.tree.viewport().mapToGlobal(position))

    def _add_shortcuts(self) -> None:
        scene = self._scene
        shortcuts: list[
            tuple[QKeySequence | QKeySequence.StandardKey, Callable[..., object]]
        ] = [
            (QKeySequence.StandardKey.Delete, scene.delete),
            (CUT_SHORTCUT, scene.cut),
            (COPY_SHORTCUT, scene.copy),
            (PASTE_SHORTCUT, scene.paste_next_to),
            (DUPLICATE_SHORTCUT, scene.duplicate),
            (GROUP_SHORTCUT, scene.group),
            (UNGROUP_SHORTCUT, scene.ungroup),
        ]
        for shortcut, act in shortcuts:
            action = QAction(self.tree)
            action.setShortcut(shortcut)
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            action.triggered.connect(
                lambda _=False, a=act: a(self.selected_operation_ids())
            )
            self.tree.addAction(action)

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
