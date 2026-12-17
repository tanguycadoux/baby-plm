"""User-facing texts, grouped here to be translated later."""

from collections.abc import Sequence
from pathlib import Path

from baby_plm.app import (
    AddToGroupRefusal,
    LinkRefusal,
    ValidationWarning,
    WarnedOperation,
    WarningKind,
)

APP_NAME = "baby-plm"

MENU_FILE = "&Fichier"
MENU_EDIT = "&Édition"
MENU_VIEW = "&Affichage"

ACTION_NEW = "&Nouveau"
ACTION_OPEN = "&Ouvrir…"
MENU_RECENT_FILES = "Fichiers &récents"
ACTION_CLEAR_RECENT_FILES = "&Vider la liste"
NO_RECENT_FILES = "Aucun fichier récent"
ACTION_SAVE = "&Enregistrer"
ACTION_SAVE_AS = "Enregistrer &sous…"
ACTION_QUIT = "&Quitter"
ACTION_UNDO = "&Annuler"
ACTION_REDO = "&Rétablir"
ACTION_NEW_OPERATION = "Nouvelle &opération"
ACTION_INSERT_OPERATION = "&Insérer une opération"
ACTION_MAIN_LINK = "&Lien principal"
TIP_MAIN_LINK = (
    "En disposition automatique, garde les deux opérations sur la même ligne"
)
ACTION_DELETE = "&Supprimer"
ACTION_CUT = "Co&uper"
ACTION_COPY = "&Copier"
ACTION_PASTE = "C&oller"
ACTION_DUPLICATE = "D&upliquer"
ACTION_GROUP = "&Grouper"
ACTION_UNGROUP = "&Dégrouper"
ACTION_MAKE_GROUP = "&Transformer en groupe"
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
BUTTON_DONT_SAVE = "&Ne pas enregistrer"
NEW_OPERATION_LABEL = "Nouvelle opération"
OPEN_ERROR_TITLE = "Impossible d'ouvrir le projet"
SAVE_ERROR_TITLE = "Impossible d'enregistrer le projet"
OPERATION_TREE_TITLE = "Opérations"
OPERATION_TREE_HEADERS = ("Type", "Libellé")

# Validation warnings
WARNINGS_TITLE = "Avertissements"
NO_WARNINGS = "Aucun avertissement"

# Operation details
OPERATION_DETAILS_TITLE = "Détails de l'opération"
NO_OPERATION_SELECTED = "Aucune opération sélectionnée"
DETAILS_LABEL = "&Libellé :"
DETAILS_TYPE = "&Type :"
DETAILS_DURATION_MODE = "&Mode de durée :"
DETAILS_DURATION = "&Durée :"
DETAILS_DESCRIPTION = "D&escription :"
DURATION_MANUAL = "Saisie"
DURATION_COMPUTED = "Calculée"
DURATION_PLACEHOLDER = "Non renseignée"
DURATION_CYCLE = "Incalculable (cycle)"
WORK_TIME_CONVENTIONS = "1 j = 8 h, 1 sem = 5 j, 1 mois = 20 j (temps de travail)"
DURATION_EXAMPLES = (
    "Ex. : 45 (minutes), 1 h 30, 2,5 j, 1 sem 2 j, 1 mois\n" + WORK_TIME_CONVENTIONS
)
DURATION_HELP = (
    "Exemples : « 45 » (minutes), « 90 min », « 1 h 30 », « 1h30 », « 1,5 h », "
    "« 1:30 », « 5 j », « 2,5 j », « 1 j 4 h », « 2 sem », « 1 sem 2 j », "
    "« 1 mois ». Vide : pas de durée.\n" + WORK_TIME_CONVENTIONS + "."
)
DURATION_INVALID = "Durée invalide. " + DURATION_HELP
DURATION_COMPUTED_HELP = "Durée calculée à partir du contenu du groupe."

