"""Copy, cut, paste and duplicate operations.

Copied operations are extracted into a small project of their own: the
outermost selected operations become its top-level operations, with
their whole content, the dependencies between copied operations, their
positions, collapsed states, custom types and images. That project
travels through the clipboard as the content of a project file
(``encode_clipboard`` / ``decode_clipboard``), so that it can be pasted
in another window of the application.

Pasting inserts copies of the clipboard operations, with new ids, as one
history entry.
"""

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace

from baby_plm.app.commands import (
    AddDependency,
    AddOperation,
    AddOperationType,
    SetCollapsed,
)
from baby_plm.app.document import Document
from baby_plm.app.editing import outermost_operations, remove_operations
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import (
    ImageRef,
    OperationId,
    OperationType,
    OperationTypeId,
    Position,
    Project,
    new_operation_id,
)
from baby_plm.persistence import project_from_bytes, project_to_bytes

PASTE_TEXT = "Coller"
CUT_TEXT = "Couper"
DUPLICATE_TEXT = "Dupliquer"
CLIPBOARD_PROJECT_NAME = "Presse-papiers"
PASTE_OFFSET = Position(30.0, 30.0)
"""Shift of copies pasted without a target position (and of duplicates)."""


@dataclass(frozen=True, slots=True)
class ClipboardContent:
    """Copied operations, as a project of their own, with their images."""

    project: Project
    images: Mapping[ImageRef, bytes]

    @property
    def roots(self) -> tuple[OperationId, ...]:
        """The copied operations that hold the others (top-level ones)."""
        return self.project.children_of(None)


def copy_operations(
    document: Document,
    operation_ids: Collection[OperationId],
    positions: Mapping[OperationId, Position] | None = None,
) -> ClipboardContent | None:
    """Extract the operations, with their content, into clipboard content.

    Operations nested in another of the given ones are skipped: they are
    copied with it. Only the dependencies between copied operations are
    kept. ``positions`` gives the place of operations that have no stored
    position (where the view shows them). Return None if nothing is
    copied.
    """
    source = document.project
    roots = sorted_by_order(source, outermost_operations(source, operation_ids))
    if not roots:
        return None
    copied = set(roots)
    for root in roots:
        copied.update(source.descendants_of(root))
    clip = Project(CLIPBOARD_PROJECT_NAME)
    for operation_type in source.custom_operation_types:
        if any(source.operations[o].type_id == operation_type.id for o in copied):
            clip.add_operation_type(operation_type)
    shown = positions or {}
    for operation_id, operation in source.operations.items():
        if operation_id in copied:
            position = source.positions.get(operation_id) or shown.get(operation_id)
            clip.add_operation(operation, position)
    for operation_id in clip.operations:
        parent = source.parent_of(operation_id)
        if parent in copied:
            clip.set_parent(operation_id, parent)
        clip.set_collapsed(operation_id, source.is_collapsed(operation_id))
    for dependency in source.dependencies:
        if dependency.upstream in copied and dependency.downstream in copied:
            clip.add_dependency(dependency)
    refs = {ref for o in clip.operations.values() for ref in o.images}
    images = {ref: document.images[ref] for ref in refs if ref in document.images}
    return ClipboardContent(clip, images)


def encode_clipboard(content: ClipboardContent) -> bytes:
    """Bytes of the clipboard content, in the project file format."""
    return project_to_bytes(content.project, content.images)


def decode_clipboard(data: bytes) -> ClipboardContent:
    """Clipboard content read from ``encode_clipboard`` bytes.

    Raises a ``ProjectFileError`` subclass if ``data`` is not valid.
    """
    loaded = project_from_bytes(data)
    return ClipboardContent(loaded.project, loaded.images)


def paste_operations(
    document: Document,
    content: ClipboardContent,
    parent: OperationId | None = None,
    at: Position | None = None,
    node_size: tuple[float, float] = (0.0, 0.0),
) -> list[OperationId]:
    """Insert copies of the clipboard operations, as one history entry.

    The copies get new ids and keep the labels of the originals. The
    top-level ones are nested in ``parent`` (None: top level). They are
    placed so that the center of the bounding box of the copied nodes,
    each ``node_size`` (width, height) large, is at ``at``,
    or shifted by ``PASTE_OFFSET`` from the originals if ``at`` is None.
    Return the ids of the top-level copies, in order.
    """
    delta = _paste_delta(content.project, at, node_size)
    return _insert_copies(document, content, lambda _: parent, delta, PASTE_TEXT)


