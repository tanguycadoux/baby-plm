"""User-facing texts, grouped here to be translated later."""

APP_NAME = "baby-plm"

MENU_FILE = "&Fichier"
MENU_EDIT = "&Édition"
MENU_VIEW = "&Affichage"

ACTION_NEW = "&Nouveau"
ACTION_OPEN = "&Ouvrir…"
ACTION_SAVE = "&Enregistrer"
ACTION_SAVE_AS = "Enregistrer &sous…"
ACTION_QUIT = "&Quitter"
ACTION_UNDO = "&Annuler"
ACTION_REDO = "&Rétablir"
ACTION_NEW_OPERATION = "Nouvelle &opération"
ACTION_DELETE = "&Supprimer"
ACTION_GROUP = "&Grouper"
ACTION_UNGROUP = "&Dégrouper"
ACTION_DISSOLVE = "Dissoudre le &groupe"
ACTION_COLLAPSE = "&Replier le groupe"
ACTION_EXPAND = "Dé&plier le groupe"
ACTION_ZOOM_IN = "Zoom &avant"
ACTION_ZOOM_OUT = "Zoom a&rrière"
ACTION_FIT_ALL = "&Tout afficher"
ACTION_ACTUAL_SIZE = "Taille &réelle"

FILE_FILTER = "Projets baby-plm (*.bplm)"
DIALOG_OPEN_TITLE = "Ouvrir un projet"
DIALOG_SAVE_TITLE = "Enregistrer le projet"
UNSAVED_TITLE = "Modifications non enregistrées"
UNSAVED_MESSAGE = "« {name} » a été modifié. Enregistrer les modifications ?"
NEW_OPERATION_LABEL = "Nouvelle opération"
OPEN_ERROR_TITLE = "Impossible d'ouvrir le projet"
SAVE_ERROR_TITLE = "Impossible d'enregistrer le projet"
OPERATION_TREE_TITLE = "Opérations"
OPERATION_TREE_HEADERS = ("Type", "Libellé")


def window_title(document_name: str) -> str:
    """Window title; ``[*]`` is where Qt shows the modified marker."""
    return f"{document_name}[*] - {APP_NAME}"


def with_command(action: str, command_text: str) -> str:
    """Undo/redo label naming the command, e.g. « Annuler Déplacer… »."""
    return f"{action} {command_text}" if command_text else action


def group_size(count: int) -> str:
    """Number of operations in a collapsed group, e.g. « 3 op. »."""
    return f"{count} op."
