"""Tests for the images attached to operations."""

import struct
import zlib
from pathlib import Path

import pytest

from baby_plm.app import (
    AddOperation,
    Document,
    ImageFormat,
    InvalidImageError,
    add_operation_image,
    add_operation_images,
    cover_image,
    group_operations,
    image_format,
    image_ref,
    is_supported_image,
    move_operation_image,
    read_image_file,
    remove_operation_images,
)
from baby_plm.domain import Operation, OperationId, UnknownOperationError


def png(seed: int = 0) -> bytes:
    """A valid 1x1 PNG whose pixel depends on ``seed``."""

    def chunk(kind: bytes, payload: bytes) -> bytes:
        body = kind + payload
        return (
            struct.pack(">I", len(payload)) + body + struct.pack(">I", zlib.crc32(body))
        )

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    pixels = zlib.compress(bytes([0, seed % 256, 0, 0]))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", pixels)
        + chunk(b"IEND", b"")
    )


CUT = Operation("Cut")
OTHER = Operation("Other")


@pytest.fixture
def document() -> Document:
    document = Document.new()
    document.undo_stack.push(AddOperation(CUT))
    document.undo_stack.set_clean()
    return document


def images(document: Document, operation_id: OperationId = CUT.id) -> tuple[str, ...]:
    return document.project.get_operation(operation_id).images


def count_changes(document: Document) -> list[None]:
    """List growing by one at every change notified by the document."""
    changes: list[None] = []
    document.subscribe(lambda: changes.append(None))
    return changes


# Formats


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (png(), ImageFormat.PNG),
        (b"\xff\xd8\xff\xe0rest", ImageFormat.JPEG),
        (b"GIF89a...", ImageFormat.GIF),
        (b"GIF87a...", ImageFormat.GIF),
        (b"BM" + bytes(20), ImageFormat.BMP),
        (b"RIFF\x00\x00\x00\x00WEBPVP8 ", ImageFormat.WEBP),
        (b"", None),
        (b"BM", None),
        (b"%PDF-1.7", None),
        (b"RIFF\x00\x00\x00\x00WAVE", None),
    ],
)
def test_image_format(data: bytes, expected: ImageFormat | None) -> None:
    assert image_format(data) is expected
    assert is_supported_image(data) is (expected is not None)


def test_image_ref_depends_on_content_and_format() -> None:
    ref = image_ref(png(1))

    assert ref.endswith(".png")
    assert ref == image_ref(png(1))
    assert ref != image_ref(png(2))


def test_image_ref_rejects_invalid_data() -> None:
    with pytest.raises(InvalidImageError):
        image_ref(b"not an image")


def test_read_image_file(tmp_path: Path) -> None:
    image = tmp_path / "shot.png"
    image.write_bytes(png())
    text = tmp_path / "notes.txt"
    text.write_text("hello")

    assert read_image_file(image) == png()
    with pytest.raises(InvalidImageError):
        read_image_file(text)
    with pytest.raises(OSError):
        read_image_file(tmp_path / "missing.png")


# Adding


def test_add_image_stores_bytes_and_appends_ref(document: Document) -> None:
    ref = add_operation_image(document, CUT.id, png())

    assert images(document) == (ref,)
    assert document.images[ref] == png()
    assert document.undo_stack.undo_text == "Ajouter une image"
    assert document.is_modified


def test_add_several_images_is_one_history_entry(document: Document) -> None:
    refs = add_operation_images(document, CUT.id, [png(1), png(2)])

    assert images(document) == tuple(refs)
    assert document.undo_stack.undo_text == "Ajouter des images"
    document.undo_stack.undo()
    assert images(document) == ()


def test_add_appends_after_existing_images(document: Document) -> None:
    first = add_operation_image(document, CUT.id, png(1))
    second = add_operation_image(document, CUT.id, png(2))

    assert images(document) == (first, second)


def test_add_same_image_twice_records_nothing(document: Document) -> None:
    add_operation_image(document, CUT.id, png())
    changes = count_changes(document)

    add_operation_image(document, CUT.id, png())
    add_operation_images(document, CUT.id, [png(), png()])

    assert len(images(document)) == 1
    assert changes == []


