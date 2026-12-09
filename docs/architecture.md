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

## Format de fichier (proposition)

Un projet = un fichier `.bplm`, qui est une archive zip contenant :
- `project.json` : le modèle, avec un champ `format_version` pour gérer les
  migrations ;
- `images/` : les illustrations des opérations.

Le projet reste ainsi un seul fichier, facile à partager par mail ou sur un
espace commun, et sa partie JSON reste lisible et comparable.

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
