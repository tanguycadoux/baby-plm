"""Scene mirroring the open document's operations and dependencies."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from PySide6.QtCore import QByteArray, QEvent, QMimeData, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import (
    QGuiApplication,
    QKeyEvent,
    QKeySequence,
    QPixmap,
    QTransform,
)
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsScene,
    QGraphicsSceneContextMenuEvent,
    QGraphicsSceneMouseEvent,
    QGraphicsSimpleTextItem,
    QMenu,
    QWidget,
)

from baby_plm.app import (
    AddToGroupRefusal,
    Alignment,
    Box,
    Distribution,
    Document,
    GroupingRefusal,
    LayoutMetrics,
    Offset,
    add_to_group,
    add_to_group_refusal,
    alignment_offsets,
    arrange_operations,
    automatic_layout,
    can_group_operations,
    can_make_group,
    can_ungroup_operation,
    can_ungroup_operations,
    copy_operations,
    cover_image,
    create_operation,
    cut_operations,
    decode_clipboard,
    distribution_offsets,
    duplicate_operations,
    encode_clipboard,
    group_operations,
    group_port_links,
    group_refusal,
    groups_to_link_instead,
    insert_operation,
    link_operations,
    link_refusal,
    make_group,
    move_operations,
    organize,
    outermost_operations,
    paste_operations,
    remove_elements,
    set_group_collapsed,
    set_layout_mode,
    set_main_link,
    set_operations_type,
    ungroup_operation,
    ungroup_operations,
    ungroup_refusal,
    validation_warnings,
)
from baby_plm.domain import (
    Dependency,
    ImageRef,
    LayoutMode,
    OperationId,
    OperationTypeId,
    Position,
    Project,
)
from baby_plm.persistence import ProjectFileError
from baby_plm.ui import strings
from baby_plm.ui.node_editor import style
from baby_plm.ui.node_editor.edge_item import (
    AttachedArrow,
    DependencyEdge,
    LinkPreview,
    PortLink,
)
from baby_plm.ui.node_editor.frame_item import GroupFrame
from baby_plm.ui.node_editor.node_item import OperationNode
from baby_plm.ui.node_editor.operation_item import (
    LinkHighlight,
    LinkPort,
    OperationItem,
    PortSide,
)

SCENE_EXTENT = 20_000.0
COVER_PIXMAP_SIZE = 192
"""Side of the box the cover images are scaled to, for a sharp zoomed-in view."""
GROUP_SHORTCUT = QKeySequence("Ctrl+G")
UNGROUP_SHORTCUT = QKeySequence("Ctrl+Shift+G")
# Standard keys: a key sequence built from one needs a running application.
CUT_SHORTCUT = QKeySequence.StandardKey.Cut
COPY_SHORTCUT = QKeySequence.StandardKey.Copy
PASTE_SHORTCUT = QKeySequence.StandardKey.Paste
DUPLICATE_SHORTCUT = QKeySequence("Ctrl+D")
MIN_ALIGNED = 2
MIN_DISTRIBUTED = 3
CLIPBOARD_MIME_TYPE = "application/x-baby-plm-operations"
"""Clipboard format of copied operations: the content of a project file."""

LAYOUT_METRICS = LayoutMetrics(
    node_width=style.NODE_WIDTH,
    node_height=style.NODE_HEIGHT,
    frame_padding=style.FRAME_PADDING,
    frame_title_height=style.FRAME_TITLE_HEIGHT,
    column_gap=style.LAYOUT_COLUMN_GAP,
    row_gap=style.LAYOUT_ROW_GAP,
)
"""Sizes of the items, for the automatic layout."""

PortLinkKey = tuple[OperationId, OperationId, PortSide]
"""Group, child and port of a link deduced inside an expanded group."""


def default_position(index: int) -> Position:
    """Grid position for an operation that was never placed."""
    row, column = divmod(index, style.GRID_COLUMNS)
    return Position(column * style.GRID_SPACING_X, row * style.GRID_SPACING_Y)


@dataclass(frozen=True, slots=True)
class ItemOutline:
    """Place of an item in the scene: a node, or the frame of an expanded group."""

    rect: QRectF
    frame: bool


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

    Dragging selected items over a group (expanded frame or collapsed
    node) or another operation outlines it, green if they can enter it,
    red otherwise with the reason next to the mouse; releasing them there
    adds them to it (an operation without children becomes a group).

    Items showing operations concerned by a validation warning are
    outlined in orange, with the warnings in their tooltip.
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
        self._covers: dict[ImageRef, QPixmap] = {}
        self._edges: dict[Dependency, DependencyEdge] = {}
        self._port_links: dict[PortLinkKey, PortLink] = {}
        self._placed: dict[OperationId, QPointF] = {}
        """Scene position of each item as last placed from the project."""
        self._link: LinkPreview | None = None
        self._link_target: OperationItem | None = None
        self._grabbed: OperationItem | None = None
        self._drop_target: OperationItem | None = None
        self._drop_group: OperationId | None = None
        self._drop_label: QGraphicsSimpleTextItem | None = None
        self._automatic: dict[OperationId, Position] = {}
        """Positions computed in automatic layout (empty in manual layout)."""

    def set_document(self, document: Document) -> None:
        """Show ``document`` and follow its changes."""
        self._unsubscribe()
        self._clear()
        self._covers.clear()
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

    def operation_items(self) -> dict[OperationId, OperationItem]:
        """Item of every shown operation: nodes and frames."""
        return dict(self._items)

    def links(self) -> list[AttachedArrow]:
        """Every arrow drawn: dependency edges and links to group ports."""
        return [*self._edges.values(), *self._port_links.values()]

    def edge(self, dependency: Dependency) -> DependencyEdge:
        """Arrow standing for the dependency."""
        return self._edges[dependency]

    def selected_dependencies(self) -> list[Dependency]:
        """Dependencies of the selected arrows, in project order."""
        if self._document is None:
            return []
        selected = {d for d, edge in self._edges.items() if edge.isSelected()}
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

    def _or_selection(
        self, operation_ids: list[OperationId] | None
    ) -> list[OperationId]:
        """The operations if given, else the selected ones."""
        if operation_ids is None:
            return self.selected_operation_ids()
        return operation_ids

    def selection_rect(self) -> QRectF:
        """Scene rectangle around the selected operations (empty if none)."""
        rect = QRectF()
        for operation_id in self.selected_operation_ids():
            rect = rect.united(self._items[operation_id].sceneBoundingRect())
        return rect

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
        self._sync_warnings(project, shown)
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

    def _sync_warnings(
        self, project: Project, shown: dict[OperationId, OperationId]
    ) -> None:
        """Outline the items showing operations concerned by a warning.

        A collapsed group carries the warnings of the operations it hides;
        an expanded group's frame only its own.
        """
        texts: dict[OperationId, list[str]] = {o: [] for o in self._items}
        for warning in validation_warnings(project):
            text = strings.warning_text(warning)
            for operation_id in warning.operation_ids:
                item_texts = texts[shown[operation_id]]
                if text not in item_texts:
                    item_texts.append(text)
        for operation_id, item in self._items.items():
            item.set_warnings(tuple(texts[operation_id]))

    def _cover_pixmap(
        self, project: Project, operation_id: OperationId
    ) -> QPixmap | None:
        """Picture of the operation's cover image (see ``cover_image``)."""
        ref = cover_image(project, operation_id)
        if ref is None or self._document is None:
            return None
        if ref not in self._covers:
            data = self._document.images.get(ref)
            pixmap = QPixmap()
            if data is not None and pixmap.loadFromData(data):
                pixmap = pixmap.scaled(
                    COVER_PIXMAP_SIZE,
                    COVER_PIXMAP_SIZE,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                self._covers[ref] = pixmap
            else:
                return None
        return self._covers[ref]

    def _is_frame(self, project: Project, operation_id: OperationId) -> bool:
        return project.is_group(operation_id) and not project.is_collapsed(operation_id)

    def _update_item(self, project: Project, operation_id: OperationId) -> None:
        item = self._items[operation_id]
        item.set_operation(project.operations[operation_id])
        item.setFlag(
            QGraphicsItem.GraphicsItemFlag.ItemIsMovable,
            project.layout_mode is LayoutMode.MANUAL,
        )
        item.set_cover(self._cover_pixmap(project, operation_id))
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
        """Put frames at the origin, nodes at their positions, then fit frames.

        In automatic layout, the positions are computed from the project
        rather than read from it.
        """
        self._automatic = {}
        if project.layout_mode is LayoutMode.AUTOMATIC:
            self._automatic = self.automatic_positions()
        frames = [i for i in self._items.values() if isinstance(i, GroupFrame)]
        for frame in frames:
            frame.setPos(0, 0)
        for operation_id in project.operations:
            item = self._items.get(operation_id)
            if isinstance(item, OperationNode):
                # Frames are at the origin: item and scene coordinates agree.
                position = self._position_of(operation_id)
                item.setPos(position.x, position.y)
        frames.sort(key=lambda f: -len(project.ancestors_of(f.operation_id)))
        for frame in frames:  # innermost first
            frame.update_geometry()
        self._placed = {o: item.scenePos() for o, item in self._items.items()}

    def _sync_edges(
        self, project: Project, shown: dict[OperationId, OperationId]
    ) -> None:
        """One arrow per dependency whose (sibling) ends are both visible."""
        wanted = [
            d
            for d in project.dependencies
            if shown[d.upstream] == d.upstream and shown[d.downstream] == d.downstream
        ]
        for dependency, edge in list(self._edges.items()):
            if (
                dependency not in wanted
                or edge.source is not self._items.get(dependency.upstream)
                or edge.target is not self._items.get(dependency.downstream)
            ):
                del self._edges[dependency]
                edge.detach()
                self.removeItem(edge)
        for dependency in wanted:
            shown_edge = self._edges.get(dependency)
            if shown_edge is None:
                shown_edge = DependencyEdge(
                    dependency,
                    self._items[dependency.upstream],
                    self._items[dependency.downstream],
                )
                self._edges[dependency] = shown_edge
                self.addItem(shown_edge)
            shown_edge.set_main(dependency in project.main_links)
        self._sync_port_links(project)

    def _sync_port_links(self, project: Project) -> None:
        """Dashed links from each expanded group's ports to its children.

        The input port leads to the children without predecessor among
        their siblings, the children without successor lead to the output
        port (``app.group_port_links``).
        """
        wanted: dict[PortLinkKey, tuple[OperationItem, OperationItem]] = {}
        for group_id, frame in self._items.items():
            if not isinstance(frame, GroupFrame):
                continue
            entries, exits = group_port_links(project, group_id)
            for child_id in entries:
                child = self._items[child_id]
                wanted[group_id, child_id, PortSide.INPUT] = (frame, child)
            for child_id in exits:
                child = self._items[child_id]
                wanted[group_id, child_id, PortSide.OUTPUT] = (child, frame)
        for key, link in list(self._port_links.items()):
            if wanted.get(key) != (link.source, link.target):
                del self._port_links[key]
                link.detach()
                self.removeItem(link)
        for key in wanted.keys() - self._port_links.keys():
            frame_id, child_id, side = key
            link = PortLink(self._items[frame_id], self._items[child_id], side)
            self._port_links[key] = link
            self.addItem(link)

    def port_links(self, group_id: OperationId) -> list[PortLink]:
        """Dashed links drawn inside the frame of an expanded group."""
        return [link for key, link in self._port_links.items() if key[0] == group_id]

    def _clear(self) -> None:
        self.cancel_link()
        self._grabbed = None
        self._set_drop_target(None, None, QPointF())
        self._items.clear()  # first: clearing the scene signals a selection change
        self._edges.clear()
        self._port_links.clear()
        self._placed.clear()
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
        if event.buttons() == event.button():
            self._forget_interrupted_drag()
        super().mousePressEvent(event)
        grabber = self.mouseGrabberItem()
        if (
            isinstance(grabber, OperationItem)
            and grabber.isSelected()
            and self.is_manual_layout
        ):
            self._grabbed = grabber

    @override
    def mouseMoveEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._link is not None:
            self.drag_link(event.scenePos())
            event.accept()
            return
        super().mouseMoveEvent(event)
        if self._grabbed is not None:
            self.drag_moves(event.scenePos())

    @override
    def mouseReleaseEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if self._link is not None:
            if event.button() == Qt.MouseButton.LeftButton:
                self.end_link(event.scenePos())
            event.accept()
            return
        super().mouseReleaseEvent(event)
        self.commit_moves()
        self._grabbed = None

    def _forget_interrupted_drag(self) -> None:
        """Make Qt forget where the items of an interrupted drag started.

        Qt records the start positions of the dragged items on the first
        move and forgets them when the grabbing item gets the release
        with no button held. If that release never comes (item removed or
        grab lost during the drag), the next drag starts from those stale
        positions, or from the origin for the items missing from them.
        Qt's own release handler, called with no button, only forgets them.
        """
        item = next(iter(self._items.values()), None)
        if item is not None:
            release = QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease)
            QGraphicsItem.mouseReleaseEvent(item, release)

    @property
    def drop_group(self) -> OperationId | None:
        """Group the dragged selection would enter if released now."""
        return self._drop_group

    def drag_moves(self, position: QPointF) -> None:
        """Outline the group under ``position`` that the dragged selection would enter.

        The target is the topmost operation item (expanded frame, collapsed
        group or plain operation, which would become a group) under the
        mouse that is not dragged itself, green if the selection
        can enter it and red otherwise, with the reason next to the mouse.
        The group already holding the item under the mouse is no target:
        dropping there is a plain move, so items never leave their group
        by dragging (frames grow with their content).
        """
        if self._document is None or self._grabbed is None:
            return
        project = self._document.project
        grabbed = self._grabbed.operation_id
        target = self._drop_target_at(position)
        if (
            target is None
            or grabbed not in project.operations
            or target.operation_id == project.parent_of(grabbed)
        ):
            self._set_drop_target(None, None, position)
            return
        refusal = add_to_group_refusal(
            project, self.selected_operation_ids(), target.operation_id
        )
        if refusal is AddToGroupRefusal.ALREADY_INSIDE:
            self._set_drop_target(None, None, position)
        else:
            self._set_drop_target(target, refusal, position)

    def commit_moves(self) -> None:
        """Record the items moved since they were placed as one command.

        Items are compared with where the last synchronization put them,
        not where they were at the mouse press: a drag that started
        without a press (after a double-click) is recorded too.

        Moving a frame moves its content and the group's own position;
        moving a collapsed group moves its hidden content along. If the
        selection was dropped on a group it can enter (see
        ``drag_moves``), it is added to the group in the same command.
        """
        group = self._drop_group
        self._set_drop_target(None, None, QPointF())
        if self._document is None:
            return
        project = self._document.project
        moves: dict[OperationId, Position] = {}
        for operation_id, item in self._items.items():
            start = self._placed.get(operation_id)
            if start is None or item.scenePos() == start:
                continue
            delta = item.scenePos() - start
            moved = [operation_id]
            if isinstance(item, OperationNode):
                moved += project.descendants_of(operation_id)
            for moved_id in moved:
                moves[moved_id] = _shifted(self._position_of(moved_id), delta)
        if not moves:
            return
        stack = self._document.undo_stack
        selection = self.selected_operation_ids()
        if (
            group is not None
            and add_to_group_refusal(project, selection, group) is None
        ):
            add_to_group(stack, selection, group, moves)
        else:
            move_operations(stack, moves)

    def _drop_target_at(self, position: QPointF) -> OperationItem | None:
        """Topmost operation item under ``position`` that is not dragged, if any.

        Any operation can receive the selection: one without children
        becomes a group.
        """
        for item in self.items(position):
            if isinstance(item, LinkPort):
                item = item.owner
            if isinstance(item, OperationItem) and not _is_dragged(item):
                return item
        return None

    def _set_drop_target(
        self,
        target: OperationItem | None,
        refusal: AddToGroupRefusal | None,
        position: QPointF,
    ) -> None:
        """Outline the drop target, with the refusal's reason next to the mouse."""
        if self._drop_target is not None and self._drop_target is not target:
            self._drop_target.set_highlight(None)
        self._drop_target = target
        self._drop_group = None
        if target is not None:
            valid = refusal is None
            target.set_highlight(
                LinkHighlight.VALID if valid else LinkHighlight.INVALID
            )
            if valid:
                self._drop_group = target.operation_id
        message = "" if refusal is None else strings.add_to_group_refusal(refusal)
        self._show_drop_message(message, position)

    def _show_drop_message(self, message: str, position: QPointF) -> None:
        if not message:
            if self._drop_label is not None and self._drop_label.scene() is self:
                self.removeItem(self._drop_label)
            self._drop_label = None
            return
        if self._drop_label is None:
            self._drop_label = QGraphicsSimpleTextItem()
            self._drop_label.setFlag(
                QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations
            )
            self._drop_label.setBrush(style.LINK_INVALID)
            self._drop_label.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            self._drop_label.setZValue(10)
            self.addItem(self._drop_label)
        self._drop_label.setText(message)
        self._drop_label.setPos(position + QPointF(12, 12))

    @property
    def drop_message(self) -> str:
        """Why the dragged selection cannot enter the group under the mouse."""
        return "" if self._drop_label is None else self._drop_label.text()

    def _position_of(self, operation_id: OperationId) -> Position:
        """Position the operation is shown at (or would be, if it is hidden)."""
        automatic = self._automatic.get(operation_id)
        if automatic is not None:
            return automatic
        assert self._document is not None
        project = self._document.project
        index = list(project.operations).index(operation_id)
        return _position(project, operation_id, index)

    def displayed_positions(self) -> dict[OperationId, Position]:
        """Position every operation is shown at, in either layout mode."""
        if self._document is None:
            return {}
        return {o: self._position_of(o) for o in self._document.project.operations}

    def item_outlines(self) -> dict[OperationId, ItemOutline]:
        """Outline of every shown item, in scene coordinates."""
        return {
            operation_id: ItemOutline(item.scene_rect(), isinstance(item, GroupFrame))
            for operation_id, item in self._items.items()
        }

    def _stored_positions(self) -> dict[OperationId, Position]:
        """Stored position of every operation, or its place on the default grid."""
        assert self._document is not None
        project = self._document.project
        return {
            operation_id: _position(project, operation_id, index)
            for index, operation_id in enumerate(project.operations)
        }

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
            project = self._document.project
            groups = groups_to_link_instead(project, upstream, downstream)
            labels = [project.get_operation(g).label for g in groups]
            self._link.set_state(False, strings.link_refusal(refusal, labels))
            self._link.follow(position, position)

    def link_message(self) -> str:
        """Reason shown while dragging a link to a refused target, else empty."""
        return "" if self._link is None else self._link.message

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
        return self.can_group(self.selected_operation_ids())

    def group_selection(self) -> None:
        """Group the selected operations and select the new group."""
        self.group(self.selected_operation_ids())

    def can_group(self, operation_ids: list[OperationId]) -> bool:
        return self._document is not None and can_group_operations(
            self._document.project, operation_ids
        )

    def group(self, operation_ids: list[OperationId]) -> None:
        """Group the operations and select the new group."""
        if self._document is None or not self.can_group(operation_ids):
            return
        group = group_operations(self._document.undo_stack, operation_ids)
        self.select_operations([group.id])

    def group_action_text(self, operation_ids: list[OperationId]) -> str:
        """« Grouper », with the reason when lifting the links would loop."""
        refused = (
            self._document is not None
            and group_refusal(self._document.project, operation_ids)
            is GroupingRefusal.CYCLE
        )
        reason = strings.GROUP_CYCLE if refused else ""
        return strings.with_reason(strings.ACTION_GROUP, reason)

    def ungroup_action_text(self, operation_ids: list[OperationId]) -> str:
        """« Dégrouper », with the reason when lifting the links would loop."""
        refused = (
            self._document is not None
            and ungroup_refusal(self._document.project, operation_ids)
            is GroupingRefusal.CYCLE
        )
        reason = strings.UNGROUP_CYCLE if refused else ""
        return strings.with_reason(strings.ACTION_UNGROUP, reason)

    def can_ungroup_selection(self) -> bool:
        return self.can_ungroup(self.selected_operation_ids())

    def ungroup_selection(self) -> None:
        """Take the selected operations out of their group, one level up.

        They keep their place on screen and stay selected; the group's
        frame shrinks around its remaining children.
        """
        self.ungroup(self.selected_operation_ids())

    def can_ungroup(self, operation_ids: list[OperationId]) -> bool:
        return self._document is not None and can_ungroup_operations(
            self._document.project, operation_ids
        )

    def ungroup(self, operation_ids: list[OperationId]) -> None:
        """Take the operations out of their group, one level up."""
        if self._document is None or not self.can_ungroup(operation_ids):
            return
        ungroup_operations(self._document.undo_stack, operation_ids)

    def can_dissolve_group(self, group_id: OperationId) -> bool:
        return self._document is not None and can_ungroup_operation(
            self._document.project, group_id
        )

    def make_group(self, operation_id: OperationId) -> None:
        """Turn an operation without children into a group and select its new child."""
        if self._document is None or not can_make_group(
            self._document.project, operation_id
        ):
            return
        child = make_group(
            self._document.undo_stack, operation_id, strings.NEW_OPERATION_LABEL
        )
        self.clearSelection()
        if child.id in self._items:  # hidden in a collapsed group otherwise
            self._items[child.id].setSelected(True)

    def dissolve_group(self, group_id: OperationId) -> None:
        """Remove the group, lift its children one level and select them."""
        if self._document is None or not self.can_dissolve_group(group_id):
            return
        children = self._document.project.children_of(group_id)
        ungroup_operation(self._document.undo_stack, group_id)
        self.select_operations(list(children))

    # Operation type

    def set_selection_type(self, type_id: OperationTypeId) -> None:
        """Give the type to the selected operations, as one history entry."""
        self.set_type(self.selected_operation_ids(), type_id)

    def set_type(
        self, operation_ids: list[OperationId], type_id: OperationTypeId
    ) -> None:
        """Give the type to the operations, as one history entry."""
        if self._document is not None:
            set_operations_type(self._document.undo_stack, operation_ids, type_id)

    def add_type_menu(
        self, menu: QMenu, operation_ids: list[OperationId] | None = None
    ) -> QMenu:
        """Add the « Type » submenu setting the type of the operations.

        The operations are the selected ones unless ``operation_ids`` is given.
        """
        type_menu = menu.addMenu(strings.MENU_OPERATION_TYPE)
        if self._document is None:
            return type_menu
        project = self._document.project
        targets = self._or_selection(operation_ids)
        selected = {project.operations[o].type_id for o in targets}
        for operation_type in project.operation_types.values():
            action = type_menu.addAction(
                strings.type_entry(operation_type.name, operation_type.prefix)
            )
            action.setCheckable(True)
            action.setChecked(selected == {operation_type.id})
            type_id = operation_type.id
            action.triggered.connect(
                lambda _=False, t=type_id: self.set_type(targets, t)
            )
        return type_menu

    # Alignment

    def can_align_selection(self) -> bool:
        """Whether at least two items are selected (outermost ones only).

        Nodes are placed by hand only in manual layout.
        """
        return self.is_manual_layout and len(self._arranged_boxes()) >= MIN_ALIGNED

    def can_distribute_selection(self) -> bool:
        """Whether at least three items are selected (outermost ones only)."""
        return self.is_manual_layout and len(self._arranged_boxes()) >= MIN_DISTRIBUTED

    def align_selection(self, alignment: Alignment) -> None:
        """Line the selected items up, as one history entry."""
        boxes = self._arranged_boxes()
        self._arrange(alignment_offsets(boxes, alignment), alignment.text)

    def distribute_selection(self, distribution: Distribution) -> None:
        """Space the selected items evenly, as one history entry."""
        boxes = self._arranged_boxes()
        self._arrange(distribution_offsets(boxes, distribution), distribution.text)

    def _arranged_boxes(self) -> dict[OperationId, Box]:
        """Box of each selected item that is not inside another selected one."""
        if self._document is None:
            return {}
        outermost = outermost_operations(
            self._document.project, self.selected_operation_ids()
        )
        boxes: dict[OperationId, Box] = {}
        for operation_id in outermost:
            rect = self._items[operation_id].sceneBoundingRect()
            boxes[operation_id] = Box(rect.x(), rect.y(), rect.width(), rect.height())
        return boxes

    def _arrange(self, offsets: dict[OperationId, Offset], text: str) -> None:
        """Move the items by the offsets, with their content, in one entry."""
        if self._document is None or not offsets:
            return
        project = self._document.project
        moves: dict[OperationId, Position] = {}
        for operation_id, offset in offsets.items():
            delta = QPointF(offset.dx, offset.dy)
            for moved in [operation_id, *project.descendants_of(operation_id)]:
                moves[moved] = _shifted(self._position_of(moved), delta)
        arrange_operations(self._document.undo_stack, moves, text)

    def add_arrange_menu(self, menu: QMenu) -> QMenu:
        """Add the « Disposition » submenu aligning and distributing the selection."""
        arrange = menu.addMenu(strings.MENU_ARRANGE)
        self.fill_arrange_menu(arrange)
        return arrange

    def fill_arrange_menu(self, menu: QMenu) -> None:
        """Fill ``menu`` with the layout mode, alignment and distribution actions."""
        automatic = menu.addAction(strings.ACTION_AUTOMATIC_LAYOUT)
        automatic.setCheckable(True)
        automatic.setChecked(not self.is_manual_layout)
        automatic.setEnabled(self._document is not None)
        automatic.toggled.connect(self.set_automatic_layout)
        organize_action = menu.addAction(strings.ACTION_ORGANIZE)
        organize_action.setEnabled(self.can_organize())
        organize_action.triggered.connect(self.organize)
        menu.addSeparator()
        can_align = self.can_align_selection()
        for alignment in Alignment:
            action = menu.addAction(alignment.text)
            action.setEnabled(can_align)
            action.triggered.connect(
                lambda _=False, a=alignment: self.align_selection(a)
            )
        menu.addSeparator()
        can_distribute = self.can_distribute_selection()
        for distribution in Distribution:
            action = menu.addAction(distribution.text)
            action.setEnabled(can_distribute)
            action.triggered.connect(
                lambda _=False, d=distribution: self.distribute_selection(d)
            )

    # Automatic layout

    @property
    def is_manual_layout(self) -> bool:
        """Whether the nodes are placed by hand (else they are laid out)."""
        return (
            self._document is None
            or self._document.project.layout_mode is LayoutMode.MANUAL
        )

    def automatic_positions(self) -> dict[OperationId, Position]:
        """Positions of the operations in the automatic layout."""
        if self._document is None:
            return {}
        return automatic_layout(
            self._document.project, LAYOUT_METRICS, self._stored_positions()
        )

    def set_automatic_layout(self, automatic: bool) -> None:
        """Switch between automatic and manual layout, as one history entry.

        Leaving the automatic layout keeps the positions it computed, as
        the starting point of the manual layout.
        """
        if self._document is None:
            return
        stack = self._document.undo_stack
        if automatic:
            set_layout_mode(stack, LayoutMode.AUTOMATIC)
        else:
            set_layout_mode(stack, LayoutMode.MANUAL, self.automatic_positions())

    def can_organize(self) -> bool:
        """Whether « Organiser » applies: manual layout, with operations."""
        return (
            self._document is not None
            and self.is_manual_layout
            and bool(self._document.project.operations)
        )

    def organize(self) -> None:
        """Apply the automatic layout once, as one history entry."""
        if self._document is not None and self.can_organize():
            organize(self._document.undo_stack, self.automatic_positions())

    # Clipboard

    def can_copy_selection(self) -> bool:
        """Whether operations are selected (arrows alone are not copied)."""
        return bool(self.selected_operation_ids())

    def copy_selection(self) -> bool:
        """Put the selected operations, with their content, on the clipboard.

        Return whether something was copied.
        """
        return self.copy(self.selected_operation_ids())

    def copy(self, operation_ids: list[OperationId]) -> bool:
        """Put the operations, with their content, on the clipboard.

        Return whether something was copied.
        """
        if self._document is None:
            return False
        shown = {o: self._position_of(o) for o in self._document.project.operations}
        content = copy_operations(self._document, operation_ids, shown)
        if content is None:
            return False
        mime = QMimeData()
        mime.setData(CLIPBOARD_MIME_TYPE, QByteArray(encode_clipboard(content)))
        QGuiApplication.clipboard().setMimeData(mime)
        return True

    def cut_selection(self) -> None:
        """Copy the selected operations, then remove them (one history entry)."""
        self.cut(self.selected_operation_ids())

    def cut(self, operation_ids: list[OperationId]) -> None:
        """Copy the operations, then remove them (one history entry)."""
        if self._document is not None and self.copy(operation_ids):
            cut_operations(self._document.undo_stack, operation_ids)

    def can_paste(self) -> bool:
        """Whether the clipboard holds operations."""
        mime = QGuiApplication.clipboard().mimeData()
        return mime is not None and mime.hasFormat(CLIPBOARD_MIME_TYPE)

    def paste(self, at: QPointF | None = None) -> list[OperationId]:
        """Paste the clipboard operations next to the selection and select them.

        See ``paste_next_to``, the selection standing for its operations.
        """
        return self.paste_next_to(self.selected_operation_ids(), at)

    def paste_next_to(
        self, operation_ids: list[OperationId], at: QPointF | None = None
    ) -> list[OperationId]:
        """Paste the clipboard operations and select them.

        The center of the pasted nodes goes to ``at`` (typically the
        mouse), or they are shifted from the copied ones if ``at`` is None.
        They go in the group if ``operation_ids`` is exactly one group,
        else at top level. Return the ids of the top-level copies.
        """
        if self._document is None or not self.can_paste():
            return []
        mime = QGuiApplication.clipboard().mimeData()
        try:
            content = decode_clipboard(bytes(mime.data(CLIPBOARD_MIME_TYPE).data()))
        except ProjectFileError:
            return []
        project = self._document.project
        parent = None
        if len(operation_ids) == 1 and project.is_group(operation_ids[0]):
            parent = operation_ids[0]
        target = None if at is None else Position(at.x(), at.y())
        roots = paste_operations(
            self._document,
            content,
            parent,
            target,
            (style.NODE_WIDTH, style.NODE_HEIGHT),
        )
        self.select_operations(roots)
        return roots

    def duplicate_selection(self) -> list[OperationId]:
        """Copy the selection next to itself, without the clipboard; select it."""
        return self.duplicate(self.selected_operation_ids())

    def duplicate(self, operation_ids: list[OperationId]) -> list[OperationId]:
        """Copy the operations next to themselves, without the clipboard.

        Select the copies and return the top-level ones.
        """
        if self._document is None:
            return []
        roots = duplicate_operations(self._document, operation_ids)
        if roots:
            self.select_operations(roots)
        return roots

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

    def insert_operation_on(
        self, edge: DependencyEdge, center: QPointF | None = None
    ) -> OperationId | None:
        """Insert an operation on the arrow, centered on ``center``, and select it.

        Without ``center``, the operation is centered on the middle of the
        arrow. ``A -> B`` becomes ``A -> new -> B``, as one history entry.
        """
        if self._document is None:
            return None
        if center is None:
            center = edge.path().pointAtPercent(0.5)
        top_left = Position(
            center.x() - style.NODE_WIDTH / 2, center.y() - style.NODE_HEIGHT / 2
        )
        operation = insert_operation(
            self._document.undo_stack,
            edge.dependency,
            strings.NEW_OPERATION_LABEL,
            top_left,
        )
        self.clearSelection()
        self._items[operation.id].setSelected(True)
        return operation.id

    def set_main_link(self, edge: DependencyEdge, main: bool) -> None:
        """Mark the arrow's dependency as a main link of the layout, or not."""
        if self._document is not None:
            set_main_link(self._document.undo_stack, edge.dependency, main)

    def edge_at(self, position: QPointF) -> DependencyEdge | None:
        """Arrow at ``position`` (scene coordinates), if no item covers it."""
        return self._edge_at(position)

    def selected_edges(self) -> list[DependencyEdge]:
        """Selected arrows, in project order."""
        return [self._edges[d] for d in self.selected_dependencies()]

    def delete_selection(self) -> None:
        """Remove the selected operations and arrows, as one history entry.

        Removing an operation removes its dependencies; removing an arrow
        removes every dependency it stands for.
        """
        self.delete(self.selected_operation_ids(), self.selected_dependencies())

    def delete(
        self,
        operation_ids: list[OperationId],
        dependencies: list[Dependency] | None = None,
    ) -> None:
        """Remove the operations and dependencies, as one history entry."""
        if self._document is not None:
            remove_elements(
                self._document.undo_stack, operation_ids, dependencies or []
            )

    @override
    def mouseDoubleClickEvent(self, event: QGraphicsSceneMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            position = event.scenePos()
            edge = self._edge_at(position)
            if edge is not None:
                self.insert_operation_on(edge, position)
                event.accept()
                return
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
            self.fill_edge_menu(menu, edge, position)
        elif item is None:
            create = menu.addAction(strings.ACTION_NEW_OPERATION)
            create.triggered.connect(lambda: self.create_operation_at(position))
            self._add_paste_action(menu, position, self.selected_operation_ids())
        else:
            if not item.isSelected():
                self.clearSelection()
                item.setSelected(True)
            self.fill_operation_menu(
                menu, item.operation_id, self.selected_operation_ids(), position
            )
        menu.exec(event.screenPos())
        event.accept()

    def fill_edge_menu(
        self, menu: QMenu, edge: DependencyEdge, position: QPointF
    ) -> None:
        """Fill the context menu of an arrow opened at ``position``."""
        insert = menu.addAction(strings.ACTION_INSERT_OPERATION)
        insert.triggered.connect(lambda: self.insert_operation_on(edge, position))
        main = menu.addAction(strings.ACTION_MAIN_LINK)
        main.setCheckable(True)
        main.setChecked(edge.is_main)
        main.setToolTip(strings.TIP_MAIN_LINK)
        main.toggled.connect(lambda checked: self.set_main_link(edge, checked))
        menu.addSeparator()
        delete = menu.addAction(strings.ACTION_DELETE)
        delete.triggered.connect(self.delete_selection)

    def fill_operation_menu(
        self,
        menu: QMenu,
        clicked: OperationId,
        operation_ids: list[OperationId],
        paste_at: QPointF | None = None,
    ) -> None:
        """Fill the context menu of an operation, acting on ``operation_ids``.

        ``clicked`` is the operation the menu was opened on: a group adds
        the actions folding and dissolving it. Pasted operations go to
        ``paste_at`` (see ``paste_next_to``).
        """
        self._add_clipboard_actions(menu, operation_ids, paste_at)
        menu.addSeparator()
        group = menu.addAction(self.group_action_text(operation_ids))
        group.setShortcut(GROUP_SHORTCUT)
        group.setEnabled(self.can_group(operation_ids))
        group.triggered.connect(lambda: self.group(operation_ids))
        ungroup = menu.addAction(self.ungroup_action_text(operation_ids))
        ungroup.setShortcut(UNGROUP_SHORTCUT)
        ungroup.setEnabled(self.can_ungroup(operation_ids))
        ungroup.triggered.connect(lambda: self.ungroup(operation_ids))
        self.add_type_menu(menu, operation_ids)
        self.add_arrange_menu(menu)
        if self._document is not None and self._document.project.is_group(clicked):
            self._add_group_actions(menu, clicked)
        elif self._document is not None:
            make = menu.addAction(strings.ACTION_MAKE_GROUP)
            make.triggered.connect(lambda: self.make_group(clicked))
        menu.addSeparator()
        delete = menu.addAction(strings.ACTION_DELETE)
        delete.setShortcut(QKeySequence.StandardKey.Delete)
        delete.triggered.connect(lambda: self.delete(operation_ids))

    def _add_group_actions(self, menu: QMenu, group_id: OperationId) -> None:
        item = self._items.get(group_id)
        if item is not None:  # a group hidden in a collapsed one is not folded
            text = (
                strings.ACTION_COLLAPSE
                if isinstance(item, GroupFrame)
                else strings.ACTION_EXPAND
            )
            toggle = menu.addAction(text)
            toggle.triggered.connect(lambda: self.toggle_collapsed(group_id))
        dissolve = menu.addAction(strings.ACTION_DISSOLVE)
        dissolve.triggered.connect(lambda: self.dissolve_group(group_id))

    def _add_clipboard_actions(
        self,
        menu: QMenu,
        operation_ids: list[OperationId],
        paste_at: QPointF | None,
    ) -> None:
        cut = menu.addAction(strings.ACTION_CUT)
        cut.setShortcut(CUT_SHORTCUT)
        cut.triggered.connect(lambda: self.cut(operation_ids))
        copy = menu.addAction(strings.ACTION_COPY)
        copy.setShortcut(COPY_SHORTCUT)
        copy.triggered.connect(lambda: self.copy(operation_ids))
        self._add_paste_action(menu, paste_at, operation_ids)
        duplicate = menu.addAction(strings.ACTION_DUPLICATE)
        duplicate.setShortcut(DUPLICATE_SHORTCUT)
        duplicate.triggered.connect(lambda: self.duplicate(operation_ids))

    def _add_paste_action(
        self,
        menu: QMenu,
        at: QPointF | None,
        next_to: list[OperationId],
    ) -> None:
        paste = menu.addAction(strings.ACTION_PASTE)
        paste.setShortcut(PASTE_SHORTCUT)
        paste.setEnabled(self.can_paste())
        paste.triggered.connect(lambda: self.paste_next_to(next_to, at))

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


def _is_dragged(item: QGraphicsItem) -> bool:
    """Whether the item is selected or inside a selected item (moved with it)."""
    current: QGraphicsItem | None = item
    while current is not None:
        if current.isSelected():
            return True
        current = current.parentItem()
    return False


def _shifted(position: Position, delta: QPointF) -> Position:
    return Position(position.x + delta.x(), position.y + delta.y())
