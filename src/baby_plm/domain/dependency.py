"""Precedence link between two operations."""

from dataclasses import dataclass

from baby_plm.domain.operation import OperationId


@dataclass(frozen=True, slots=True)
class Dependency:
    """``downstream`` can only start once ``upstream`` is finished."""

    upstream: OperationId
    downstream: OperationId

    def involves(self, operation_id: OperationId) -> bool:
        """Return whether the operation is one end of this dependency."""
        return operation_id in (self.upstream, self.downstream)
