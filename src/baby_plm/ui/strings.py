"""User-facing texts, grouped here to be translated later."""

from baby_plm.app import LinkRefusal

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

# Operation types
MENU_PROJECT = "&Projet"
ACTION_OPERATION_TYPES = "&Types d'opération…"
MENU_OPERATION_TYPE = "&Type"
OPERATION_TYPES_TITLE = "Types d'opération"
OPERATION_TYPES_HELP = (
    "Le préfixe donne le début du code des opérations. "
    "Les types de base ne sont pas modifiables."
)
COLUMN_TYPE_NAME = "Nom"
COLUMN_TYPE_PREFIX = "Préfixe"
TYPE_NAME_LABEL = "&Nom :"
TYPE_PREFIX_LABEL = "&Préfixe :"
TYPE_ADD = "&Ajouter"
TYPE_UPDATE = "&Modifier"
TYPE_REMOVE = "&Supprimer"
TYPE_CLOSE = "&Fermer"
BUILT_IN_TYPE_TOOLTIP = "Type de base, non modifiable"
ERROR_TYPE_NAME_EMPTY = "Le nom du type ne doit pas être vide."
ERROR_TYPE_PREFIX_INVALID = (
    "Le préfixe doit compter de 1 à {max_length} lettres majuscules, "
    "sans accent (A à Z)."
)
ERROR_TYPE_PREFIX_USED = (
    "Le préfixe « {prefix} » est déjà utilisé par le type « {name} »."
)
ERROR_TYPE_BUILT_IN = "Les types de base ne sont pas modifiables."
ERROR_TYPE_UNKNOWN = "Ce type n'existe plus."
ERROR_TYPE_GENERIC = "Modification impossible."


def window_title(document_name: str) -> str:
    """Window title; ``[*]`` is where Qt shows the modified marker."""
    return f"{document_name}[*] - {APP_NAME}"


def with_command(action: str, command_text: str) -> str:
    """Undo/redo label naming the command, e.g. « Annuler Déplacer… »."""
    return f"{action} {command_text}" if command_text else action


def group_size(count: int) -> str:
    """Number of operations in a collapsed group, e.g. « 3 op. »."""
    return f"{count} op."


def type_in_use(name: str, count: int) -> str:
    """Error shown when removing a type still given to operations."""
    operations = "une opération" if count == 1 else f"{count} opérations"
    return f"Le type « {name} » est encore utilisé par {operations}."


def type_entry(name: str, prefix: str) -> str:
    """Operation type in a menu, e.g. « Fabrication (OP) »."""
    return f"{name} ({prefix})"


# Links between operations
LINK_REFUSALS = {
    LinkRefusal.SELF: "Une opération ne peut pas dépendre d'elle-même",
    LinkRefusal.NESTED: "Un groupe ne peut pas être relié à son contenu",
    LinkRefusal.DUPLICATE: "Ces opérations sont déjà reliées",
    LinkRefusal.CYCLE: "Cette liaison créerait une boucle",
}


def link_refusal(reason: LinkRefusal) -> str:
    """Why a dependency dragged in the node editor is refused."""
    return LINK_REFUSALS[reason]
