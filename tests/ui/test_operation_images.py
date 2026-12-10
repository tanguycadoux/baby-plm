"""Tests for the images of an operation in the details panel."""

from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QWheelEvent,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from baby_plm.app import AddOperation, Document, add_operation_images, image_ref
from baby_plm.domain import ImageRef, Operation, Position
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.operation_images import (
    REORDER_MIME_TYPE,
    ImageViewerDialog,
    OperationImagesWidget,
)
from tests.app.test_operation_images import png
from tests.ui.test_main_window import FakePrompts

CUT = Operation("Cut")
WELD = Operation("Weld")


def qimage(color: str, width: int = 40, height: int = 30) -> QImage:
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    return image


@pytest.fixture
def document() -> Document:
    document = Document.new()
    document.undo_stack.push(AddOperation(CUT, Position(0, 0)))
    document.undo_stack.push(AddOperation(WELD, Position(300, 0)))
    document.undo_stack.set_clean()
    return document


@pytest.fixture
def prompts() -> FakePrompts:
    return FakePrompts()


@pytest.fixture
def window(qtbot: QtBot, document: Document, prompts: FakePrompts) -> MainWindow:
    window = MainWindow(document, prompts)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.node_scene.select_operations([CUT.id])
    return window


@pytest.fixture
def images(window: MainWindow) -> OperationImagesWidget:
    return window.operation_details.images


def shown_refs(images: OperationImagesWidget) -> list[ImageRef]:
    return [
        images.list.item(row).data(Qt.ItemDataRole.UserRole)
        for row in range(images.list.count())
    ]


def cut_images(document: Document) -> tuple[ImageRef, ...]:
    return document.project.get_operation(CUT.id).images


def write_png(directory: Path, name: str, seed: int) -> Path:
    path = directory / name
    path.write_bytes(png(seed))
    return path


# Display


def test_images_are_shown_below_the_description(
    images: OperationImagesWidget, document: Document
) -> None:
    assert images.isVisible()
    assert images.list.count() == 0
    assert not images.remove_button.isEnabled()

    refs = add_operation_images(document, CUT.id, [png(1), png(2)])

    assert shown_refs(images) == refs
    assert not images.list.item(0).icon().isNull()


def test_images_follow_the_selection_and_undo(
    window: MainWindow, images: OperationImagesWidget, document: Document
) -> None:
    refs = add_operation_images(document, CUT.id, [png(1)])

    window.node_scene.select_operations([WELD.id])
    assert shown_refs(images) == []

    window.node_scene.select_operations([CUT.id])
    assert shown_refs(images) == refs

    document.undo_stack.undo()
    assert shown_refs(images) == []


def test_selection_is_kept_across_refreshes(
    images: OperationImagesWidget, document: Document
) -> None:
    first, _ = add_operation_images(document, CUT.id, [png(1), png(2)])
    images.list.item(0).setSelected(True)

    add_operation_images(document, CUT.id, [png(3)])

    assert images.list.selected_refs() == [first]


# Adding


def test_add_from_files(
    images: OperationImagesWidget,
    document: Document,
    prompts: FakePrompts,
    tmp_path: Path,
) -> None:
    prompts.image_paths = [
        write_png(tmp_path, "a.png", 1),
        write_png(tmp_path, "b.png", 2),
    ]

    images.add_button.click()

    assert cut_images(document) == (image_ref(png(1)), image_ref(png(2)))
    assert document.undo_stack.undo_text == "Ajouter des images"
    assert prompts.errors == []


def test_add_cancelled_changes_nothing(
    images: OperationImagesWidget, document: Document
) -> None:
    images.add_button.click()

    assert not document.is_modified


def test_invalid_files_are_reported_and_valid_ones_added(
    images: OperationImagesWidget,
    document: Document,
    prompts: FakePrompts,
    tmp_path: Path,
) -> None:
    notes = tmp_path / "notes.txt"
    notes.write_text("hello")
    prompts.image_paths = [
        notes,
        write_png(tmp_path, "a.png", 1),
        tmp_path / "missing.png",
    ]

    images.add_from_files()

    assert cut_images(document) == (image_ref(png(1)),)
    assert prompts.errors == ["Impossible d'ajouter l'image"]
    assert "notes.txt" in prompts.error_messages[0]
    assert "missing.png" in prompts.error_messages[0]


