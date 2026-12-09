"""Ordered tree of the project's operations, for list views."""

from dataclasses import dataclass

from baby_plm.domain import OperationId, Project


@dataclass(frozen=True, slots=True)
class OperationTreeNode:
    """One operation of the tree, with the operations it contains."""

    id: OperationId
    type_prefix: str
    label: str
    children: tuple["OperationTreeNode", ...] = ()


def ordered_children(
    project: Project, parent_id: OperationId | None
) -> tuple[OperationId, ...]:
    """Children of a group (top-level operations for None), in list order.

    This is the single place deciding the order of the list: for now the
    order of the operations in the project, later the order of their codes.
    """
    return project.children_of(parent_id)


def operation_tree(project: Project) -> tuple[OperationTreeNode, ...]:
    """Top-level operations, each with its content nested at any depth."""
    return _subtrees(project, None)


def _subtrees(
    project: Project, parent_id: OperationId | None
) -> tuple[OperationTreeNode, ...]:
    return tuple(_node(project, o) for o in ordered_children(project, parent_id))


def _node(project: Project, operation_id: OperationId) -> OperationTreeNode:
    operation = project.operations[operation_id]
    prefix = project.get_operation_type(operation.type_id).prefix
    return OperationTreeNode(
        operation_id, prefix, operation.label, _subtrees(project, operation_id)
    )
