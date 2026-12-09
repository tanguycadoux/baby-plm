"""Manufacturing operation, the basic step of a routing."""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import NewType
from uuid import UUID, uuid4

from baby_plm.domain.duration_mode import DurationMode
from baby_plm.domain.operation_type import DEFAULT_OPERATION_TYPE_ID, OperationTypeId

OperationId = NewType("OperationId", UUID)
ImageRef = NewType("ImageRef", str)
"""Reference to an image stored with the project (resolved by persistence)."""


def new_operation_id() -> OperationId:
    """Return a new, unique operation id."""
    return OperationId(uuid4())


@dataclass(frozen=True, slots=True)
class Operation:
    """One step of a routing.

    Operations are immutable values: an edit produces a new instance
    (see ``dataclasses.replace``), which keeps undo/redo simple.
    """

    label: str
    id: OperationId = field(default_factory=new_operation_id)
    description: str = ""
    estimated_duration: timedelta | None = None
    resource: str = ""
    images: tuple[ImageRef, ...] = ()
    duration_mode: DurationMode = DurationMode.MANUAL
    type_id: OperationTypeId = DEFAULT_OPERATION_TYPE_ID

    def __post_init__(self) -> None:
        if self.estimated_duration is not None and self.estimated_duration < timedelta(
            0
        ):
            raise ValueError("estimated_duration must not be negative")
