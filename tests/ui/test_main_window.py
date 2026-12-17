"""Tests for the main window, with faked dialogs."""

from dataclasses import dataclass, field
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCursor, QKeySequence
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from baby_plm.app import AddOperation, Document
from baby_plm.domain import Operation
from baby_plm.ui import strings
from baby_plm.ui.main_window import MainWindow
from baby_plm.ui.node_editor import style
from baby_plm.ui.operation_types_dialog import OperationTypesDialog
from baby_plm.ui.prompts import SaveChoice
from baby_plm.ui.slideshow import SlideshowOptions


@dataclass
class FakePrompts:
    """Scripted answers to the dialogs, recording what was asked."""

    save_choice: SaveChoice = SaveChoice.CANCEL
    open_path: Path | None = None
    save_path: Path | None = None
    image_paths: list[Path] = field(default_factory=list)
    save_questions: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    error_messages: list[str] = field(default_factory=list)
    slideshow_options: SlideshowOptions | None = None
    slideshow_questions: list[SlideshowOptions] = field(default_factory=list)
    export_options: SlideshowOptions | None = None
    camera_tour_options: SlideshowOptions | None = None
    pptx_path: Path | None = None
    pptx_suggestions: list[Path] = field(default_factory=list)

    def ask_save_changes(self, document_name: str) -> SaveChoice:
        self.save_questions.append(document_name)
        return self.save_choice

    def ask_open_path(self) -> Path | None:
        return self.open_path

    def ask_save_path(self, suggested: Path | None) -> Path | None:
        return self.save_path

    def ask_image_paths(self) -> list[Path]:
        return self.image_paths

    def show_error(self, title: str, message: str) -> None:
        self.errors.append(title)
        self.error_messages.append(message)

    def ask_slideshow_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None:
        self.slideshow_questions.append(current)
        return self.slideshow_options

    def ask_camera_tour_options(
        self, current: SlideshowOptions
    ) -> SlideshowOptions | None:
        self.slideshow_questions.append(current)
        return self.camera_tour_options

    def ask_export_options(self, current: SlideshowOptions) -> SlideshowOptions | None:
        self.slideshow_questions.append(current)
        return self.export_options

    def ask_pptx_path(self, suggested: Path) -> Path | None:
        self.pptx_suggestions.append(suggested)
        return self.pptx_path


@pytest.fixture
def prompts() -> FakePrompts:
    return FakePrompts()


@pytest.fixture
def window(qtbot: QtBot, prompts: FakePrompts) -> MainWindow:
    window = MainWindow(prompts=prompts)
    qtbot.addWidget(window)
    return window


def modify(window: MainWindow) -> Operation:
    operation = Operation("Cut")
    window.document.undo_stack.push(AddOperation(operation))
    return operation


def saved_file(tmp_path: Path) -> Path:
    document = Document.new()
    document.undo_stack.push(AddOperation(Operation("Weld")))
    document.save_as(tmp_path / "saved.bplm")
    return tmp_path / "saved.bplm"


# Title and history actions


def test_new_window_shows_untitled_unmodified_document(window: MainWindow) -> None:
    assert window.windowTitle() == "Sans titre[*] - baby-plm"
    assert not window.isWindowModified()
    assert not window.undo_action.isEnabled()
    assert not window.redo_action.isEnabled()


def test_change_marks_window_modified_and_enables_undo(window: MainWindow) -> None:
    modify(window)

    assert window.isWindowModified()
    assert window.undo_action.isEnabled()
    assert window.undo_action.text() == "&Annuler Ajouter l'opération"


def test_undo_and_redo_actions(window: MainWindow) -> None:
    modify(window)

    window.undo_action.trigger()

    assert not window.isWindowModified()
    assert window.redo_action.isEnabled()
    assert window.redo_action.text() == "&Rétablir Ajouter l'opération"

    window.redo_action.trigger()

    assert window.isWindowModified()


def test_redo_has_both_usual_shortcuts(window: MainWindow) -> None:
    assert set(window.redo_action.shortcuts()) == {
        QKeySequence("Ctrl+Y"),
        QKeySequence("Ctrl+Shift+Z"),
    }


# Save


