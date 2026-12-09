# Façon de travailler

## Langues

- **Échanges et documentation** : en français (README, `docs/`, descriptions
  de PR).
- **Code** : en anglais (identifiants, commentaires, docstrings, messages de
  commit, noms de branches).
- **Textes de l'interface** : en français. Ils sont regroupés pour pouvoir
  être traduits plus tard.

## Issues et milestones

- Tout travail part d'une **issue** GitHub, qui décrit le besoin et les
  critères d'acceptation.
- Les issues sont regroupées en **milestones**, une par jalon de la feuille de
  route (voir le [README](README.md)).
- Chaque issue porte un label de couche (`domain`, `scheduling`,
  `persistence`, `export`, `app`, `ui`, `ci`) et un label de type (`enhancement`, `bug`,
  `documentation`).
- Une issue = une branche = une PR. La PR référence son issue (`Closes #12`),
  qui se ferme ainsi à la fusion.
- Une issue trop grosse pour une PR raisonnable est découpée en plusieurs
  issues.

## Branches

- `main` est toujours stable : l'application démarre et les tests passent.
- On ne commite jamais directement sur `main`. Chaque évolution part sur sa
  branche, préfixée selon le type et suivie du numéro d'issue :
  `feat/12-node-editor`, `fix/31-cycle-detection`, `docs/4-roadmap`…
- Une branche est fusionnée dans `main` par une **pull request**, une fois
  testée (CI verte et vérification manuelle si l'interface est concernée).
- Fusion en **squash merge** : un commit par PR sur `main`. Le titre de la PR
  suit donc lui aussi Conventional Commits.
- La branche est **supprimée après la fusion**, sur GitHub (réglage
  « Automatically delete head branches ») et en local.
- Les branches sont petites et ciblées : une fonctionnalité ou un correctif
  par PR.

## Commits : [Conventional Commits](https://www.conventionalcommits.org/fr/)

```
<type>(<scope optionnel>): <description à l'impératif, en anglais>
```

Types utilisés : `feat`, `fix`, `refactor`, `test`, `docs`, `chore`, `build`,
`ci`, `perf`, `style`.

Scopes usuels : `domain`, `persistence`, `ui`, `scheduling`.

Exemples :
- `feat(domain): add dependency between operations`
- `fix(ui): keep node selection after undo`
- `test(scheduling): cover projects without dependencies`

Un changement incompatible (le format de fichier, par exemple) se signale par
`!` (`feat(persistence)!: ...`) et un pied de commit `BREAKING CHANGE:`.

## Principes de code

- **Séparation stricte des couches** (voir
  [`docs/architecture.md`](docs/architecture.md)). Le domaine n'importe ni
  Qt ni la persistance.
- **Couplage faible** : les dépendances vont toujours de l'interface vers le
  domaine, jamais l'inverse. Les couches communiquent par des interfaces
  simples (fonctions, `Protocol`), pas par des détails d'implémentation.
- **Fonctions courtes, à responsabilité unique** ; préférer des fonctions
  pures quand c'est possible (calculs de planning, validation…).
- **Typage** complet, vérifié par mypy.
- Pas de logique métier dans les widgets : ils affichent et transmettent des
  actions, rien de plus.

## Tests et qualité

- Toute logique du domaine et de la persistance est couverte par des tests
  unitaires (`pytest`).
- L'interface est testée avec `pytest-qt` sur ses comportements clés.
- Avant de pousser : `ruff check`, `ruff format --check`, `mypy`, `lint-imports` et `pytest`
  doivent passer. La CI le vérifie sur chaque PR.

## Travail avec Claude

- Claude ouvre les PR mais **ne les fusionne qu'avec l'accord explicite de
  l'utilisateur**, donné pour chaque PR, une fois la CI verte.
- Plusieurs agents peuvent travailler en parallèle, chacun sur sa branche et
  sur des périmètres disjoints (un module ou une couche par agent), pour
  limiter les conflits.
