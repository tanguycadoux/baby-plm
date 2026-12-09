# Architecture

> Proposition initiale, amenée à évoluer avec le jalon 1.

## Couches

```
src/baby_plm/
├── domain/        # Modèle métier pur : dataclasses, règles, validation
├── scheduling/    # Calculs de planning (fonctions pures sur le domaine)
├── persistence/   # Lecture / écriture des fichiers projet
├── app/           # Cas d'usage : commandes, annuler/rétablir, état du document ouvert
└── ui/            # PySide6 : fenêtres, vue nodale, vue GANTT, fiches
```

Règles de dépendance (une flèche signifie « peut importer ») :

```
ui ──► app ──► domain ◄── scheduling
        │         ▲
        └──► persistence
```

- `domain` n'importe rien du projet : ni Qt, ni I/O.
- `scheduling` ne dépend que de `domain`.
- `persistence` sérialise et désérialise le `domain`, sans rien savoir de l'interface.
- `app` orchestre : il expose des commandes (ajouter une opération, relier
  deux opérations…) réversibles pour annuler / rétablir, et notifie les vues
  des changements.
- `ui` ne modifie jamais le modèle directement : il passe par `app`.

Ces règles pourront être vérifiées automatiquement (par exemple avec
`import-linter`).

## Modèle de domaine (ébauche)

- **Project** : nom, date de début, liste d'opérations et de dépendances.
- **Operation** : identifiant stable (UUID), libellé, description, durée
  estimée, ressource ou poste, images, position dans la vue nodale.
- **Dependency** : opération amont → opération aval (fin → début pour commencer).
- Plus tard : **Location** (jalon 3), dates réelles et **Baseline** (jalon 4).

La position d'un nœud dans le graphe est une donnée de présentation. Elle est
enregistrée avec le projet, mais séparément du modèle métier.

## Format de fichier (proposition)

Un projet = un fichier `.bplm`, qui est une archive zip contenant :
- `project.json` : le modèle, avec un champ `format_version` pour gérer les
  migrations ;
- `images/` : les illustrations des opérations.

Le projet reste ainsi un seul fichier, facile à partager par mail ou sur un
espace commun, et sa partie JSON reste lisible et comparable.
