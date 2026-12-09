"""Details of one operation, as the details panel shows and edits them.

``operation_details`` gathers what the panel displays, including the
computed duration of a group. Each ``set_operation_*`` helper edits one
field: it pushes one ``UpdateOperation`` named after that field, and
records nothing when the value does not change.
"""

from dataclasses import dataclass, replace
from datetime import timedelta

from baby_plm.app.commands import UpdateOperation
from baby_plm.app.undo_stack import UndoStack
from baby_plm.domain import (
    DurationMode,
    ImageRef,
    Operation,
    OperationId,
    OperationTypeId,
    Project,
)
from baby_plm.scheduling import DependencyCycleError, effective_duration

SET_LABEL_TEXT = "Modifier le libellé"
SET_DESCRIPTION_TEXT = "Modifier la description"
SET_RESOURCE_TEXT = "Modifier le poste"
SET_DURATION_TEXT = "Modifier la durée"
SET_DURATION_MODE_TEXT = "Changer le mode de durée"


@dataclass(frozen=True, slots=True)
class OperationDetails:
    """What the details panel shows for one operation.

    ``duration`` is the duration to display: the computed one when
    ``is_duration_computed`` (None if a dependency cycle prevents the
    computation), the entered one otherwise (None if there is none).
    """

    id: OperationId
    label: str
    description: str
    resource: str
    type_id: OperationTypeId
    is_group: bool
    duration_mode: DurationMode
    is_duration_computed: bool
    duration: timedelta | None
    images: tuple[ImageRef, ...]


def operation_details(project: Project, operation_id: OperationId) -> OperationDetails:
    """Details of the operation (``UnknownOperationError`` if it is unknown)."""
    operation = project.get_operation(operation_id)
    is_group = project.is_group(operation_id)
    computed = is_group and operation.duration_mode is DurationMode.COMPUTED
    duration = operation.estimated_duration
    if computed:
        try:
            duration = effective_duration(project, operation_id)
        except DependencyCycleError:
            duration = None
    return OperationDetails(
        id=operation_id,
        label=operation.label,
        description=operation.description,
        resource=operation.resource,
        type_id=operation.type_id,
        is_group=is_group,
        duration_mode=operation.duration_mode,
        is_duration_computed=computed,
        duration=duration,
        images=operation.images,
    )


def set_operation_label(
    stack: UndoStack, operation_id: OperationId, label: str
) -> None:
    """Rename the operation, without surrounding blanks.

    A blank label is refused: nothing is recorded.
    """
    label = label.strip()
    if label:
        current = stack.project.get_operation(operation_id)
        _push_if_changed(stack, SET_LABEL_TEXT, current, replace(current, label=label))


def set_operation_description(
    stack: UndoStack, operation_id: OperationId, description: str
) -> None:
    """Change the description, kept as typed."""
    current = stack.project.get_operation(operation_id)
    updated = replace(current, description=description)
    _push_if_changed(stack, SET_DESCRIPTION_TEXT, current, updated)


def set_operation_resource(
    stack: UndoStack, operation_id: OperationId, resource: str
) -> None:
    """Change the resource (workstation), without surrounding blanks."""
    current = stack.project.get_operation(operation_id)
    updated = replace(current, resource=resource.strip())
    _push_if_changed(stack, SET_RESOURCE_TEXT, current, updated)


def set_operation_duration(
    stack: UndoStack, operation_id: OperationId, duration: timedelta | None
) -> None:
    """Change the entered duration (None: no duration)."""
    current = stack.project.get_operation(operation_id)
    updated = replace(current, estimated_duration=duration)
    _push_if_changed(stack, SET_DURATION_TEXT, current, updated)


def set_operation_duration_mode(
    stack: UndoStack, operation_id: OperationId, mode: DurationMode
) -> None:
    """Choose between the entered and the computed duration of a group.

    The entered duration is kept, to be found again when going back to
    ``MANUAL``.
    """
    current = stack.project.get_operation(operation_id)
    updated = replace(current, duration_mode=mode)
    _push_if_changed(stack, SET_DURATION_MODE_TEXT, current, updated)


def _push_if_changed(
    stack: UndoStack, text: str, current: Operation, updated: Operation
) -> None:
    if updated != current:
        stack.push(UpdateOperation(updated, text))
