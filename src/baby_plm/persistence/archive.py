"""Reading and writing ``.bplm`` files.

A ``.bplm`` file is a zip archive holding ``project.json`` (see
``serialization``) and the images of the operations, stored as
``images/<image ref>``.
"""

import io
import json
import os
import re
import zlib
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

from baby_plm.domain import ImageRef, Project
from baby_plm.persistence.errors import (
    InvalidArchiveError,
    InvalidJsonError,
    InvalidProjectContentError,
    MissingImageError,
    MissingProjectDataError,
)
from baby_plm.persistence.migration import JsonObject, migrate
from baby_plm.persistence.serialization import (
    project_from_dict,
    project_to_dict,
    referenced_images,
)

FILE_EXTENSION = ".bplm"
PROJECT_DATA_NAME = "project.json"
IMAGES_DIRECTORY = "images/"

StrPath = str | os.PathLike[str]

# Fixed timestamp: saving the same project twice gives the same bytes.
_ZIP_DATE_TIME = (1980, 1, 1, 0, 0, 0)
_ZIP_FILE_MODE = 0o644 << 16
_ARCHIVE_ERRORS = (BadZipFile, zlib.error, EOFError, NotImplementedError)


@dataclass(frozen=True, slots=True)
class LoadedProject:
    """A project read from a file, with the bytes of its images."""

    project: Project
    images: dict[ImageRef, bytes] = field(default_factory=dict)


# Saving


def save_project(
    path: StrPath, project: Project, images: Mapping[ImageRef, bytes]
) -> None:
    """Write the project and the images it references to ``path``.

    ``images`` must hold the bytes of every image referenced by an
    operation; images that no operation references are not written.
    The file is replaced atomically: on failure, an existing file is left
    untouched.
    """
    payload = _encode_json(project_to_dict(project))
    used_images = _select_images(project, images)
    _write_atomically(
        Path(path), lambda file: _write_archive(file, payload, used_images)
    )


def project_to_bytes(project: Project, images: Mapping[ImageRef, bytes]) -> bytes:
    """Content of a project file for the project, as ``save_project`` writes it.

    Used to carry operations through the clipboard.
    """
    payload = _encode_json(project_to_dict(project))
    buffer = io.BytesIO()
    _write_archive(buffer, payload, _select_images(project, images))
    return buffer.getvalue()


def _select_images(
    project: Project, images: Mapping[ImageRef, bytes]
) -> dict[ImageRef, bytes]:
    selected: dict[ImageRef, bytes] = {}
    for ref in referenced_images(project):
        if ref not in images:
            raise MissingImageError(ref)
        selected[ref] = images[ref]
    return selected


def _encode_json(data: JsonObject) -> bytes:
    text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def _write_archive(
    file: BinaryIO, payload: bytes, images: Mapping[ImageRef, bytes]
) -> None:
    with ZipFile(file, "w") as archive:
        _write_member(archive, PROJECT_DATA_NAME, payload)
        for ref, content in images.items():
            _write_member(archive, IMAGES_DIRECTORY + ref, content)


def _write_member(archive: ZipFile, name: str, content: bytes) -> None:
    info = ZipInfo(name, date_time=_ZIP_DATE_TIME)
    info.compress_type = ZIP_DEFLATED
    info.external_attr = _ZIP_FILE_MODE
    archive.writestr(info, content)


def _write_atomically(path: Path, write: Callable[[BinaryIO], None]) -> None:
    """Write to a temporary file next to ``path``, then rename it.

    Inside the document portal, the rename is not reliable: write in place.
    """
    if _is_in_document_portal(path):
        _write_in_place(path, write)
        return
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temporary.open("xb") as file:
            write(file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        with suppress(FileNotFoundError):
            temporary.unlink()
        raise


def _is_in_document_portal(path: Path) -> bool:
    """Tell whether ``path`` lies in an xdg document portal mount.

    The portal (a ``fuse.portal`` mount, usually ``$XDG_RUNTIME_DIR/doc``)
    only exposes the file chosen in the dialog: other files created next to
    it stay hidden temporaries named ``.xdp-*`` on disk, and renaming one
    onto the chosen file can leave it under that name.
    """
    absolute = path.absolute()
    return any(absolute.is_relative_to(mount) for mount in _document_portal_mounts())


def _document_portal_mounts() -> list[Path]:
    mounts = _mounts_of_type(_MOUNT_INFO, "fuse.portal")
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        mounts.append(Path(runtime_dir) / "doc")
    return mounts


_MOUNT_INFO = Path("/proc/self/mountinfo")


def _mounts_of_type(mount_info: Path, file_system: str) -> list[Path]:
    """Mount points of ``file_system`` listed in a ``mountinfo`` file."""
    try:
        lines = mount_info.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    mounts: list[Path] = []
    for line in lines:
        fields, separator, rest = line.partition(" - ")
        mount_fields = fields.split(" ")
        if not separator or len(mount_fields) < 5:
            continue
        if rest.split(" ", 1)[0] == file_system:
            mounts.append(Path(_unescape_mount_point(mount_fields[4])))
    return mounts


def _unescape_mount_point(text: str) -> str:
    """Decode the octal escapes (``\\040`` for a space) of ``mountinfo``."""
    return re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), text)


def _write_in_place(path: Path, write: Callable[[BinaryIO], None]) -> None:
    """Build the content in memory first, so that a failure while encoding
    leaves an existing file untouched."""
    buffer = io.BytesIO()
    write(buffer)
    with path.open("wb") as file:
        file.write(buffer.getvalue())
        file.flush()
        os.fsync(file.fileno())


# Loading


def load_project(path: StrPath) -> LoadedProject:
    """Read the project file at ``path``, migrating older format versions.

    Raises a ``ProjectFileError`` subclass if the file is not a valid
    project file; ``OSError`` if it cannot be read at all.
    """
    return _load_archive(path)


def project_from_bytes(data: bytes) -> LoadedProject:
    """Read a project from the content of a project file (``project_to_bytes``).

    Raises a ``ProjectFileError`` subclass if ``data`` is not a valid
    project file.
    """
    return _load_archive(io.BytesIO(data))


def _load_archive(file: StrPath | BinaryIO) -> LoadedProject:
    with _archive_errors(), ZipFile(file) as archive:
        project = project_from_dict(migrate(_read_project_data(archive)))
        images = {ref: _read_image(archive, ref) for ref in referenced_images(project)}
    return LoadedProject(project, images)


@contextmanager
def _archive_errors() -> Iterator[None]:
    try:
        yield
    except _ARCHIVE_ERRORS as error:
        raise InvalidArchiveError(f"Invalid or corrupted archive: {error}") from error


def _read_project_data(archive: ZipFile) -> JsonObject:
    if PROJECT_DATA_NAME not in archive.namelist():
        raise MissingProjectDataError(f"Missing {PROJECT_DATA_NAME} in archive")
    data = _decode_json(archive.read(PROJECT_DATA_NAME))
    if not isinstance(data, dict):
        raise InvalidProjectContentError(f"{PROJECT_DATA_NAME} must hold an object")
    return data


def _decode_json(payload: bytes) -> object:
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise InvalidJsonError(f"Invalid {PROJECT_DATA_NAME}: {error}") from error


def _read_image(archive: ZipFile, ref: ImageRef) -> bytes:
    name = IMAGES_DIRECTORY + ref
    if name not in archive.namelist():
        raise InvalidProjectContentError(f"Missing image in archive: {ref}")
    return archive.read(name)
