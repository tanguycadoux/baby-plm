"""Undo/redo history of the commands applied to a project."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager

from baby_plm.app.command import Command, MacroCommand
from baby_plm.domain import Project

Listener = Callable[[], None]
"""Called after the history or the clean state changed."""


class UndoStackError(Exception):
    """The undo stack was used in a way it does not allow."""


class UndoStack:
    """History of the commands applied to one project.

    Every change of the project goes through ``push``. The stack tracks a
    clean point (the state of the last save) and notifies its listeners
    after each push, undo, redo and clean-state change.

    Macros may be nested: a nested macro becomes one command of the
    enclosing macro, and listeners are notified once, when the outermost
    macro closes.
    """

    def __init__(self, project: Project) -> None:
        self._project = project
        self._done: list[Command] = []
        self._undone: list[Command] = []  # top of the redo stack at the end
        self._clean_index: int | None = 0
        self._open_macros: list[list[Command]] = []
        self._listeners: list[Listener] = []

    @property
    def project(self) -> Project:
        """The project the commands are applied to."""
        return self._project

    # Commands

    def push(self, command: Command) -> None:
        """Apply the command and record it, dropping the redo history.

        If the command raises, it is not recorded and the project and the
        history are left unchanged.
        """
        command.redo(self._project)
        self._record(command)

    @contextmanager
    def macro(self, text: str) -> Iterator[None]:
        """Group the commands pushed in the block into one history entry.

        If the block raises, the commands already applied are undone and
        nothing is recorded. An empty macro records nothing.
        """
        children: list[Command] = []
        self._open_macros.append(children)
        try:
            yield
        except BaseException:
            self._open_macros.pop()
            MacroCommand(text, children).undo(self._project)
            raise
        self._open_macros.pop()
        if children:
            self._record(MacroCommand(text, children))

    # Undo / redo

    @property
    def can_undo(self) -> bool:
        """Whether there is a command to undo."""
        return bool(self._done)

    @property
    def can_redo(self) -> bool:
        """Whether there is a command to redo."""
        return bool(self._undone)

    @property
    def undo_text(self) -> str:
        """Text of the command ``undo`` would revert, or ``""``."""
        return self._done[-1].text if self._done else ""

    @property
    def redo_text(self) -> str:
        """Text of the command ``redo`` would apply, or ``""``."""
        return self._undone[-1].text if self._undone else ""

    def undo(self) -> None:
        """Revert the last applied command."""
        self._require_no_open_macro()
        if not self._done:
            raise UndoStackError("Nothing to undo")
        self._done[-1].undo(self._project)
        self._undone.append(self._done.pop())
        self._notify()

    def redo(self) -> None:
        """Apply again the last reverted command."""
        self._require_no_open_macro()
        if not self._undone:
            raise UndoStackError("Nothing to redo")
        self._undone[-1].redo(self._project)
        self._done.append(self._undone.pop())
        self._notify()

    # Clean state

    @property
    def is_clean(self) -> bool:
        """Whether the project is in the state marked by ``set_clean``."""
        return self._clean_index == len(self._done)

    def set_clean(self) -> None:
        """Mark the current state as clean, typically after a save."""
        self._require_no_open_macro()
        self._clean_index = len(self._done)
        self._notify()

    # Notifications

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Register a listener and return a function unregistering it."""
        self._listeners.append(listener)
        return lambda: self._unsubscribe(listener)

    # Helpers

    def _record(self, command: Command) -> None:
        if self._open_macros:
            _append_or_merge(self._open_macros[-1], command)
            return
        self._drop_redo_history()
        if not self._merge_into_top(command):
            self._done.append(command)
        self._notify()

    def _merge_into_top(self, command: Command) -> bool:
        if not self._done or self.is_clean:
            return False  # never alter the command at the clean point
        return self._done[-1].merge_with(command)

    def _drop_redo_history(self) -> None:
        self._undone.clear()
        if self._clean_index is not None and self._clean_index > len(self._done):
            self._clean_index = None  # the clean state can no longer be reached

    def _require_no_open_macro(self) -> None:
        if self._open_macros:
            raise UndoStackError("Not allowed while a macro is open")

    def _unsubscribe(self, listener: Listener) -> None:
        if listener in self._listeners:
            self._listeners.remove(listener)

    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()


def _append_or_merge(commands: list[Command], command: Command) -> None:
    if not commands or not commands[-1].merge_with(command):
        commands.append(command)
