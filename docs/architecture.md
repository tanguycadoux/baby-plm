# Architecture

> Proposition initiale, amenée à évoluer avec le jalon 1.

## Couches

```
src/baby_plm/
├── domain/        # Modèle métier pur : dataclasses, règles, validation
├── scheduling/    # Calculs de planning (fonctions pures sur le domaine)
├── persistence/   # Lecture / écriture des fichiers projet
├── export/        # Export vers d'autres formats (PowerPoint…)
├── app/           # Cas d'usage : commandes, annuler/rétablir, état du document ouvert
└── ui/            # PySide6 : fenêtres, vue nodale, vue GANTT, fiches
```

Règles de dépendance (une flèche signifie « peut importer ») :

```
ui ──► app ──► domain ◄── scheduling
        │         ▲
        ├──► persistence
        └──► export
```

- `domain` n'importe rien du projet : ni Qt, ni I/O.
- `scheduling` ne dépend que de `domain`.
- `export` produit des fichiers à partir du `domain` (et d'images fournies par
  l'appelant), sans dépendre de Qt.
- `persistence` sérialise et désérialise le `domain`, sans rien savoir de l'interface.
- `app` orchestre : il expose des commandes (ajouter une opération, relier
  deux opérations…) réversibles pour annuler / rétablir, et notifie les vues
  des changements.
- `ui` ne modifie jamais le modèle directement : il passe par `app`.

Ces règles sont vérifiées automatiquement par
`import-linter` (`uv run lint-imports`, configuration dans `pyproject.toml`).

## Modèle de domaine (ébauche)

- **Project** : nom, date de début, liste d'opérations et de dépendances.
- **Operation** : identifiant stable (UUID), libellé, description, durée
  estimée, ressource ou poste, images, position dans la vue nodale.
- **Dependency** : opération amont → opération aval (fin → début pour commencer).
- Plus tard : **Location** (jalon 4), dates réelles et **Baseline** (jalon 5).

La position d'un nœud dans le graphe est une donnée de présentation. Elle est
enregistrée avec le projet, mais séparément du modèle métier.

## Format de fichier

Un projet = un fichier `.bplm`, qui est une archive zip contenant :
- `project.json` : le modèle, en UTF-8, indenté et dans un ordre de clés
  stable pour rester lisible et comparable (diff) ;
- `images/<référence>` : les illustrations des opérations, une par
  `ImageRef` (la référence est un simple nom de fichier).

Le projet reste ainsi un seul fichier, facile à partager par mail ou sur un
espace commun.

Structure de `project.json` (version 1) :

```json
{
  "format_version": 1,
  "project": {
    "name": "Châssis",
    "start_date": "2026-03-02",
    "operations": [
      {
        "id": "8c1e…",
        "label": "Découpe",
        "description": "",
        "estimated_duration_seconds": 5400,
        "resource": "Scie",
        "images": ["decoupe.png"]
      }
    ],
    "dependencies": [{ "upstream": "8c1e…", "downstream": "4f02…" }]
  },
  "layout": {
    "positions": { "8c1e…": { "x": 0.0, "y": 120.5 } }
  }
}
```

- Les identifiants sont des UUID, les dates sont au format ISO 8601, les
  durées un nombre **entier de secondes** (`null` si non renseignée).
- L'ordre des opérations et des dépendances est conservé.
- Les positions des nœuds sont dans la section `layout`, à part du modèle
  métier.
- `persistence` expose `save_project(chemin, projet, images)` et
  `load_project(chemin) -> LoadedProject(project, images)` : le domaine ne
  porte que les références d'images, leurs octets voyagent à côté. Seules
  les images référencées par une opération sont écrites ; une image
  référencée mais absente est une erreur.
- L'écriture est atomique : fichier temporaire dans le même dossier, puis
  renommage (`os.replace`).
- À l'ouverture, `format_version` est lu et les migrations
  `vN → vN+1` (registre dans `persistence/migration.py`) sont appliquées à
  la suite ; une version inconnue ou plus récente est refusée.
- Toutes les erreurs de lecture ou d'écriture héritent de
  `ProjectFileError` (archive invalide, `project.json` absent, JSON
  invalide, contenu invalide, version non prise en charge, image
  manquante) ; seules les erreurs système (`OSError`) sont propagées
  telles quelles.

## Mode présentation

Le mode présentation est une vue de plus sur le même modèle, pas un modèle à
part :

- l'**ordre des étapes** est une fonction pure du `domain` : tri topologique
  avec départage par la position des nœuds, en deux stratégies (par branche
  ou par niveau) ;
- le **diaporama plein écran** et le **parcours caméra** sur le graphe sont
  deux vues `ui` qui consomment cette même suite d'étapes ;
- l'**export PowerPoint** (`export`) consomme lui aussi cette suite.

Les cycles étant interdits dans l'éditeur, l'ordre existe toujours.
