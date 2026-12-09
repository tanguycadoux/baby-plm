"""Base class of reversible commands, and macros grouping several of them."""

from abc import ABC, abstractmethod
from collections.abc import Sequence

from baby_plm.domain import Project


class Command(ABC):
    """A reversible change of a project.

    ``redo`` applies the change and ``undo`` reverts it; they are called
    alternately, starting with ``redo``. A command must leave the project
    unchanged when ``redo`` raises. Commands refer to operations by id and
    only keep immutable values, never references to mutable state.
    """

    @property
    @abstractmethod
    def text(self) -> str:
        """User-facing description, shown in the Edit menu (in French)."""

    @abstractmethod
    def redo(self, project: Project) -> None:
        """Apply the change to the project."""

    @abstractmethod
    def undo(self, project: Project) -> None:
        """Revert the change applied by the last ``redo``."""

    def merge_with(self, other: "Command") -> bool:
        """Absorb ``other``, already applied right after this command.

        Return whether the merge happened: ``other`` is then dropped and
        undoing this command must revert both. Commands do not merge by
        default.
        """
        return False


class MacroCommand(Command):
    """Several commands applied and reverted as a single one."""

    def __init__(self, text: str, children: Sequence[Command]) -> None:
        self._text = text
        self._children = tuple(children)

    @property
    def text(self) -> str:
        return self._text

    @property
    def children(self) -> tuple[Command, ...]:
        """The grouped commands, in application order."""
        return self._children

    def redo(self, project: Project) -> None:
        for child in self._children:
            child.redo(project)

    def undo(self, project: Project) -> None:
        for child in reversed(self._children):
            child.undo(project)
