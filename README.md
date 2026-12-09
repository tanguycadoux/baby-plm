# baby-plm

Application de bureau pour concevoir des **gammes de fabrication** de projets
unitaires. On les visualise en **graphe nodal**, on les **présente** comme un
diaporama, puis en **GANTT**, et on y ajoute plus tard une dimension
**logistique** et un suivi **réel vs prévisionnel**.

## Contexte

Les gammes sont aujourd'hui faites dans PowerPoint, à partir de captures
d'écran. Ce format pose plusieurs problèmes :

- pas de structure : les opérations et leurs dépendances ne sont que du dessin ;
- pas de dimension temporelle exploitable ;
- modifications pénibles, risque d'incohérence entre les diapositives ;
- impossible de comparer ce qui était prévu avec ce qui a été fait.

baby-plm remplace ce support par un modèle de données structuré. Les vues
(nodale, GANTT…) sont générées à partir de ce modèle.

## Périmètre

| Dans le périmètre | Hors périmètre (pour l'instant) |
| --- | --- |
| Projets **unitaires** (pièce unique, prototype, chantier) | Production en série |
| Usage **mono-utilisateur**, fichiers partageables à quelques personnes | Multi-utilisateur, serveur, temps réel |
| Gammes : opérations, dépendances, durées, illustrations | Nomenclature (BOM) |
| Saisie manuelle du réel | Suivi de fabrication / contrôle qualité, import automatique |

## Feuille de route

### Jalon 1 : gammes et éditeur nodal
- Modèle de données des gammes : projet, opérations, dépendances.
- Éditeur nodal : créer, déplacer, relier et supprimer des opérations.
- Fiche d'opération : libellé, description, durée estimée (en temps de
  travail : minutes, heures, jours, semaines, mois), images (pour remplacer
  les captures d'écran).
- Enregistrer et ouvrir un projet dans un fichier.
- Validation : détection des cycles, opérations orphelines.
- Types d'opération (fabrication, assemblage, logistique, types
  personnalisés).
- Groupes d'opérations imbriqués (Ctrl+G), affichés en cadres dépliables, et
  liste en arbre de toutes les opérations.

### Jalon 2 : mode présentation
- Ordre de présentation calculé depuis le graphe : chaque opération passe
  après ses parents, et les branches parallèles sont déroulées l'une après
  l'autre ou regroupées par niveau.
- Diaporama en plein écran : titre, description et images de chaque étape.
- Parcours « caméra » sur le graphe : zoom animé d'étape en étape.
- Export PowerPoint (.pptx) pour diffuser sans l'application.

### Jalon 3 : GANTT
- Calcul du planning à partir des dépendances et des durées (au plus tôt).
- Vue GANTT synchronisée avec le graphe : une même source, deux vues.
- Date de début du projet, calendrier simple (jours ouvrés).

### Jalon 4 : logistique
- Lieux (atelier, zone, site…).
- Une opération ou un assemblage est rattaché à un lieu ; les transferts
  entre lieux deviennent visibles (où doit être telle pièce, et à quel moment).

### Jalon 5 : réel vs prévisionnel
- Saisie des dates réelles de début et de fin des opérations.
- Figer un planning de référence (*baseline*).
- Superposer le réel et le prévu dans le GANTT, avec les écarts.

### Plus tard (idées)
- Codes calculés automatiquement (`OP1`, `OP2A`, `ASM3.1`…) : règle de
  numérotation à repenser.
- Export PDF / image des vues.
- Ordre de présentation personnalisé, enregistré avec le projet.
- Importer un autre projet `.bplm` comme groupe (sous-ensemble).
- Modèles d'opérations réutilisables.

## Stack technique

- **Python 3.12+**, **PySide6** (Qt) pour l'interface.
- **python-pptx** pour l'export PowerPoint.
- Gestion de l'environnement : **uv**.
- Qualité : **ruff** (lint et format), **mypy**, **pytest** (+ **pytest-qt**
  pour l'interface).

## Démarrage

Prérequis : [uv](https://docs.astral.sh/uv/).

```bash
uv sync               # installe l'environnement et les dépendances
uv run baby-plm       # lance l'application
```

Vérifications (à lancer avant chaque push) :

```bash
uv run ruff check
uv run ruff format --check
uv run mypy
uv run lint-imports  # règles de dépendance entre couches
uv run pytest
```

Voir [`docs/architecture.md`](docs/architecture.md) pour l'organisation du
code et [`CONTRIBUTING.md`](CONTRIBUTING.md) pour la façon de travailler.
