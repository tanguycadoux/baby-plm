"""Application main window: file and edit actions around the document."""

from collections.abc import Callable
from pathlib import Path
from typing import override

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QAction, QCloseEvent, QCursor, QGuiApplication, QKeySequence
from PySide6.QtWidgets import QMainWindow, QMenu, QWidget

from baby_plm.app import Document, RecentFiles
from baby_plm.domain import (
    OperationId,
    PresentationCycleError,
    PresentationStep,
    presentation_order,
)
from baby_plm.export import GraphPictures, export_presentation
from baby_plm.persistence import ProjectFileError
from baby_plm.ui import strings
from baby_plm.ui.camera_tour import CameraTourWindow
from baby_plm.ui.node_editor import NodeScene, NodeView
from baby_plm.ui.node_editor.scene import (
    COPY_SHORTCUT,
    CUT_SHORTCUT,
    DUPLICATE_SHORTCUT,
    GROUP_SHORTCUT,
    PASTE_SHORTCUT,
    UNGROUP_SHORTCUT,
)
from baby_plm.ui.operation_details import OperationDetailsDock
from baby_plm.ui.operation_tree import OperationTreeDock
from baby_plm.ui.operation_types_dialog import OperationTypesDialog
from baby_plm.ui.presentation_export import (
    SLIDE_TEXTS,
    graph_picture,
    minimap_pictures,
)
from baby_plm.ui.prompts import Prompts, QtPrompts, SaveChoice
from baby_plm.ui.recent_files import RecentFilesMenu, SettingsRecentFilesStore
from baby_plm.ui.slideshow import SlideshowOptions, SlideshowWindow
from baby_plm.ui.validation_warnings import ValidationWarningsDock

DEFAULT_SIZE = (1280, 800)
StandardKey = QKeySequence.StandardKey


