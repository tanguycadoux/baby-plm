"""Images illustrating an operation (screenshots, photos, drawings).

The bytes of an image are kept in the document's image store under a
reference derived from their content; the operation only holds the
reference. Adding or removing images is one ``UpdateOperation``, so it
is undone like any other edit. The store keeps every image added during
the session, so that undo and redo always find their bytes; saving only
writes the images still referenced by an operation.

Images are recognized by their first bytes (PNG, JPEG, GIF, BMP, WebP);
decoding them is left to the interface.
"""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import replace
from enum import Enum
from pathlib import Path

from baby_plm.app.commands import UpdateOperation
from baby_plm.app.document import Document
from baby_plm.domain import ImageRef, OperationId, Project

ADD_IMAGE_TEXT = "Ajouter une image"
ADD_IMAGES_TEXT = "Ajouter des images"
REMOVE_IMAGE_TEXT = "Retirer l'image"
REMOVE_IMAGES_TEXT = "Retirer les images"
MOVE_IMAGE_TEXT = "Déplacer l'image"

_DIGEST_LENGTH = 32  # hexadecimal digits of the content hash kept in a ref


class ImageFormat(Enum):
    """Supported image formats; the value is the file extension of a ref."""

    PNG = "png"
    JPEG = "jpg"
    GIF = "gif"
    BMP = "bmp"
    WEBP = "webp"


class InvalidImageError(ValueError):
    """Data that is not an image in a supported format."""


def image_format(data: bytes) -> ImageFormat | None:
    """Format of the image ``data``, recognized by its signature, if any."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ImageFormat.PNG
    if data.startswith(b"\xff\xd8\xff"):
        return ImageFormat.JPEG
    if data.startswith((b"GIF87a", b"GIF89a")):
        return ImageFormat.GIF
    if data.startswith(b"BM") and len(data) > 14:
        return ImageFormat.BMP
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return ImageFormat.WEBP
    return None


def is_supported_image(data: bytes) -> bool:
    """Whether ``data`` is an image that can be attached to an operation."""
    return image_format(data) is not None


def read_image_file(path: Path) -> bytes:
    """Bytes of the image file at ``path``.

    Raises ``InvalidImageError`` if it is not a supported image, and
    ``OSError`` if it cannot be read.
    """
    data = path.read_bytes()
    if not is_supported_image(data):
        raise InvalidImageError(f"Not a supported image: {path.name}")
    return data


def image_ref(data: bytes) -> ImageRef:
    """Reference of the image ``data``: hash of its content and extension.

    The same image always gets the same reference, so it is stored once
    even when it illustrates several operations. Raises
    ``InvalidImageError`` if ``data`` is not a supported image.
    """
    image_type = image_format(data)
    if image_type is None:
        raise InvalidImageError("Unsupported or invalid image data")
    digest = hashlib.sha256(data).hexdigest()[:_DIGEST_LENGTH]
    return ImageRef(f"{digest}.{image_type.value}")


def add_operation_images(
    document: Document, operation_id: OperationId, images: Sequence[bytes]
) -> list[ImageRef]:
    """Append the images to the operation, as one history entry.

    Return their references, in order. An image the operation already
    shows is not added twice. Nothing is changed when one of the images
    is invalid (``InvalidImageError``) or when there is nothing new to add.
    """
    refs = [image_ref(data) for data in images]
    operation = document.project.get_operation(operation_id)
    new_refs = [r for r in dict.fromkeys(refs) if r not in operation.images]
    if new_refs:
        for ref, data in zip(refs, images, strict=True):
            document.store_image(ref, data)
        text = ADD_IMAGE_TEXT if len(new_refs) == 1 else ADD_IMAGES_TEXT
        updated = replace(operation, images=operation.images + tuple(new_refs))
        document.undo_stack.push(UpdateOperation(updated, text))
    return refs


def add_operation_image(
    document: Document, operation_id: OperationId, data: bytes
) -> ImageRef:
    """Append one image to the operation (see ``add_operation_images``)."""
    return add_operation_images(document, operation_id, [data])[0]


def remove_operation_images(
    document: Document, operation_id: OperationId, refs: Iterable[ImageRef]
) -> None:
    """Remove the images from the operation, as one history entry.

    References the operation does not show are ignored; nothing is
    recorded if none is left. The bytes stay in the store for undo.
    """
    operation = document.project.get_operation(operation_id)
    removed = set(refs) & set(operation.images)
    if removed:
        kept = tuple(r for r in operation.images if r not in removed)
        text = REMOVE_IMAGE_TEXT if len(removed) == 1 else REMOVE_IMAGES_TEXT
        document.undo_stack.push(UpdateOperation(replace(operation, images=kept), text))


def move_operation_image(
    document: Document, operation_id: OperationId, ref: ImageRef, index: int
) -> None:
    """Move an image of the operation to ``index`` (clamped) in its images.

    Raises ``ValueError`` if the operation does not show ``ref``; nothing
    is recorded if the image is already there.
    """
    operation = document.project.get_operation(operation_id)
    images = list(operation.images)
    current = images.index(ref)
    images.insert(max(0, min(index, len(images) - 1)), images.pop(current))
    if tuple(images) != operation.images:
        updated = replace(operation, images=tuple(images))
        document.undo_stack.push(UpdateOperation(updated, MOVE_IMAGE_TEXT))


def cover_image(project: Project, operation_id: OperationId) -> ImageRef | None:
    """Image standing for the operation in the graph: its first one.

    A group without images of its own shows the first image found among
    its descendants, in project order. None if there is no image at all.
    """
    for candidate in (operation_id, *project.descendants_of(operation_id)):
        images = project.get_operation(candidate).images
        if images:
            return images[0]
    return None