def test_paste_image_from_clipboard(
    images: OperationImagesWidget, document: Document
) -> None:
    QGuiApplication.clipboard().setImage(qimage("red"))

    images.paste_button.click()

    (ref,) = cut_images(document)
    assert ref.endswith(".png")
    assert QImage.fromData(document.images[ref]).size() == qimage("red").size()
    assert document.undo_stack.undo_text == "Ajouter une image"


def test_paste_image_file_from_clipboard(
    images: OperationImagesWidget, document: Document, tmp_path: Path
) -> None:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(write_png(tmp_path, "a.png", 4)))])
    QGuiApplication.clipboard().setMimeData(mime)

    images.paste()

    assert cut_images(document) == (image_ref(png(4)),)


def test_paste_without_image_is_reported(
    images: OperationImagesWidget, document: Document, prompts: FakePrompts
) -> None:
    QGuiApplication.clipboard().setText("just text")

    images.paste()

    assert cut_images(document) == ()
    assert prompts.error_messages == ["Le presse-papiers ne contient pas d'image."]


def test_ctrl_v_pastes_only_when_images_have_the_focus(
    window: MainWindow, images: OperationImagesWidget, document: Document
) -> None:
    window.activateWindow()
    QGuiApplication.clipboard().setImage(qimage("blue"))

    window.node_view.setFocus()
    QTest.keyClick(window.node_view, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert cut_images(document) == ()

    images.list.setFocus()
    QTest.keyClick(images.list, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier)
    assert len(cut_images(document)) == 1


def test_drop_image_files(
    images: OperationImagesWidget, document: Document, tmp_path: Path
) -> None:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(write_png(tmp_path, "a.png", 5)))])
    event = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )

    images.list.dropEvent(event)

    assert cut_images(document) == (image_ref(png(5)),)


def test_drop_image_files_reaches_the_list_through_its_viewport(
    images: OperationImagesWidget, document: Document, tmp_path: Path
) -> None:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(write_png(tmp_path, "b.png", 6)))])
    viewport = images.list.viewport()
    assert viewport.acceptDrops()
    enter = QDragEnterEvent(
        QPoint(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewport, enter)
    assert enter.isAccepted()

    drop = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewport, drop)

    assert cut_images(document) == (image_ref(png(6)),)


def test_drop_file_paths_given_as_plain_text(
    images: OperationImagesWidget, document: Document, tmp_path: Path
) -> None:
    uri = QUrl.fromLocalFile(str(write_png(tmp_path, "c.png", 7))).toString()
    mime = QMimeData()
    mime.setText(f"{uri}\n")
    viewport = images.list.viewport()
    enter = QDragEnterEvent(
        QPoint(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewport, enter)
    assert enter.isAccepted()

    drop = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewport, drop)

    assert cut_images(document) == (image_ref(png(7)),)


# Removing


def test_remove_selected_images(
    window: MainWindow, images: OperationImagesWidget, document: Document
) -> None:
    first, second, third = add_operation_images(
        document, CUT.id, [png(1), png(2), png(3)]
    )
    images.list.item(0).setSelected(True)
    images.list.item(2).setSelected(True)
    assert images.remove_button.isEnabled()

    images.remove_button.click()

    assert cut_images(document) == (second,)
    assert document.undo_stack.undo_text == "Retirer les images"
    assert shown_refs(images) == [second]
    window.undo_action.trigger()
    assert shown_refs(images) == [first, second, third]


def test_delete_key_removes_when_images_have_the_focus(
    window: MainWindow, images: OperationImagesWidget, document: Document
) -> None:
    window.activateWindow()
    add_operation_images(document, CUT.id, [png(1)])
    images.list.setFocus()
    images.list.setCurrentRow(0)

    QTest.keyClick(images.list, Qt.Key.Key_Delete)

    assert cut_images(document) == ()
    assert CUT.id in document.project.operations  # not the node editor's delete


