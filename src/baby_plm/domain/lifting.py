"""Lifting links to the level where their ends are siblings.

A dependency only links siblings. When an end of a link sits deeper in
the hierarchy (after a grouping, or in a file written before this rule),
the link is *lifted*: it then links the ancestors of its two ends that
are siblings, just below their nearest common ancestor (or at top
level). The functions are generic over the id type, so that they also
serve the migration of raw file data; ``parent_of`` describes the
hierarchy, possibly a hypothetical one.
"""

from collections.abc import Callable, Hashable, Iterable

from baby_plm.domain.dependency import Dependency
from baby_plm.domain.project import Project


def lift_link[T: Hashable](
    upstream: T, downstream: T, parent_of: Callable[[T], T | None]
) -> tuple[T, T] | None:
    """Return the link between sibling ancestors of the two ends.

    Each end stands for itself or one of its ancestors. Return None when
    no such link exists: one end is the other or one of its ancestors.
    """
    upstream_path = _path_from_root(upstream, parent_of)
    downstream_path = _path_from_root(downstream, parent_of)
    common = 0
    for first, second in zip(upstream_path, downstream_path, strict=False):
        if first != second:
            break
        common += 1
    if common == len(upstream_path) or common == len(downstream_path):
        return None
    return upstream_path[common], downstream_path[common]


def lift_links[T: Hashable](
    links: Iterable[tuple[T, T]], parent_of: Callable[[T], T | None]
) -> list[tuple[T, T]]:
    """Lift every link, without duplicates, keeping their order.

    Links that cannot be lifted (see ``lift_link``) are dropped.
    """
    lifted: dict[tuple[T, T], None] = {}  # ordered set
    for upstream, downstream in links:
        link = lift_link(upstream, downstream, parent_of)
        if link is not None:
            lifted[link] = None
    return list(lifted)


def lift_dependencies(
    project: Project, dependencies: Iterable[Dependency]
) -> list[Dependency]:
    """Lift dependencies within the project's hierarchy, without duplicates."""
    links = lift_links(
        ((d.upstream, d.downstream) for d in dependencies), project.parent_of
    )
    return [Dependency(upstream, downstream) for upstream, downstream in links]


def _path_from_root[T: Hashable](
    node: T, parent_of: Callable[[T], T | None]
) -> list[T]:
    """The node's ancestors from the outermost one, then the node itself.

    A loop in the hierarchy (malformed data) stops the walk.
    """
    path = [node]
    parent = parent_of(node)
    while parent is not None and parent not in path:
        path.append(parent)
        parent = parent_of(parent)
    path.reverse()
    return path
