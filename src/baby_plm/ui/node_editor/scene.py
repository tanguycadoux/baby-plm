"""Scene mirroring the open document's operations and dependencies."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QKeyEvent, QKeySequence, QTransform
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QMenu,
    QWidget,
)

from baby_plm.app import (
    Document,
    can_group_operations,
    can_ungroup_operation,
    can_ungroup_operations,
    create_operation,
    group_operations,
    link_operations,
    link_refusal,
    move_operations,
    remove_elements,
    set_group_collapsed,
    set_operations_type,
    ungroup_operation,
    ungroup_operations,
)
from baby_plm.domain import (
    Dependency,
    OperationId,
    OperationTypeId,
    Position,
    Project,
)
from baby_plm.ui import strings
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.edge_item import DependencyEdge, LinkPreview
from baby_plm.ui.node_editor.frame_item import GroupFrame
from baby_plm.ui.node_editor.node_item import OperationNode
from baby_plm.ui.node_editor.operation_item import (
    LinkHighlight,
    LinkPort,
    OperationItem,
    PortSide,
)

SCENE_EXTENT = 20_000.0
GROUP_SHORTCUT = QKeySequence("Ctrl+G")
UNGROUP_SHORTCUT = QKeySequence("Ctrl+Shift+G")

EdgeKey = tuple[OperationId, OperationId]


def default_position(index: int) -> Position:
    """Grid position for an operation that was never placed."""
    row, column = divmod(index, style.GRID_COLUMNS)
    return Position(column * style.GRID_SPACING_X, row * style.GRID_SPACING_Y)


def representatives(project: Project) -> dict[OperationId, OperationId]:
    """Item showing each operation: itself, or its outermost collapsed ancestor."""
    shown: dict[OperationId, OperationId] = {}
    for operation_id in project.operations:
        collapsed = [
            a for a in project.ancestors_of(operation_id) if project.is_collapsed(a)
        ]
        shown[operation_id] = collapsed[-1] if collapsed else operation_id
    return shown


class NodeScene(QGraphicsScene):
    """Keeps one item per visible operation and one arrow per pair of items.

    An operation is shown as a node, an expanded group as a frame around
    the items of its children, and a collapsed group as a node hiding its
    content. A dependency whose end is hidden is drawn from or to the
    collapsed group that hides it.

    The scene never edits the project directly: creating, moving and
    deleting items push commands on the document's undo stack, and the
    scene updates itself when the document notifies a change.

    Double-clicking an operation's item emits ``operation_activated``
    with the operation's id, to open its details.
    """

    operation_activated = Signal(object)  # OperationId

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        half = SCENE_EXTENT / 2
        self.setSceneRect(-half, -half, SCENE_EXTENT, SCENE_EXTENT)
        self.setBackgroundBrush(style.SCENE_BACKGROUND)
        self._document: Document | None = None
        self._unsubscribe: Callable[[], None] = lambda: None
        self._items: dict[OperationId, OperationItem] = {}
        self._edges: dict[EdgeKey, DependencyEdge] = {}
        self._edge_keys: dict[Dependency, EdgeKey] = {}
        self._press_positions: dict[OperationId, QPointF] = {}
        self._link: LinkPreview | None = None
        self._link_target: OperationItem | None = None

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

    def item(self, operation_id: OperationId) -> OperationItem:
        """Item showing the operation (``KeyError`` if it is hidden)."""
        return self._items[operation_id]

    def node(self, operation_id: OperationId) -> OperationNode:
        item = self._items[operation_id]
        if not isinstance(item, OperationNode):
            raise KeyError(operation_id)
        return item

    def frame(self, operation_id: OperationId) -> GroupFrame:
        item = self._items[operation_id]
        if not isinstance(item, GroupFrame):
            raise KeyError(operation_id)
        return item

    def is_shown(self, operation_id: OperationId) -> bool:
        """Whether the operation has its own item (not hidden in a group)."""
        return operation_id in self._items

    def edge(self, dependency: Dependency) -> DependencyEdge:
        """Arrow standing for the dependency."""
        return self._edges[self._edge_keys[dependency]]

    def selected_dependencies(self) -> list[Dependency]:
        """Dependencies of the selected arrows, in project order.

        An arrow standing for several dependencies gives all of them.
        """
        if self._document is None:
            return []
        selected = {
            d
            for edge in self._edges.values()
            if edge.isSelected()
            for d in edge.dependencies
        }
        return [d for d in self._document.project.dependencies if d in selected]

    def has_selection(self) -> bool:
        """Whether operations or arrows are selected (something to delete)."""
        return bool(self.selected_operation_ids() or self.selected_dependencies())

    def selected_operation_ids(self) -> list[OperationId]:
        """Selected operations, in project order."""
        if self._document is None:
            return []
        return [
            operation_id
            for operation_id in self._document.project.operations
            if operation_id in self._items and self._items[operation_id].isSelected()
        ]

    def select_operations(self, operation_ids: list[OperationId]) -> None:
        """Select exactly the items showing these operations.

        An operation hidden in a collapsed group is shown by that group,
        which is selected in its place: the groups stay as they are.
        """
        if self._document is None:
            return
        shown = representatives(self._document.project)
        wanted = {shown[o] for o in operation_ids if o in shown}
        for operation_id, item in self._items.items():
            item.setSelected(operation_id in wanted)

    @property
    def node_count(self) -> int:
        return sum(isinstance(i, OperationNode) for i in self._items.values())

    @property
    def frame_count(self) -> int:
        return sum(isinstance(i, GroupFrame) for i in self._items.values())

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    # Synchronization

    def sync(self) -> None:
        """Update the items to match the project."""
        if self._document is None:
            return
        project = self._document.project
        shown = representatives(project)
        self._sync_items(project, [o for o, r in shown.items() if o == r])
        self._sync_edges(project, shown)
        if self._link is not None and self._link.owner.scene() is not self:
            self.cancel_link()

    def _sync_items(self, project: Project, visible: list[OperationId]) -> None:
        wanted = {o: self._is_frame(project, o) for o in visible}
        obsolete = [
            self._items.pop(operation_id)
            for operation_id, item in list(self._items.items())
            if wanted.get(operation_id) != isinstance(item, GroupFrame)
        ]
        for operation_id, is_frame in wanted.items():
            if operation_id not in self._items:
                operation = project.operations[operation_id]
                new: OperationItem = (
                    GroupFrame(operation) if is_frame else OperationNode(operation)
                )
                self._items[operation_id] = new
                self.addItem(new)
        for operation_id in visible:
            self._update_item(project, operation_id)
        for old in obsolete:  # their kept children were moved to their new parent
            _set_parent(old, None)
        for old in obsolete:
            self.removeItem(old)
        self._place_items(project)

    def _is_frame(self, project: Project, operation_id: OperationId) -> bool:
        return project.is_group(operation_id) and not project.is_collapsed(operation_id)

    def _update_item(self, project: Project, operation_id: OperationId) -> None:
        item = self._items[operation_id]
        item.set_operation(project.operations[operation_id])
        if isinstance(item, OperationNode):
            size = None
            if project.is_group(operation_id):
                size = len(project.descendants_of(operation_id))
            item.set_group_size(size)
        parent_id = project.parent_of(operation_id)
        parent = self._items[parent_id] if parent_id is not None else None
        if item.parentItem() is not parent:
            _set_parent(item, parent)

    def _place_items(self, project: Project) -> None:
        """Put frames at the origin, nodes at their positions, then fit frames."""
        frames = [i for i in self._items.values() if isinstance(i, GroupFrame)]
        for frame in frames:
            frame.setPos(0, 0)
        for index, operation_id in enumerate(project.operations):
            item = self._items.get(operation_id)
            if isinstance(item, OperationNode):
                # Frames are at the origin: item and scene coordinates agree.
                position = _position(project, operation_id, index)
                item.setPos(position.x, position.y)
        frames.sort(key=lambda f: -len(project.ancestors_of(f.operation_id)))
        for frame in frames:  # innermost first
            frame.update_geometry()

    def _sync_edges(
        self, project: Project, shown: dict[OperationId, OperationId]
    ) -> None:
        wanted: dict[EdgeKey, list[Dependency]] = {}
        self._edge_keys = {}
        for dependency in project.dependencies:
            key = (shown[dependency.upstream], shown[dependency.downstream])
            if key[0] != key[1]:
                wanted.setdefault(key, []).append(dependency)
                self._edge_keys[dependency] = key
        for key, edge in list(self._edges.items()):
            if (
                key not in wanted
                or edge.source is not self._items.get(key[0])
                or edge.target is not self._items.get(key[1])
            ):
                del self._edges[key]
                edge.detach()
                self.removeItem(edge)
        for key, dependencies in wanted.items():
            existing = self._edges.get(key)
            if existing is not None:
                existing.dependencies = tuple(dependencies)
                continue
            edge = DependencyEdge(
                tuple(dependencies), self._items[key[0]], self._items[key[1]]
            )
            self._edges[key] = edge
            self.addItem(edge)

    def _clear(self) -> None:
        self.cancel_link()
        self._items.clear()  # first: clearing the scene signals a selection change
        self._edges.clear()
        self._edge_keys.clear()
        self._press_positions.clear()
        self.clear()

    # Moves

    @override
    def mousePressEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._link is not None:  # another button pressed while linking
            event.accept()
            return
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.scenePos()
            port = self._port_at(position)
            if port is not None:
                self.begin_link(port.owner.operation_id, port.side, position)
                event.accept()
                return
            toggled = self._toggle_at(position)
            if toggled is not None:
                self.toggle_collapsed(toggled)
                event.accept()
                return
        super().mousePressEvent(event)
        self.begin_moves()

    @override
    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._link is not None:
            self.drag_link(event.scenePos())
            event.accept()
            return
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._link is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self.end_link(event.scenePos())
            event.accept()
            return
        super().mouseReleaseEvent(event)
        self.commit_moves()

    def begin_moves(self) -> None:
        """Remember item positions, to detect which items the user moves."""
        self._press_positions = {i: n.scenePos() for i, n in self._items.items()}

    def commit_moves(self) -> None:
        """Record the items moved since the last mouse press as one command.

        Moving a frame moves its content and the group's own position;
        moving a collapsed group moves its hidden content along.
        """
        pressed, self._press_positions = self._press_positions, {}
        if self._document is None:
            return
        project = self._document.project
        moves: dict[OperationId, Position] = {}
        for operation_id, item in self._items.items():
            start = pressed.get(operation_id)
            if start is None or item.scenePos() == start:
                continue
            delta = item.scenePos() - start
            moved = [operation_id]
            if isinstance(item, OperationNode):
                moved += project.descendants_of(operation_id)
            for moved_id in moved:
                moves[moved_id] = _shifted(self._position_of(moved_id), delta)
        if moves:
            move_operations(self._document.undo_stack, moves)

    def _position_of(self, operation_id: OperationId) -> Position:
        assert self._document is not None
        project = self._document.project
        index = list(project.operations).index(operation_id)
        return _position(project, operation_id, index)

    # Links

    @property
    def is_linking(self) -> bool:
        """Whether a dependency is being dragged from a port."""
        return self._link is not None

    @property
    def link_preview(self) -> LinkPreview | None:
        """Arrow following the mouse while a dependency is dragged."""
        return self._link

    def begin_link(
        self, operation_id: OperationId, side: PortSide, position: QPointF
    ) -> None:
        """Start dragging a dependency from one of the operation's ports.

        From the output port, the item dropped on becomes the successor;
        from the input port, it becomes the predecessor.
        """
        self.cancel_link()
        item = self._items.get(operation_id)
        if item is None:
            return
        self._link = LinkPreview(item.port(side))
        self.addItem(self._link)
        for shown in self._items.values():
            shown.set_linking(True)
        self.drag_link(position)

    def drag_link(self, position: QPointF) -> None:
        """Move the dragged arrow to ``position`` and outline the target under it.

        The target is green if the dependency is allowed, and the arrow
        then snaps to its port; it is red otherwise, with the reason next
        to the mouse. The dragged item itself stays as it is.
        """
        if self._link is None or self._document is None:
            return
        target = self._link_target_at(position)
        if target is None:
            self._set_link_target(None, valid=False)
            self._link.set_state(None, "")
            self._link.follow(position, position)
            return
        upstream, downstream = self._link_ends(target)
        refusal = link_refusal(self._document.project, upstream, downstream)
        self._set_link_target(target, valid=refusal is None)
        if refusal is None:
            self._link.set_state(True, "")
            opposite = (
                PortSide.INPUT
                if self._link.port.side is PortSide.OUTPUT
                else PortSide.OUTPUT
            )
            self._link.follow(target.port(opposite).scenePos(), position)
        else:
            self._link.set_state(False, strings.link_refusal(refusal))
            self._link.follow(position, position)

    def end_link(self, position: QPointF) -> Dependency | None:
        """Drop the dragged arrow at ``position``: link to the target if allowed.

        Return the dependency added (one history entry), if any. A drop on
        empty space or on an invalid target adds nothing.
        """
        if self._link is None or self._document is None:
            return None
        target = self._link_target_at(position)
        ends = None if target is None else self._link_ends(target)
        self.cancel_link()
        if ends is None or link_refusal(self._document.project, *ends) is not None:
            return None
        return link_operations(self._document.undo_stack, *ends)

    def _link_target_at(self, position: QPointF) -> OperationItem | None:
        """Item under ``position`` that the dragged link would join, if any."""
        assert self._link is not None
        target = self._item_at(position)
        if target is None or target is self._link.owner:
            return None
        return target

    def _link_ends(self, target: OperationItem) -> tuple[OperationId, OperationId]:
        """(upstream, downstream) of the dragged link dropped on ``target``."""
        assert self._link is not None
        dragged = self._link.owner.operation_id
        if self._link.port.side is PortSide.OUTPUT:
            return dragged, target.operation_id
        return target.operation_id, dragged

    def cancel_link(self) -> None:
        """Stop dragging a dependency, without adding it."""
        self._set_link_target(None, valid=False)
        if self._link is not None:
            for shown in self._items.values():
                shown.set_linking(False)
        link, self._link = self._link, None
        if link is not None and link.scene() is self:
            self.removeItem(link)

    def _set_link_target(self, target: OperationItem | None, valid: bool) -> None:
        """Outline the target, and fill the port the dragged link would join."""
        if self._link_target is not None and self._link_target is not target:
            self._link_target.set_highlight(None)
            self._link_target.input_port.set_emphasized(False)
            self._link_target.output_port.set_emphasized(False)
        self._link_target = target
        if target is not None and self._link is not None:
            side = self._link.port.side
            opposite = PortSide.INPUT if side is PortSide.OUTPUT else PortSide.OUTPUT
            target.port(opposite).set_emphasized(valid)
            target.set_highlight(
                LinkHighlight.VALID if valid else LinkHighlight.INVALID
            )

    @override
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._link is not None and event.key() == Qt.Key.Key_Escape:
            self.cancel_link()
            event.accept()
            return
        super().keyPressEvent(event)

    # Groups

    def toggle_collapsed(self, group_id: OperationId) -> None:
        """Collapse an expanded group where its frame is, or expand it."""
        if self._document is None or not self._document.project.is_group(group_id):
            return
        item = self._items.get(group_id)
        selected = item is not None and item.isSelected()
        stack = self._document.undo_stack
        if isinstance(item, GroupFrame):
            corner = item.scene_rect().topLeft()
            set_group_collapsed(stack, group_id, True, Position(corner.x(), corner.y()))
        else:
            set_group_collapsed(stack, group_id, False)
        if selected and group_id in self._items:
            self._items[group_id].setSelected(True)

    def can_group_selection(self) -> bool:
        selection = self.selected_operation_ids()
        return self._document is not None and can_group_operations(
            self._document.project, selection
        )

    def group_selection(self) -> None:
        """Group the selected operations and select the new group."""
        if self._document is None or not self.can_group_selection():
            return
        group = group_operations(
            self._document.undo_stack, self.selected_operation_ids()
        )
        self.clearSelection()
        self._items[group.id].setSelected(True)

    def can_ungroup_selection(self) -> bool:
        selection = self.selected_operation_ids()
        return self._document is not None and can_ungroup_operations(
            self._document.project, selection
        )

    def ungroup_selection(self) -> None:
        """Take the selected operations out of their group, one level up.

        They keep their place on screen and stay selected; the group's
        frame shrinks around its remaining children.
        """
        if self._document is None or not self.can_ungroup_selection():
            return
        ungroup_operations(self._document.undo_stack, self.selected_operation_ids())

    def can_dissolve_group(self, group_id: OperationId) -> bool:
        return self._document is not None and can_ungroup_operation(
            self._document.project, group_id
        )

    def dissolve_group(self, group_id: OperationId) -> None:
        """Remove the group, lift its children one level and select them."""
        if self._document is None or not self.can_dissolve_group(group_id):
            return
        children = self._document.project.children_of(group_id)
        ungroup_operation(self._document.undo_stack, group_id)
        self.clearSelection()
        for child in children:
            self._items[child].setSelected(True)

    # Operation type

    def set_selection_type(self, type_id: OperationTypeId) -> None:
        """Give the type to the selected operations, as one history entry."""
        if self._document is not None:
            set_operations_type(
                self._document.undo_stack, self.selected_operation_ids(), type_id
            )

    def add_type_menu(self, menu: QMenu) -> QMenu:
        """Add the « Type » submenu setting the type of the selection."""
        type_menu = menu.addMenu(strings.MENU_OPERATION_TYPE)
        if self._document is None:
            return type_menu
        project = self._document.project
        selected = {
            project.operations[o].type_id for o in self.selected_operation_ids()
        }
        for operation_type in project.operation_types.values():
            action = type_menu.addAction(
                strings.type_entry(operation_type.name, operation_type.prefix)
            )
            action.setCheckable(True)
            action.setChecked(selected == {operation_type.id})
            type_id = operation_type.id
            action.triggered.connect(
                lambda _=False, t=type_id: self.set_selection_type(t)
            )
        return type_menu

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
        self._items[operation.id].setSelected(True)
        return operation.id

    def delete_selection(self) -> None:
        """Remove the selected operations and arrows, as one history entry.

        Removing an operation removes its dependencies; removing an arrow
        removes every dependency it stands for.
        """
        if self._document is not None:
            remove_elements(
                self._document.undo_stack,
                self.selected_operation_ids(),
                self.selected_dependencies(),
            )

    @override
    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.scenePos()
            if self._is_background(position):
                self.create_operation_at(position)
                event.accept()
                return
            item = self._item_at(position)
            if item is not None and not item.toggle_contains(
                item.mapFromScene(position)
            ):
                super().mouseDoubleClickEvent(event)
                self.operation_activated.emit(item.operation_id)
                return
        super().mouseDoubleClickEvent(event)

    @override
    def contextMenuEvent(self, event: QGraphicsSceneContextMenuEvent) -> None:
        if self._link is not None:
            event.accept()
            return
        position = event.scenePos()
        edge = self._edge_at(position)
        item = self._item_at(position) if edge is None else None
        menu = QMenu()
        if edge is not None:
            if not edge.isSelected():
                self.clearSelection()
                edge.select()
            delete = menu.addAction(strings.ACTION_DELETE)
            delete.triggered.connect(self.delete_selection)
        elif item is None:
            create = menu.addAction(strings.ACTION_NEW_OPERATION)
            create.triggered.connect(lambda: self.create_operation_at(position))
        else:
            if not item.isSelected():
                self.clearSelection()
                item.setSelected(True)
            self._add_item_actions(menu, item)
        menu.exec(event.screenPos())
        event.accept()

    def _add_item_actions(self, menu: QMenu, item: OperationItem) -> None:
        group = menu.addAction(strings.ACTION_GROUP)
        group.setShortcut(GROUP_SHORTCUT)
        group.setEnabled(self.can_group_selection())
        group.triggered.connect(self.group_selection)
        ungroup = menu.addAction(strings.ACTION_UNGROUP)
        ungroup.setShortcut(UNGROUP_SHORTCUT)
        ungroup.setEnabled(self.can_ungroup_selection())
        ungroup.triggered.connect(self.ungroup_selection)
        self.add_type_menu(menu)
        group_id = item.operation_id
        if self._document is not None and self._document.project.is_group(group_id):
            text = (
                strings.ACTION_COLLAPSE
                if isinstance(item, GroupFrame)
                else strings.ACTION_EXPAND
            )
            toggle = menu.addAction(text)
            toggle.triggered.connect(lambda: self.toggle_collapsed(group_id))
            dissolve = menu.addAction(strings.ACTION_DISSOLVE)
            dissolve.triggered.connect(lambda: self.dissolve_group(group_id))
        menu.addSeparator()
        delete = menu.addAction(strings.ACTION_DELETE)
        delete.triggered.connect(self.delete_selection)

    def _item_at(self, position: QPointF) -> OperationItem | None:
        """Topmost operation item at ``position`` (a port stands for its item)."""
        for item in self.items(position):
            if isinstance(item, LinkPort):
                return item.owner
            if isinstance(item, OperationItem):
                return item
        return None

    def _port_at(self, position: QPointF) -> LinkPort | None:
        """Port at ``position``, unless an operation item covers it.

        Arrows are ignored: they start right at the ports.
        """
        for item in self.items(position):
            if isinstance(item, LinkPort):
                return item
            if isinstance(item, OperationItem):
                return None
        return None

    def _edge_at(self, position: QPointF) -> DependencyEdge | None:
        """Arrow at ``position``, unless an operation item or a port covers it."""
        for item in self.items(position):
            if isinstance(item, DependencyEdge):
                return item
            if isinstance(item, OperationItem | LinkPort):
                return None
        return None

    def _toggle_at(self, position: QPointF) -> OperationId | None:
        """Group whose collapse/expand button is at ``position``."""
        item = self._item_at(position)
        if item is not None and item.toggle_contains(item.mapFromScene(position)):
            return item.operation_id
        return None

    def _is_background(self, position: QPointF) -> bool:
        return self.itemAt(position, QTransform()) is None


def _position(project: Project, operation_id: OperationId, index: int) -> Position:
    """Stored position of the operation, or its place on the default grid."""
    return project.positions.get(operation_id) or default_position(index)


def _set_parent(item: QGraphicsItem, parent: QGraphicsItem | None) -> None:
    """Reparent ``item``, None making it a top-level item."""
    item.setParentItem(parent)  # type: ignore[arg-type]  # the stubs forbid None


def _shifted(position: Position, delta: QPointF) -> Position:
    return Position(position.x + delta.x(), position.y + delta.y())
