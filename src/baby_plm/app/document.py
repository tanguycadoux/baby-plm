"""The open document: a project, its images, its file and its history."""

from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType

from baby_plm.app.undo_stack import Listener, UndoStack
from baby_plm.domain import ImageRef, Project
from baby_plm.persistence import FILE_EXTENSION, load_project, save_project

UNTITLED_PROJECT_NAME = "Sans titre"


class Document:
    """State of the project being edited.

    Every change to the project goes through ``undo_stack``; the document
    tracks the file it belongs to and whether it changed since the last
    save. Opening and saving raise ``ProjectFileError`` or ``OSError``.
    """

    def __init__(
        self,
        project: Project,
        path: Path | None = None,
        images: Mapping[ImageRef, bytes] | None = None,
    ) -> None:
        self._undo_stack = UndoStack(project)
        self._path = path
        self._images = dict(images or {})

    @classmethod
    def new(cls) -> "Document":
        """Return an empty document that belongs to no file yet."""
        return cls(Project(UNTITLED_PROJECT_NAME))

    @classmethod
    def open(cls, path: Path) -> "Document":
        """Read the document stored at ``path``."""
        loaded = load_project(path)
        return cls(loaded.project, path, loaded.images)

    @property
    def project(self) -> Project:
        return self._undo_stack.project

    @property
    def undo_stack(self) -> UndoStack:
        return self._undo_stack

    @property
    def images(self) -> Mapping[ImageRef, bytes]:
        """Bytes of the images, by reference.

        The store holds the images of the opened file and every image
        added since, even those no operation references any more (undo may
        bring them back). Saving only writes the referenced ones.
        """
        return MappingProxyType(self._images)

    def store_image(self, ref: ImageRef, data: bytes) -> None:
        """Keep the bytes of the image ``ref``, to be saved with the project.

        Storing an image does not change the project: an operation must
        reference it through a command.
        """
        self._images[ref] = data

    @property
    def path(self) -> Path | None:
        """File the document belongs to, if it was opened or saved."""
        return self._path

    @property
    def display_name(self) -> str:
        """Name shown to the user: the file name, or a placeholder."""
        return self._path.name if self._path else UNTITLED_PROJECT_NAME

    @property
    def is_modified(self) -> bool:
        """Whether the project changed since it was opened or saved."""
        return not self._undo_stack.is_clean

    def save(self) -> None:
        """Write the document to its file."""
        if self._path is None:
            raise ValueError("The document has no file yet: use save_as")
        save_project(self._path, self.project, self._images)
        self._undo_stack.set_clean()

    def save_as(self, path: Path) -> None:
        """Write the document to ``path``, which becomes its file."""
        target = with_project_extension(path)
        save_project(target, self.project, self._images)
        self._path = target
        self._undo_stack.set_clean()

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        """Call ``listener`` after every change of the document state."""
        return self._undo_stack.subscribe(listener)


def with_project_extension(path: Path) -> Path:
    """Return ``path`` with the project file extension, added if missing."""
    if path.suffix.lower() == FILE_EXTENSION:
        return path
    return path.with_name(path.name + FILE_EXTENSION)