class MainWindow(QMainWindow):
    """Top-level window hosting the project views."""

    def __init__(
        self,
        document: Document | None = None,
        prompts: Prompts | None = None,
        parent: QWidget | None = None,
        recent_files: RecentFiles | None = None,
    ) -> None:
        super().__init__(parent)
        self.resize(*DEFAULT_SIZE)
        self._prompts: Prompts = prompts or QtPrompts(self)
        self.recent_files = recent_files or RecentFiles(SettingsRecentFilesStore())
        self._document = Document.new()
        self._unsubscribe: Callable[[], None] = lambda: None
        self._slideshow_options = SlideshowOptions()
        self.slideshow: SlideshowWindow | None = None
        self.camera_tour: CameraTourWindow | None = None
        self.node_scene = NodeScene(self)
        self.node_view = NodeView(self.node_scene, self)
        self.setCentralWidget(self.node_view)
        self.operation_tree = OperationTreeDock(self.node_scene, self)
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, self.operation_tree)
        self.operation_details = OperationDetailsDock(
            self.node_scene, self._prompts, self
        )
        self.addDockWidget(
            Qt.DockWidgetArea.RightDockWidgetArea, self.operation_details
        )
        self.operation_tree.operations_selected.connect(
            self.operation_details.show_operations
        )
        self.operation_tree.operations_selected.connect(
            lambda _: self.node_view.center_on_selection()
        )
        self.validation_warnings = ValidationWarningsDock(self)
        self.addDockWidget(
            Qt.DockWidgetArea.LeftDockWidgetArea, self.validation_warnings
        )
        self.validation_warnings.warning_activated.connect(self.show_operations)
        self.node_scene.operation_activated.connect(self.open_operation_details)
        self._create_actions()
        self._create_menus()
        self._set_document(document or Document.new())

    @property
    def document(self) -> Document:
        return self._document

    # File actions

    def new_document(self) -> None:
        if self._confirm_discard_changes():
            self._set_document(Document.new())
            self.node_view.reset_zoom()
            self.node_view.centerOn(0, 0)

    def open_document(self) -> None:
        if not self._confirm_discard_changes():
            return
        path = self._prompts.ask_open_path()
        if path is not None:
            self._open(path)

    def open_recent_file(self, path: Path) -> None:
        """Open a recent file; forget it if it can no longer be opened."""
        if self._confirm_discard_changes() and not self._open(path):
            self.recent_files.remove(path)

    def _open(self, path: Path) -> bool:
        """Replace the document by the one at ``path``; return whether it opened."""
        try:
            document = Document.open(path)
        except (ProjectFileError, OSError) as error:
            self._prompts.show_error(strings.OPEN_ERROR_TITLE, str(error))
            return False
        self._set_document(document)
        self.node_view.fit_all()
        self.recent_files.add(path)
        return True

    def save_document(self) -> bool:
        """Save to the current file, or ask for one; return whether it was saved."""
        if self._document.path is None:
            return self.save_document_as()
        return self._try_save(self._document.save)

    def save_document_as(self) -> bool:
        """Ask for a file and save to it; return whether it was saved."""
        path = self._prompts.ask_save_path(self._document.path)
        if path is None:
            return False
        return self._try_save(lambda: self._document.save_as(path))

    # Project actions

    def edit_operation_types(self) -> None:
        """Open the operation types dialog; its changes go to the undo stack."""
        OperationTypesDialog(self._document.undo_stack, self).exec()

    def open_operation_details(self, operation_id: OperationId) -> None:
        """Select the operation alone and edit its label in the details panel."""
        self.node_scene.select_operations([operation_id])
        self.operation_details.show_operations([operation_id])
        self.operation_details.edit(operation_id)

    def show_operations(self, operation_ids: list[OperationId]) -> None:
        """Select the operations, show their details and scroll to them."""
        self.node_scene.select_operations(operation_ids)
        self.operation_details.show_operations(operation_ids)
        self.node_view.show_selection()

    # Presentation

    def start_slideshow(self) -> None:
        """Ask for the slideshow options, then present the project fullscreen."""
        options = self._prompts.ask_slideshow_options(self._slideshow_options)
        if options is None:
            return
        self._slideshow_options = options
        steps = self._presentation_steps(options, strings.SLIDESHOW_ERROR_TITLE)
        if steps is None:
            return
        slideshow = SlideshowWindow(
            self._document.project,
            self._document.images,
            steps,
            self.node_scene.item_outlines(),
            self,
        )
        slideshow.destroyed.connect(self._forget_slideshow)
        self.slideshow = slideshow
        slideshow.showFullScreen()

    def start_camera_tour(self) -> None:
        """Ask for the order, then present the project on the node view."""
        options = self._prompts.ask_camera_tour_options(self._slideshow_options)
        if options is None:
            return
        self._slideshow_options = options
        steps = self._presentation_steps(options, strings.CAMERA_TOUR_ERROR_TITLE)
        if steps is None:
            return
        tour = CameraTourWindow(
            self.node_scene,
            self._document.project,
            steps,
            self,
            images=self._document.images,
        )
        tour.destroyed.connect(self._forget_camera_tour)
        self.camera_tour = tour
        tour.showFullScreen()

    def export_powerpoint(self) -> None:
        """Ask for the order and a file, then write the presentation to it."""
        options = self._prompts.ask_export_options(self._slideshow_options)
        if options is None:
            return
        self._slideshow_options = options
        steps = self._presentation_steps(options, strings.PPTX_ERROR_TITLE)
        if steps is None:
            return
        path = self._prompts.ask_pptx_path(self._suggested_pptx_path())
        if path is None:
            return
        if path.suffix.lower() != strings.PPTX_EXTENSION:
            path = path.with_name(path.name + strings.PPTX_EXTENSION)
        project = self._document.project
        pictures = GraphPictures(
            graph_picture(self.node_scene),
            minimap_pictures(project, steps, self.node_scene.item_outlines()),
        )
        try:
            export_presentation(
                path,
                project,
                steps,
                self._document.images,
                Path(self._document.display_name).stem,
                SLIDE_TEXTS,
                pictures,
            )
        except OSError as error:
            self._prompts.show_error(strings.PPTX_ERROR_TITLE, str(error))

    def _presentation_steps(
        self, options: SlideshowOptions, error_title: str
    ) -> tuple[PresentationStep, ...] | None:
        """The steps to present, or None after telling why there are none."""
        try:
            steps = presentation_order(
                self._document.project,
                options.strategy,
                self.node_scene.displayed_positions(),
            )
        except PresentationCycleError:
            self._prompts.show_error(error_title, strings.SLIDESHOW_CYCLE)
            return None
        if not steps:
            self._prompts.show_error(error_title, strings.SLIDESHOW_EMPTY)
            return None
        return steps

    def _suggested_pptx_path(self) -> Path:
        """The project file with the PowerPoint extension, or its name alone."""
        path = self._document.path
        if path is not None:
            return path.with_suffix(strings.PPTX_EXTENSION)
        return Path(self._document.display_name + strings.PPTX_EXTENSION)

    def _forget_slideshow(self) -> None:
        self.slideshow = None

    def _forget_camera_tour(self) -> None:
        self.camera_tour = None

    # Qt events

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        if self._confirm_discard_changes():
            self._unsubscribe()
            self.node_scene.detach()
            self.operation_tree.detach()
            self.operation_details.detach()
            self.validation_warnings.detach()
            event.accept()
        else:
            event.ignore()

    # Setup

    def _create_actions(self) -> None:
        self.new_action = self._action(strings.ACTION_NEW, StandardKey.New)
        self.new_action.triggered.connect(self.new_document)
        self.open_action = self._action(strings.ACTION_OPEN, StandardKey.Open)
        self.open_action.triggered.connect(self.open_document)
        self.save_action = self._action(strings.ACTION_SAVE, StandardKey.Save)
        self.save_action.triggered.connect(self.save_document)
        self.save_as_action = self._action(strings.ACTION_SAVE_AS, StandardKey.SaveAs)
        self.save_as_action.triggered.connect(self.save_document_as)
        self.quit_action = self._action(strings.ACTION_QUIT, StandardKey.Quit)
        self.quit_action.triggered.connect(self.close)
        self.undo_action = self._action(strings.ACTION_UNDO, StandardKey.Undo)
        self.undo_action.triggered.connect(lambda: self._document.undo_stack.undo())
        self.redo_action = self._action(strings.ACTION_REDO, StandardKey.Redo)
        self.redo_action.setShortcuts(
            [QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")]
        )
        self.redo_action.triggered.connect(lambda: self._document.undo_stack.redo())
        self._create_editing_actions()
        self._create_view_actions()
        self.operation_types_action = QAction(strings.ACTION_OPERATION_TYPES, self)
        self.operation_types_action.triggered.connect(self.edit_operation_types)
        self.slideshow_action = self._action(
            strings.ACTION_SLIDESHOW, QKeySequence(Qt.Key.Key_F5)
        )
        self.slideshow_action.triggered.connect(self.start_slideshow)
        self.camera_tour_action = self._action(
            strings.ACTION_CAMERA_TOUR, QKeySequence("Shift+F5")
        )
        self.camera_tour_action.triggered.connect(self.start_camera_tour)
        self.export_pptx_action = QAction(strings.ACTION_EXPORT_PPTX, self)
        self.export_pptx_action.triggered.connect(self.export_powerpoint)

    def _create_editing_actions(self) -> None:
        """Actions on the node editor, active while it has the focus."""
        self.new_operation_action = self._view_action(
            strings.ACTION_NEW_OPERATION, QKeySequence(Qt.Key.Key_Insert)
        )
        self.new_operation_action.triggered.connect(self._create_operation)
        self.delete_action = self._view_action(
            strings.ACTION_DELETE, QKeySequence(QKeySequence.StandardKey.Delete)
        )
        self.delete_action.triggered.connect(self.node_scene.delete_selection)
        self._create_clipboard_actions()
        self.group_action = self._view_action(strings.ACTION_GROUP, GROUP_SHORTCUT)
        self.group_action.triggered.connect(self.node_scene.group_selection)
        self.ungroup_action = self._view_action(
            strings.ACTION_UNGROUP, UNGROUP_SHORTCUT
        )
        self.ungroup_action.triggered.connect(self.node_scene.ungroup_selection)
        self.node_scene.selectionChanged.connect(self._refresh_selection_actions)
        self._refresh_selection_actions()

    def _create_clipboard_actions(self) -> None:
        scene = self.node_scene
        self.cut_action = self._view_action(strings.ACTION_CUT, CUT_SHORTCUT)
        self.cut_action.triggered.connect(scene.cut_selection)
        self.copy_action = self._view_action(strings.ACTION_COPY, COPY_SHORTCUT)
        self.copy_action.triggered.connect(scene.copy_selection)
        self.paste_action = self._view_action(strings.ACTION_PASTE, PASTE_SHORTCUT)
        self.paste_action.triggered.connect(self.paste)
        self.duplicate_action = self._view_action(
            strings.ACTION_DUPLICATE, DUPLICATE_SHORTCUT
        )
        self.duplicate_action.triggered.connect(scene.duplicate_selection)
        QGuiApplication.clipboard().dataChanged.connect(self._refresh_paste_action)
        self._refresh_paste_action()

    def paste(self) -> None:
        """Paste at the mouse if it is over the node view, else next to the copies."""
        scene_position = self._mouse_scene_position()
        self.node_scene.paste(scene_position)
        self.node_view.setFocus()

    def _mouse_scene_position(self) -> QPointF | None:
        viewport = self.node_view.viewport()
        point = viewport.mapFromGlobal(QCursor.pos())
        if not viewport.rect().contains(point):
            return None
        return self.node_view.mapToScene(point)

    def _view_action(
        self, text: str, shortcut: QKeySequence | QKeySequence.StandardKey
    ) -> QAction:
        action = self._action(text, shortcut)
        action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.node_view.addAction(action)
        return action

    def _create_view_actions(self) -> None:
        view = self.node_view
        self.zoom_in_action = self._action(strings.ACTION_ZOOM_IN, StandardKey.ZoomIn)
        self.zoom_in_action.triggered.connect(view.zoom_in)
        self.zoom_out_action = self._action(
            strings.ACTION_ZOOM_OUT, StandardKey.ZoomOut
        )
        self.zoom_out_action.triggered.connect(view.zoom_out)
        self.fit_all_action = self._action(
            strings.ACTION_FIT_ALL, QKeySequence("Ctrl+0")
        )
        self.fit_all_action.triggered.connect(view.fit_all)
        self.actual_size_action = self._action(
            strings.ACTION_ACTUAL_SIZE, QKeySequence("Ctrl+1")
        )
        self.actual_size_action.triggered.connect(view.reset_zoom)

    def _action(
        self, text: str, shortcut: QKeySequence | QKeySequence.StandardKey
    ) -> QAction:
        action = QAction(text, self)
        action.setShortcut(shortcut)
        return action

    def _create_menus(self) -> None:
        file_menu = self._menu(strings.MENU_FILE)
        file_menu.addActions([self.new_action, self.open_action])
        self.recent_files_menu = RecentFilesMenu(self.recent_files, self)
        self.recent_files_menu.file_chosen.connect(self.open_recent_file)
        file_menu.addMenu(self.recent_files_menu)
        file_menu.addSeparator()
        file_menu.addActions([self.save_action, self.save_as_action])
        file_menu.addSeparator()
        file_menu.addAction(self.quit_action)
        edit_menu = self._menu(strings.MENU_EDIT)
        edit_menu.addActions([self.undo_action, self.redo_action])
        edit_menu.addSeparator()
        edit_menu.addActions([self.cut_action, self.copy_action, self.paste_action])
        edit_menu.addAction(self.duplicate_action)
        edit_menu.addSeparator()
        edit_menu.addActions([self.new_operation_action, self.delete_action])
        edit_menu.addSeparator()
        edit_menu.addActions([self.group_action, self.ungroup_action])
        project_menu = self._menu(strings.MENU_PROJECT)
        project_menu.addAction(self.operation_types_action)
        self.arrange_menu = self._menu(strings.MENU_ARRANGE)
        self.arrange_menu.aboutToShow.connect(self._fill_arrange_menu)
        presentation_menu = self._menu(strings.MENU_PRESENTATION)
        presentation_menu.addAction(self.slideshow_action)
        presentation_menu.addAction(self.camera_tour_action)
        presentation_menu.addAction(self.export_pptx_action)
        view_menu = self._menu(strings.MENU_VIEW)
        view_menu.addActions([self.zoom_in_action, self.zoom_out_action])
        view_menu.addSeparator()
        view_menu.addActions([self.fit_all_action, self.actual_size_action])
        view_menu.addSeparator()
        view_menu.addAction(self.operation_tree.toggleViewAction())
        view_menu.addAction(self.operation_details.toggleViewAction())
        view_menu.addAction(self.validation_warnings.toggleViewAction())

    def _fill_arrange_menu(self) -> None:
        self.arrange_menu.clear()
        self.node_scene.fill_arrange_menu(self.arrange_menu)

    def _menu(self, title: str) -> QMenu:
        menu = self.menuBar().addMenu(title)
        assert menu is not None
        return menu

    # Document state

    def _set_document(self, document: Document) -> None:
        self._unsubscribe()
        self._document = document
        self.node_scene.set_document(document)  # synced before the actions
        self.operation_tree.set_document(document)  # after the scene it follows
        self.operation_details.set_document(document)  # likewise
        self.validation_warnings.set_document(document)
        self._unsubscribe = document.subscribe(self._refresh)
        self._refresh()

    def _refresh(self) -> None:
        stack = self._document.undo_stack
        self.setWindowTitle(strings.window_title(self._document.display_name))
        self.setWindowModified(self._document.is_modified)
        self.undo_action.setEnabled(stack.can_undo)
        self.undo_action.setText(
            strings.with_command(strings.ACTION_UNDO, stack.undo_text)
        )
        self.redo_action.setEnabled(stack.can_redo)
        self.redo_action.setText(
            strings.with_command(strings.ACTION_REDO, stack.redo_text)
        )
        self._refresh_selection_actions()

    def _refresh_selection_actions(self) -> None:
        self.delete_action.setEnabled(self.node_scene.has_selection())
        can_copy = self.node_scene.can_copy_selection()
        for action in (self.cut_action, self.copy_action, self.duplicate_action):
            action.setEnabled(can_copy)
        selection = self.node_scene.selected_operation_ids()
        self.group_action.setEnabled(self.node_scene.can_group_selection())
        self.group_action.setText(self.node_scene.group_action_text(selection))
        self.ungroup_action.setEnabled(self.node_scene.can_ungroup_selection())
        self.ungroup_action.setText(self.node_scene.ungroup_action_text(selection))

    def _refresh_paste_action(self) -> None:
        self.paste_action.setEnabled(self.node_scene.can_paste())

    def _create_operation(self) -> None:
        """Insert on an arrow, or create at the mouse or at the view center.

        Over an arrow, the operation is inserted on it, under the mouse;
        else, with a single arrow selected, in its middle. Otherwise it is
        created at the mouse if it is over the node view, else at the view
        center.
        """
        position = self._mouse_scene_position()
        edge = None if position is None else self.node_scene.edge_at(position)
        if edge is not None:
            self.node_scene.insert_operation_on(edge, position)
            self.node_view.setFocus()
            return
        selected = self.node_scene.selected_edges()
        if len(selected) == 1:
            self.node_scene.insert_operation_on(selected[0])
            self.node_view.setFocus()
            return
        if position is None:
            center = self.node_view.viewport().rect().center()
            position = self.node_view.mapToScene(center)
        self.node_scene.create_operation_at(position)
        self.node_view.setFocus()

    def _confirm_discard_changes(self) -> bool:
        """Return whether the current document may be replaced or closed."""
        if not self._document.is_modified:
            return True
        choice = self._prompts.ask_save_changes(self._document.display_name)
        if choice is SaveChoice.SAVE:
            return self.save_document()
        return choice is SaveChoice.DISCARD

    def _try_save(self, save: Callable[[], None]) -> bool:
        try:
            save()
        except (ProjectFileError, OSError) as error:
            self._prompts.show_error(strings.SAVE_ERROR_TITLE, str(error))
            return False
        if self._document.path is not None:
            self.recent_files.add(self._document.path)
        return True


def _update_history_action(
    action: QAction, label: str, command_text: str, enabled: bool
) -> None:
    action.setEnabled(enabled)
    action.setText(strings.with_command(label, command_text))
