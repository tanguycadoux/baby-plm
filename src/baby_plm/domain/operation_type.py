"""Operation types: they give the prefix of the automatic operation codes."""

import re
from dataclasses import dataclass
from typing import Final, NewType
from uuid import uuid4

from baby_plm.domain.errors import InvalidOperationTypeNameError, InvalidPrefixError

OperationTypeId = NewType("OperationTypeId", str)

PREFIX_MAX_LENGTH: Final = 6
"""Maximum number of letters of a code prefix."""

_PREFIX_PATTERN: Final = re.compile(rf"[A-Z]{{1,{PREFIX_MAX_LENGTH}}}")


def new_operation_type_id() -> OperationTypeId:
    """Return a new, unique id for a custom operation type."""
    return OperationTypeId(str(uuid4()))


@dataclass(frozen=True, slots=True)
class OperationType:
    """Kind of operation, giving the prefix of its code (``OP``, ``ASM``...).

    The prefix is made of 1 to ``PREFIX_MAX_LENGTH`` uppercase ASCII
    letters: codes append digits and branch letters after it.
    """

    id: OperationTypeId
    name: str
    prefix: str

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise InvalidOperationTypeNameError(self.name)
        if not _PREFIX_PATTERN.fullmatch(self.prefix):
            raise InvalidPrefixError(self.prefix)


@dataclass(frozen=True, slots=True)
class RemovedOperationType:
    """A removed custom operation type, with what is needed to restore it."""

    operation_type: OperationType
    index: int
    """Position of the type among the custom types, in insertion order."""


FABRICATION: Final = OperationType(OperationTypeId("fabrication"), "Fabrication", "OP")
ASSEMBLY: Final = OperationType(OperationTypeId("assembly"), "Assemblage", "ASM")
LOGISTICS: Final = OperationType(OperationTypeId("logistics"), "Logistique", "LOG")

BUILT_IN_OPERATION_TYPES: Final = (FABRICATION, ASSEMBLY, LOGISTICS)
"""Types present in every project, in display order. Their ids are stable."""

DEFAULT_OPERATION_TYPE_ID: Final = FABRICATION.id
"""Type of an operation unless stated otherwise."""


def is_built_in_operation_type(type_id: OperationTypeId) -> bool:
    """Whether the id is the one of a built-in type."""
    return any(t.id == type_id for t in BUILT_IN_OPERATION_TYPES)
