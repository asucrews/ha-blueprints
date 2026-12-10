# GitHub Workflows

This folder contains repository automation workflows (CI, validation, and maintenance tasks).

Workflow files are defined as YAML and run in GitHub Actions. All three run on pushes to `main` and on pull requests.

- `blueprint-version-check.yml` — runs `tools/check_blueprint_versions.py` (blueprint versions match the matrix in `docs/blueprints/README.md`).
- `docs-blueprint-check.yml` — runs `tools/check_blueprint_docs.py` (every blueprint has a README, a docs index entry and a docs page).
- `yaml-lint.yml` — parses every `blueprints/**/*.yaml` file with PyYAML (Home Assistant tags such as `!input` allowed).