def test_save_untitled_asks_for_a_file(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    modify(window)
    prompts.save_path = tmp_path / "frame"

    assert window.save_document()

    assert window.document.path == tmp_path / "frame.bplm"
    assert window.windowTitle() == "frame.bplm[*] - baby-plm"
    assert not window.isWindowModified()


def test_cancelled_save_dialog_saves_nothing(
    window: MainWindow, prompts: FakePrompts
) -> None:
    modify(window)

    assert not window.save_document()

    assert window.isWindowModified()


def test_save_error_is_reported(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    modify(window)
    prompts.save_path = tmp_path / "missing-dir" / "frame.bplm"

    assert not window.save_document()

    assert prompts.errors == ["Impossible d'enregistrer le projet"]
    assert window.isWindowModified()


# New and open


def test_new_without_changes_asks_nothing(
    window: MainWindow, prompts: FakePrompts
) -> None:
    previous = window.document

    window.new_document()

    assert prompts.save_questions == []
    assert window.document is not previous


def test_new_with_changes_cancelled_keeps_document(
    window: MainWindow, prompts: FakePrompts
) -> None:
    modify(window)
    previous = window.document

    window.new_document()

    assert prompts.save_questions == ["Sans titre"]
    assert window.document is previous


def test_new_with_changes_discarded(window: MainWindow, prompts: FakePrompts) -> None:
    modify(window)
    prompts.save_choice = SaveChoice.DISCARD

    window.new_document()

    assert window.document.project.operations == {}
    assert not window.isWindowModified()


def test_new_with_changes_saved_first(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    operation = modify(window)
    prompts.save_choice = SaveChoice.SAVE
    prompts.save_path = tmp_path / "frame.bplm"

    window.new_document()

    assert window.document.path is None
    assert operation.id in Document.open(tmp_path / "frame.bplm").project.operations


def test_new_is_cancelled_when_save_fails(
    window: MainWindow, prompts: FakePrompts
) -> None:
    modify(window)
    previous = window.document
    prompts.save_choice = SaveChoice.SAVE  # no save path given: save is cancelled

    window.new_document()

    assert window.document is previous


def test_open_file(window: MainWindow, prompts: FakePrompts, tmp_path: Path) -> None:
    prompts.open_path = saved_file(tmp_path)

    window.open_document()

    assert window.document.path == tmp_path / "saved.bplm"
    assert len(window.document.project.operations) == 1
    assert window.windowTitle() == "saved.bplm[*] - baby-plm"
    assert not window.isWindowModified()


def test_open_invalid_file_reports_error(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    previous = window.document
    prompts.open_path = tmp_path / "broken.bplm"
    prompts.open_path.write_bytes(b"not a zip")

    window.open_document()

    assert prompts.errors == ["Impossible d'ouvrir le projet"]
    assert window.document is previous


def test_history_actions_follow_the_new_document(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    prompts.open_path = saved_file(tmp_path)
    window.open_document()

    modify(window)

    assert window.isWindowModified()
    assert window.undo_action.isEnabled()


# Recent files


def recent_entries(window: MainWindow) -> list[str]:
    menu = window.recent_files_menu
    menu.rebuild()
    return [a.text() for a in menu.actions() if not a.isSeparator()]


def test_recent_files_menu_is_under_open(window: MainWindow) -> None:
    file_menu = window.menuBar().actions()[0].menu()
    assert file_menu is not None
    actions = file_menu.actions()  # type: ignore[attr-defined]

    index = actions.index(window.open_action)
    assert actions[index + 1].menu() is window.recent_files_menu
    assert window.recent_files_menu.title() == "Fichiers &récents"


def test_recent_files_menu_starts_empty(window: MainWindow) -> None:
    assert recent_entries(window) == ["Aucun fichier récent", "&Vider la liste"]
    assert not window.recent_files_menu.clear_action.isEnabled()


def test_opened_file_becomes_recent(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    prompts.open_path = saved_file(tmp_path)

    window.open_document()

    assert window.recent_files.paths == [prompts.open_path]
    assert recent_entries(window) == [
        f"&1 saved.bplm ({tmp_path})",
        "&Vider la liste",
    ]


def test_saved_file_becomes_recent(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    prompts.save_path = tmp_path / "new"

    window.save_document()

    assert window.recent_files.paths == [tmp_path / "new.bplm"]


def test_failed_open_is_not_recent(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    prompts.open_path = tmp_path / "broken.bplm"
    prompts.open_path.write_bytes(b"not a zip")

    window.open_document()

    assert window.recent_files.paths == []


def test_choosing_a_recent_file_opens_it(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    path = saved_file(tmp_path)
    window.recent_files.add(path)
    window.recent_files_menu.rebuild()

    window.recent_files_menu.actions()[0].trigger()

    assert window.document.path == path
    assert len(window.document.project.operations) == 1


def test_recent_file_asks_to_save_changes_first(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    path = saved_file(tmp_path)
    previous = window.document
    modify(window)

    window.open_recent_file(path)

    assert prompts.save_questions == ["Sans titre"]
    assert window.document is previous


def test_unreadable_recent_file_is_reported_and_forgotten(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    path = tmp_path / "broken.bplm"
    path.write_bytes(b"not a zip")
    window.recent_files.add(path)

    window.open_recent_file(path)

    assert prompts.errors == ["Impossible d'ouvrir le projet"]
    assert window.recent_files.paths == []


def test_clear_recent_files(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    window.recent_files.add(saved_file(tmp_path))
    window.recent_files_menu.rebuild()

    window.recent_files_menu.clear_action.trigger()

    assert window.recent_files.paths == []
    assert recent_entries(window) == ["Aucun fichier récent", "&Vider la liste"]


def test_recent_files_are_kept_between_sessions(
    qtbot: QtBot, prompts: FakePrompts, tmp_path: Path
) -> None:
    path = saved_file(tmp_path)
    first = MainWindow(prompts=prompts)
    qtbot.addWidget(first)
    first.recent_files.add(path)

    second = MainWindow(prompts=prompts)
    qtbot.addWidget(second)

    assert second.recent_files.paths == [path]


def test_recent_file_entries_escape_ampersands() -> None:
    entry = strings.recent_file_entry(10, Path("/R&D/a&b.bplm"))

    assert entry == "10 a&&b.bplm (/R&&D)"


# Close


def test_close_with_changes_cancelled_keeps_window_open(
    window: MainWindow, prompts: FakePrompts
) -> None:
    window.show()
    modify(window)

    assert not window.close()
    assert window.isVisible()


def test_close_with_changes_discarded(window: MainWindow, prompts: FakePrompts) -> None:
    window.show()
    modify(window)
    prompts.save_choice = SaveChoice.DISCARD

    assert window.close()


# Node editor


def test_node_editor_is_the_central_widget(window: MainWindow) -> None:
    assert window.centralWidget() is window.node_view


def test_node_editor_shows_the_opened_document(
    window: MainWindow, prompts: FakePrompts, tmp_path: Path
) -> None:
    prompts.open_path = saved_file(tmp_path)

    window.open_document()

    assert window.node_scene.node_count == 1


def test_node_editor_follows_changes(window: MainWindow) -> None:
    operation = modify(window)

    assert window.node_scene.node(operation.id).operation == operation


def test_view_actions_change_the_zoom(window: MainWindow) -> None:
    window.zoom_in_action.trigger()
    assert window.node_view.zoom > 1

    window.actual_size_action.trigger()
    assert window.node_view.zoom == 1


# Editing actions


def test_new_operation_action_creates_a_selected_operation(window: MainWindow) -> None:
    window.new_operation_action.trigger()

    (operation_id,) = window.document.project.operations
    assert window.node_scene.selected_operation_ids() == [operation_id]
    assert window.isWindowModified()


def test_new_operation_action_uses_the_mouse_position_over_the_view(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.show()
    viewport = window.node_view.viewport()
    point = QPoint(40, 30)
    monkeypatch.setattr(QCursor, "pos", lambda: viewport.mapToGlobal(point))

    expected = window.node_view.mapToScene(point)

    window.new_operation_action.trigger()

    (position,) = window.document.project.positions.values()
    assert position.x == pytest.approx(expected.x() - style.NODE_WIDTH / 2)
    assert position.y == pytest.approx(expected.y() - style.NODE_HEIGHT / 2)


def test_new_operation_action_falls_back_to_the_view_center(
    window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    window.show()
    viewport = window.node_view.viewport()
    outside = viewport.mapToGlobal(QPoint(-50, -50))
    monkeypatch.setattr(QCursor, "pos", lambda: outside)

    center = window.node_view.mapToScene(viewport.rect().center())

    window.new_operation_action.trigger()

    (position,) = window.document.project.positions.values()
    assert position.x == pytest.approx(center.x() - style.NODE_WIDTH / 2)
    assert position.y == pytest.approx(center.y() - style.NODE_HEIGHT / 2)


def test_delete_action_follows_the_selection(window: MainWindow) -> None:
    assert not window.delete_action.isEnabled()

    window.new_operation_action.trigger()
    assert window.delete_action.isEnabled()

    window.delete_action.trigger()
    assert window.document.project.operations == {}
    assert not window.delete_action.isEnabled()


def test_editing_shortcuts_are_bound_to_the_node_editor(window: MainWindow) -> None:
    # Key presses cannot be delivered to an inactive window on the offscreen
    # platform: check the shortcut wiring instead.
    for action, key in (
        (window.delete_action, QKeySequence(QKeySequence.StandardKey.Delete)),
        (window.new_operation_action, QKeySequence(Qt.Key.Key_Insert)),
        (window.group_action, QKeySequence("Ctrl+G")),
        (window.ungroup_action, QKeySequence("Ctrl+Shift+G")),
        (window.cut_action, QKeySequence(QKeySequence.StandardKey.Cut)),
        (window.copy_action, QKeySequence(QKeySequence.StandardKey.Copy)),
        (window.paste_action, QKeySequence(QKeySequence.StandardKey.Paste)),
        (window.duplicate_action, QKeySequence("Ctrl+D")),
    ):
        assert action.shortcut() == key
        assert action.shortcutContext() == Qt.ShortcutContext.WidgetWithChildrenShortcut
        assert action in window.node_view.actions()


def test_group_and_ungroup_actions_follow_the_selection(window: MainWindow) -> None:
    scene = window.node_scene
    first, second = modify(window), modify(window)
    assert not window.group_action.isEnabled()
    assert not window.ungroup_action.isEnabled()

    scene.node(first.id).setSelected(True)
    scene.node(second.id).setSelected(True)
    assert window.group_action.isEnabled()
    assert not window.ungroup_action.isEnabled()

    window.group_action.trigger()
    project = window.document.project
    group = project.parent_of(first.id)
    assert group is not None
    assert project.children_of(group) == (first.id, second.id)
    assert not window.ungroup_action.isEnabled()  # the group is at top level

    scene.clearSelection()
    scene.node(first.id).setSelected(True)
    assert window.ungroup_action.isEnabled()

    window.ungroup_action.trigger()
    assert project.parent_of(first.id) is None
    assert project.children_of(group) == (second.id,)
    assert scene.selected_operation_ids() == [first.id]
    assert not window.ungroup_action.isEnabled()

    window.undo_action.trigger()
    assert project.parent_of(first.id) == group
    assert window.ungroup_action.isEnabled()


def test_group_actions_are_in_the_edit_menu(window: MainWindow) -> None:
    menu = window.menuBar().actions()[1].menu()
    assert menu is not None
    actions = menu.actions()  # type: ignore[attr-defined]

    assert window.group_action in actions
    assert window.ungroup_action in actions


def test_operation_types_action_is_in_the_project_menu(window: MainWindow) -> None:
    menu = window.menuBar().actions()[2].menu()
    assert menu is not None
    assert menu.title() == "&Projet"  # type: ignore[attr-defined]
    assert window.operation_types_action in menu.actions()  # type: ignore[attr-defined]


def test_operation_types_dialog_edits_the_document(window: MainWindow) -> None:
    def add_type_and_close() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, OperationTypesDialog)
        dialog.name_edit.setText("Contrôle")
        dialog.prefix_edit.setText("CTL")
        dialog.add_button.click()
        dialog.accept()

    QTimer.singleShot(0, add_type_and_close)
    window.operation_types_action.trigger()

    assert [t.prefix for t in window.document.project.custom_operation_types] == ["CTL"]
    assert window.undo_action.text() == "&Annuler Ajouter le type"
    window.undo_action.trigger()
    assert window.document.project.custom_operation_types == ()


def test_arrange_menu_follows_the_selection(window: MainWindow) -> None:
    window.node_scene.select_operations([])
    window.arrange_menu.aboutToShow.emit()
    actions = [a for a in window.arrange_menu.actions() if not a.isSeparator()]
    layout = (strings.ACTION_AUTOMATIC_LAYOUT, strings.ACTION_ORGANIZE)
    arranging = [a for a in actions if a.text() not in layout]
    assert arranging
    assert not any(a.isEnabled() for a in arranging)
