"""Links deduced between a group's ports and its children.

A group is entered through its input port and left through its output
port. Its children without predecessor among their siblings start when
the group starts; the group is finished when its children without
successor are. These links follow from the graph: they are shown, never
recorded.
"""

from baby_plm.app.operation_tree import ordered_children
from baby_plm.domain import OperationId, Project


def group_port_links(
    project: Project, group_id: OperationId
) -> tuple[tuple[OperationId, ...], tuple[OperationId, ...]]:
    """Children linked to the group's input port, and to its output port.

    The first tuple lists the children without predecessor among their
    siblings, the second those without successor, both in the order of
    ``ordered_children``. A group without children gives two empty tuples.
    """
    children = ordered_children(project, group_id)
    members = set(children)
    has_predecessor: set[OperationId] = set()
    has_successor: set[OperationId] = set()
    for dependency in project.dependencies:
        if dependency.upstream in members and dependency.downstream in members:
            has_successor.add(dependency.upstream)
            has_predecessor.add(dependency.downstream)
    entries = tuple(c for c in children if c not in has_predecessor)
    exits = tuple(c for c in children if c not in has_successor)
    return entries, exits
