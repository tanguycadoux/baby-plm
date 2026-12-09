# Consignes pour Claude

- Échanger en **français** ; documentation en français, **code et messages de
  commit en anglais**.
- Lire [`CONTRIBUTING.md`](CONTRIBUTING.md) (workflow, Conventional Commits,
  principes de code) et [`docs/architecture.md`](docs/architecture.md)
  (couches et règles de dépendance) avant de coder.
- Tout travail part d'une issue rattachée à la milestone de son jalon ; la PR
  la référence (`Closes #n`).
- Une branche par issue, fusion dans `main` par PR en squash merge, une
  fois la CI verte. **Ne jamais fusionner une PR sans
  l'accord explicite de l'utilisateur pour cette PR.** Supprimer la branche
  (locale et distante) une fois fusionnée.
- Respecter les règles de dépendance entre couches : `domain` sans Qt ni I/O,
  pas de logique métier dans `ui`.
- Avant de pousser : `uv run ruff check`, `uv run ruff format --check`,
  `uv run mypy`, `uv run lint-imports`, `uv run pytest`.