# Enlarged view


def test_double_click_opens_the_enlarged_image(
    qtbot: QtBot, images: OperationImagesWidget, document: Document
) -> None:
    add_operation_images(document, CUT.id, [png(1)])
    QGuiApplication.clipboard().setImage(qimage("green", 2000, 1000))
    images.paste()
    item = images.list.item(1)
    rect = images.list.visualItemRect(item)

    QTest.mouseClick(
        images.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center()
    )
    QTest.mouseDClick(
        images.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center()
    )

    dialogs = [w for w in QApplication.topLevelWidgets() if w.isVisible()]
    viewer = next(w for w in dialogs if isinstance(w, ImageViewerDialog))
    qtbot.addWidget(viewer)
    assert viewer.windowTitle() == "Cut - image 2 sur 2"
    assert viewer.view.zoom < 1  # large image fitted to the window
    viewer.close()


def test_wheel_zooms_and_double_click_fits(
    qtbot: QtBot, images: OperationImagesWidget, document: Document
) -> None:
    QGuiApplication.clipboard().setImage(qimage("green", 2000, 1000))
    images.paste()
    viewer = images.open_image(cut_images(document)[0])
    assert viewer is not None
    qtbot.addWidget(viewer)
    qtbot.waitExposed(viewer)
    fitted = viewer.view.zoom
    center = QPointF(viewer.view.viewport().rect().center())

    wheel = QWheelEvent(
        center,
        viewer.view.mapToGlobal(center),
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(viewer.view.viewport(), wheel)
    assert viewer.view.zoom == pytest.approx(fitted * 1.25)

    QTest.mouseDClick(
        viewer.view.viewport(), Qt.MouseButton.LeftButton, pos=center.toPoint()
    )
    assert viewer.view.zoom == pytest.approx(fitted)


# Saving


def test_images_are_saved_and_shown_after_reopening(
    window: MainWindow, document: Document, prompts: FakePrompts, tmp_path: Path
) -> None:
    refs = add_operation_images(document, CUT.id, [png(1), png(2)])
    prompts.save_path = tmp_path / "frame.bplm"
    assert window.save_document()
    prompts.open_path = tmp_path / "frame.bplm"

    window.open_document()
    window.node_scene.select_operations([CUT.id])

    images = window.operation_details.images
    assert shown_refs(images) == refs
    assert window.document.images[refs[0]] == png(1)


# Reordering


def drop_thumbnail(
    images: OperationImagesWidget, ref: ImageRef, row: int | None
) -> None:
    """Drop the thumbnail of ``ref`` on the thumbnail at ``row`` (None: empty area)."""
    mime = QMimeData()
    mime.setData(REORDER_MIME_TYPE, ref.encode())
    if row is None:
        position = QPointF(images.list.viewport().width() - 2, images.list.height() - 2)
    else:
        position = QPointF(images.list.visualItemRect(images.list.item(row)).center())
    event = QDropEvent(
        position,
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    images.list.dropEvent(event)


def test_drag_a_thumbnail_onto_another_reorders(
    images: OperationImagesWidget, document: Document
) -> None:
    a, b, c = add_operation_images(document, CUT.id, [png(1), png(2), png(3)])

    drop_thumbnail(images, c, 0)

    assert cut_images(document) == (c, a, b)
    assert shown_refs(images) == [c, a, b]
    assert document.undo_stack.undo_text == "Déplacer l'image"

    document.undo_stack.undo()
    assert cut_images(document) == (a, b, c)


def test_drop_a_thumbnail_on_the_empty_area_puts_it_last(
    images: OperationImagesWidget, document: Document
) -> None:
    a, b = add_operation_images(document, CUT.id, [png(1), png(2)])

    drop_thumbnail(images, a, None)

    assert cut_images(document) == (b, a)


def test_drop_a_thumbnail_on_itself_records_nothing(
    images: OperationImagesWidget, document: Document
) -> None:
    a, _ = add_operation_images(document, CUT.id, [png(1), png(2)])
    document.undo_stack.set_clean()

    drop_thumbnail(images, a, 0)

    assert not document.is_modified