# Images of an operation
DETAILS_IMAGES = "&Images :"
IMAGE_ADD = "Ajouter…"
IMAGE_ADD_TOOLTIP = "Ajouter des images depuis des fichiers"
IMAGE_PASTE = "Coller"
IMAGE_PASTE_TOOLTIP = (
    "Coller l'image du presse-papiers (Ctrl+V dans la zone des images)"
)
IMAGE_REMOVE = "Retirer"
IMAGE_REMOVE_TOOLTIP = "Retirer les images sélectionnées (Suppr)"
IMAGE_OPEN = "Agrandir"
IMAGE_MOVE_BEFORE = "Déplacer avant"
IMAGE_MOVE_AFTER = "Déplacer après"
IMAGES_EMPTY_HINT = "Glisser des images ici, ou les coller (Ctrl+V)"
IMAGE_TOOLTIP = "Double-cliquer pour agrandir"
IMAGE_UNREADABLE_TOOLTIP = "Image illisible"
DIALOG_IMAGES_TITLE = "Ajouter des images"
IMAGE_FILE_FILTER = (
    "Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;Tous les fichiers (*)"
)
IMAGE_ERROR_TITLE = "Impossible d'ajouter l'image"
ERROR_CLIPBOARD_NO_IMAGE = "Le presse-papiers ne contient pas d'image."


def dropped_nothing(formats: list[str]) -> str:
    return (
        "Le dépôt ne contient ni image ni fichier image lisible "
        f"(formats reçus : {', '.join(formats) or 'aucun'})."
    )


IMAGE_VIEWER_HELP = "Molette : zoom, double-clic : ajuster à la fenêtre"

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


def recent_file_entry(index: int, path: Path) -> str:
    """Recent file in the menu, e.g. « &1 gamme.bplm (/home/moi/projets) ».

    The first nine entries get their number as keyboard accelerator.
    """
    name = path.name.replace("&", "&&")
    folder = str(path.parent).replace("&", "&&")
    number = f"&{index}" if index < 10 else str(index)
    return f"{number} {name} ({folder})"


def with_reason(action: str, reason: str) -> str:
    """Label of a refused action with its reason, e.g. « Grouper (…) »."""
    return f"{action} ({reason})" if reason else action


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


def operations_selected(count: int) -> str:
    """Placeholder of the details panel when several operations are selected."""
    return f"{count} opérations sélectionnées"


def unsupported_image_files(names: list[str]) -> str:
    """Error listing files that are not supported images."""
    listed = "\n".join(f"• {name}" for name in names)
    return (
        "Ces fichiers ne sont pas des images prises en charge "
        f"(PNG, JPEG, GIF, BMP, WebP) :\n{listed}"
    )


def unreadable_file(name: str, reason: str) -> str:
    """Error shown when a file cannot be read."""
    return f"Impossible de lire « {name} » : {reason}"


def image_viewer_title(index: int, count: int, label: str) -> str:
    """Title of the enlarged image, e.g. « Découpe - image 2 sur 3 »."""
    return f"{label} - image {index + 1} sur {count}"


# Links between operations
LINK_REFUSALS = {
    LinkRefusal.SELF: "Une opération ne peut pas dépendre d'elle-même",
    LinkRefusal.NESTED: "Un groupe ne peut pas être relié à son contenu",
    LinkRefusal.DUPLICATE: "Ces opérations sont déjà reliées",
    LinkRefusal.CYCLE: "Cette liaison créerait une boucle",
    LinkRefusal.NOT_SIBLINGS: (
        "Seules des opérations d'un même groupe peuvent être reliées"
    ),
}


def link_refusal(reason: LinkRefusal, groups: Sequence[str] = ()) -> str:
    """Why a dependency dragged in the node editor is refused.

    ``groups`` are the labels of the groups to link instead, for
    operations that are not siblings.
    """
    if reason is LinkRefusal.NOT_SIBLINGS:
        if len(groups) == 1:
            return f"Relier plutôt le groupe « {groups[0]} »"
        if groups:
            names = " et ".join(f"« {group} »" for group in groups)
            return f"Relier plutôt les groupes {names}"
    return LINK_REFUSALS[reason]


