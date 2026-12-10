# Tools

Utility scripts for repository validation and maintenance.

## Scripts

- `check_blueprint_docs.py`
  - Validates that each blueprint YAML under `blueprints/` has:
    - a sibling `README.md` or `README_*.md` (version-level READMEs use the descriptive naming convention),
    - a matching mention in `docs/blueprints/README.md`,
    - at least one `docs/blueprints/*.md` page that references the blueprint file name.
- `check_blueprint_versions.py`
  - Cross-checks each blueprint YAML's version against the compatibility matrix in `docs/blueprints/README.md`:
    every matrix row has a blueprint, every blueprint has a version and a matrix row, and the versions match.
    Only the highest `v<N>` folder of blueprints that share a file name is checked.

## Usage

Run from repo root:

```bash
python3 tools/check_blueprint_docs.py
python3 tools/check_blueprint_versions.py
```
