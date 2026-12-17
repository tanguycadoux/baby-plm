"""List of the project files opened or saved recently."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

MAX_RECENT_FILES = 10


class RecentFilesStore(Protocol):
    """Where the list is kept between sessions (paths as text, newest first)."""

    def load(self) -> list[str]: ...

    def save(self, paths: list[str]) -> None: ...


class MemoryRecentFilesStore:
    """``RecentFilesStore`` kept in memory, for tests and as a fallback."""

    def __init__(self, paths: list[str] | None = None) -> None:
        self.paths = list(paths or [])

    def load(self) -> list[str]:
        return list(self.paths)

    def save(self, paths: list[str]) -> None:
        self.paths = list(paths)


def with_recent_file(paths: list[Path], path: Path, limit: int) -> list[Path]:
    """Return ``paths`` with ``path`` first, without duplicate, cut to ``limit``."""
    return [path, *(other for other in paths if other != path)][:limit]


class RecentFiles:
    """Recent project files, newest first, saved to ``store`` on every change.

    Paths are made absolute. Files that no longer exist are left out when
    the list is read.
    """

    def __init__(
        self,
        store: RecentFilesStore,
        limit: int = MAX_RECENT_FILES,
        exists: Callable[[Path], bool] = Path.is_file,
    ) -> None:
        self._store = store
        self._limit = limit
        self._exists = exists

    @property
    def paths(self) -> list[Path]:
        """Existing recent files, newest first; the others are forgotten."""
        stored = self._load()
        existing = [path for path in stored if self._exists(path)]
        if existing != stored:
            self._save(existing)
        return existing

    def add(self, path: Path) -> None:
        """Put ``path`` first, as the file just opened or saved."""
        self._save(with_recent_file(self._load(), path.absolute(), self._limit))

    def remove(self, path: Path) -> None:
        """Forget ``path``, e.g. a file that can no longer be opened."""
        target = path.absolute()
        self._save([other for other in self._load() if other != target])

    def clear(self) -> None:
        """Forget every recent file."""
        self._save([])

    def _load(self) -> list[Path]:
        paths: list[Path] = []
        for text in self._store.load():
            if text and Path(text) not in paths:
                paths.append(Path(text))
        return paths[: self._limit]

    def _save(self, paths: list[Path]) -> None:
        self._store.save([str(path) for path in paths])