def test_add_invalid_image_changes_nothing(document: Document) -> None:
    with pytest.raises(InvalidImageError):
        add_operation_images(document, CUT.id, [png(), b"garbage"])

    assert images(document) == ()
    assert dict(document.images) == {}
    assert not document.is_modified


def test_add_to_unknown_operation_raises(document: Document) -> None:
    with pytest.raises(UnknownOperationError):
        add_operation_image(document, Operation("Other").id, png())


def test_same_image_on_two_operations_is_stored_once(document: Document) -> None:
    weld = Operation("Weld")
    document.undo_stack.push(AddOperation(weld))

    ref = add_operation_image(document, CUT.id, png())
    assert add_operation_image(document, weld.id, png()) == ref

    assert list(document.images) == [ref]


# Removing and moving


def test_remove_image_is_undoable(document: Document) -> None:
    first, second = add_operation_images(document, CUT.id, [png(1), png(2)])

    remove_operation_images(document, CUT.id, [first])

    assert images(document) == (second,)
    assert document.undo_stack.undo_text == "Retirer l'image"
    assert first in document.images  # kept for undo
    document.undo_stack.undo()
    assert images(document) == (first, second)


def test_remove_several_images(document: Document) -> None:
    refs = add_operation_images(document, CUT.id, [png(1), png(2), png(3)])

    remove_operation_images(document, CUT.id, refs[:2])

    assert images(document) == (refs[2],)
    assert document.undo_stack.undo_text == "Retirer les images"


def test_remove_unknown_image_records_nothing(document: Document) -> None:
    add_operation_image(document, CUT.id, png(1))
    changes = count_changes(document)

    remove_operation_images(document, CUT.id, [image_ref(png(2))])

    assert changes == []


def test_move_image(document: Document) -> None:
    a, b, c = add_operation_images(document, CUT.id, [png(1), png(2), png(3)])

    move_operation_image(document, CUT.id, c, 0)
    assert images(document) == (c, a, b)
    assert document.undo_stack.undo_text == "Déplacer l'image"

    move_operation_image(document, CUT.id, c, 99)
    assert images(document) == (a, b, c)

    changes = count_changes(document)
    move_operation_image(document, CUT.id, c, 2)
    assert changes == []


def test_cover_image_is_the_first_one(document: Document) -> None:
    assert cover_image(document.project, CUT.id) is None

    a, b = add_operation_images(document, CUT.id, [png(1), png(2)])
    assert cover_image(document.project, CUT.id) == a

    move_operation_image(document, CUT.id, b, 0)
    assert cover_image(document.project, CUT.id) == b


def test_cover_image_of_a_group(document: Document) -> None:
    document.undo_stack.push(AddOperation(OTHER))
    group = group_operations(document.undo_stack, [CUT.id, OTHER.id]).id
    assert cover_image(document.project, group) is None

    (inner,) = add_operation_images(document, OTHER.id, [png(7)])
    assert cover_image(document.project, group) == inner

    (own,) = add_operation_images(document, group, [png(8)])
    assert cover_image(document.project, group) == own


# Saving


def test_images_round_trip_through_save_and_open(
    document: Document, tmp_path: Path
) -> None:
    first, second = add_operation_images(document, CUT.id, [png(1), png(2)])

    document.save_as(tmp_path / "frame.bplm")
    reopened = Document.open(tmp_path / "frame.bplm")

    assert images(reopened) == (first, second)
    assert reopened.images[first] == png(1)
    assert reopened.images[second] == png(2)


def test_removed_images_are_not_saved(document: Document, tmp_path: Path) -> None:
    first, second = add_operation_images(document, CUT.id, [png(1), png(2)])
    remove_operation_images(document, CUT.id, [first])

    document.save_as(tmp_path / "frame.bplm")
    reopened = Document.open(tmp_path / "frame.bplm")

    assert dict(reopened.images) == {second: png(2)}


def test_undo_after_save_finds_the_removed_image(
    document: Document, tmp_path: Path
) -> None:
    ref = add_operation_image(document, CUT.id, png())
    remove_operation_images(document, CUT.id, [ref])
    document.save_as(tmp_path / "frame.bplm")

    document.undo_stack.undo()
    document.save()

    assert Document.open(tmp_path / "frame.bplm").images[ref] == png()