# Dropping operations into a group
ADD_TO_GROUP_REFUSALS = {
    AddToGroupRefusal.ALREADY_INSIDE: "Ces opérations sont déjà dans ce groupe",
    AddToGroupRefusal.NESTED: "Un groupe ne peut pas entrer dans son propre contenu",
    AddToGroupRefusal.DEPENDENCY: (
        "Une opération ne peut pas entrer dans un groupe auquel elle est reliée"
    ),
    AddToGroupRefusal.CYCLE: "Ses liaisons, remontées au groupe, créeraient une boucle",
}

# Grouping and leaving a group
GROUP_CYCLE = "ses liaisons, remontées au groupe, créeraient une boucle"
UNGROUP_CYCLE = "opération au milieu d'une chaîne du groupe : créerait une boucle"


def add_to_group_refusal(reason: AddToGroupRefusal) -> str:
    """Why operations dragged in the node editor cannot enter a group."""
    return ADD_TO_GROUP_REFUSALS[reason]


# Arrangement
MENU_ARRANGE = "&Disposition"
ACTION_AUTOMATIC_LAYOUT = "Disposition &automatique"
ACTION_ORGANIZE = "&Organiser"


def warnings_title(count: int) -> str:
    """Title of the warnings panel, with their number when there are some."""
    return f"{WARNINGS_TITLE} ({count})" if count else WARNINGS_TITLE


def warning_text(warning: ValidationWarning) -> str:
    """One warning, naming its operations, e.g. « Opération isolée : OP Peinture »."""
    names = ", ".join(_operation_name(o) for o in warning.operations)
    if warning.kind is WarningKind.CYCLE:
        return f"Boucle de dépendances : {names}"
    return f"Opération isolée : {names}"


def _operation_name(operation: WarnedOperation) -> str:
    return f"{operation.type_prefix} {operation.label}"


# Presentation
MENU_PRESENTATION = "Pré&sentation"
ACTION_SLIDESHOW = "&Diaporama…"
SLIDESHOW_TITLE = "Diaporama"
SLIDESHOW_OPTIONS_TITLE = "Lancer le diaporama"
SLIDESHOW_ORDER = "Ordre des étapes :"
SLIDESHOW_BY_BRANCH = (
    "Par &branche : chaque branche jusqu'à sa jonction, une opération par étape"
)
SLIDESHOW_BY_LEVEL = (
    "Par &niveau : les opérations prêtes en même temps sur une même étape"
)
SLIDESHOW_BREADCRUMB_SEPARATOR = " \u203a "  # single right-pointing angle
SLIDESHOW_ERROR_TITLE = "Impossible de lancer le diaporama"
SLIDESHOW_EMPTY = "Le projet ne contient aucune opération."
SLIDESHOW_CYCLE = (
    "Les dépendances forment un cycle : aucun ordre de présentation n'est"
    " possible. Corrigez d'abord les avertissements."
)
ACTION_CAMERA_TOUR = "&Parcours caméra…"
CAMERA_TOUR_TITLE = "Parcours caméra"
CAMERA_TOUR_OPTIONS_TITLE = "Lancer le parcours caméra"
CAMERA_TOUR_ERROR_TITLE = "Impossible de lancer le parcours caméra"
ACTION_EXPORT_PPTX = "&Exporter en PowerPoint…"
PPTX_OPTIONS_TITLE = "Exporter en PowerPoint"
PPTX_DIALOG_TITLE = "Exporter la présentation"
PPTX_FILE_FILTER = "Présentations PowerPoint (*.pptx)"
PPTX_EXTENSION = ".pptx"
PPTX_ERROR_TITLE = "Impossible d'exporter la présentation"
PPTX_SUMMARY_KIND = "Vue d'ensemble"


def slideshow_progress(position: int, count: int) -> str:
    """Progress through the slideshow, e.g. « 3 / 12 »."""
    return f"{position} / {count}"


def slideshow_group_kind(type_name: str, count: int) -> str:
    """Kind line of a group slide, e.g. « Assemblage · groupe de 3 opérations »."""
    operations = "opération" if count == 1 else "opérations"
    return f"{type_name} · groupe de {count} {operations}"