def duplicate_operations(
    document: Document, operation_ids: Collection[OperationId]
) -> list[OperationId]:
    """Copy and paste the operations in one step, next to the originals.

    Each copy goes in the group of its original, shifted by
    ``PASTE_OFFSET``. The clipboard is not involved. One history entry;
    return the ids of the top-level copies (empty if nothing was given).
    """
    content = copy_operations(document, operation_ids)
    if content is None:
        return []
    project = document.project
    return _insert_copies(
        document, content, project.parent_of, PASTE_OFFSET, DUPLICATE_TEXT
    )


def cut_operations(stack: UndoStack, operation_ids: Collection[OperationId]) -> None:
    """Remove operations, as one history entry named « Couper ».

    Copying them first (``copy_operations``) is up to the caller.
    """
    with stack.macro(CUT_TEXT):
        remove_operations(stack, operation_ids)


def sorted_by_order(
    project: Project, operation_ids: Collection[OperationId]
) -> list[OperationId]:
    """The operations, in the project's insertion order."""
    wanted = set(operation_ids)
    return [o for o in project.operations if o in wanted]


# Helpers


def _insert_copies(
    document: Document,
    content: ClipboardContent,
    parent_of_root: Callable[[OperationId], OperationId | None],
    delta: Position,
    text: str,
) -> list[OperationId]:
    clip = content.project
    new_ids = {o: new_operation_id() for o in clip.operations}
    for ref, data in content.images.items():
        document.store_image(ref, data)
    stack = document.undo_stack
    roots = clip.children_of(None)
    with stack.macro(text):
        type_ids = {t.id: _target_type(stack, t) for t in clip.operation_types.values()}
        for operation_id in _parents_first(clip):
            operation = clip.operations[operation_id]
            parent = clip.parent_of(operation_id)
            position = clip.positions.get(operation_id)
            stack.push(
                AddOperation(
                    replace(
                        operation,
                        id=new_ids[operation_id],
                        type_id=type_ids[operation.type_id],
                    ),
                    _shifted(position, delta) if position is not None else None,
                    parent=(
                        parent_of_root(operation_id)
                        if parent is None
                        else new_ids[parent]
                    ),
                )
            )
        for operation_id in clip.collapsed_groups:
            stack.push(SetCollapsed(new_ids[operation_id], True))
        for dependency in clip.dependencies:
            stack.push(
                AddDependency(
                    replace(
                        dependency,
                        upstream=new_ids[dependency.upstream],
                        downstream=new_ids[dependency.downstream],
                    )
                )
            )
    return [new_ids[root] for root in roots]


def _target_type(stack: UndoStack, operation_type: OperationType) -> OperationTypeId:
    """Type of the target project standing for a copied type.

    The same type if it exists, else the type with the same prefix, else
    the copied type, added to the project.
    """
    project = stack.project
    if operation_type.id in project.operation_types:
        return operation_type.id
    for existing in project.operation_types.values():
        if existing.prefix == operation_type.prefix:
            return existing.id
    stack.push(AddOperationType(operation_type))
    return operation_type.id


def _parents_first(project: Project) -> list[OperationId]:
    """The operations in insertion order, each group before its content."""
    return sorted(project.operations, key=lambda o: len(project.ancestors_of(o)))


def _paste_delta(
    clip: Project, at: Position | None, node_size: tuple[float, float]
) -> Position:
    """Shift moving the center of the copied nodes' bounding box to ``at``."""
    if at is None:
        return PASTE_OFFSET
    shown = [
        position
        for operation_id, position in clip.positions.items()
        if _is_node(clip, operation_id)
    ]
    if not shown:
        return PASTE_OFFSET
    width, height = node_size
    left = min(p.x for p in shown)
    top = min(p.y for p in shown)
    right = max(p.x for p in shown) + width
    bottom = max(p.y for p in shown) + height
    return Position(at.x - (left + right) / 2, at.y - (top + bottom) / 2)


def _is_node(project: Project, operation_id: OperationId) -> bool:
    """Whether the operation is drawn as a node: not an expanded group, not hidden.

    The position of an expanded group is not where it is drawn (its
    frame wraps its content), and hidden content is not drawn at all.
    """
    if project.is_group(operation_id) and not project.is_collapsed(operation_id):
        return False
    return not any(project.is_collapsed(a) for a in project.ancestors_of(operation_id))


def _shifted(position: Position, delta: Position) -> Position:
    return Position(position.x + delta.x, position.y + delta.y)
