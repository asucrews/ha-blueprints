#!/usr/bin/env python3
"""
Cross-check blueprint YAML versions against the compatibility matrix in
docs/blueprints/README.md.

When several blueprint files share a file name, only the one in the highest
v<N> folder (nearest ancestor matching ^v(\\d+)$, or 0 if none; ties broken
by sorted path order and reported as an error) is checked — older v<N>
folders are legacy and not version-checked.

Checks:
  - Every matrix row has a findable blueprint YAML under blueprints/.
  - Every blueprint YAML has a detectable version string.
  - The blueprint version matches the matrix version.
  - Every blueprint YAML appears in the matrix (no orphan blueprints).
  - No two blueprint YAMLs share both a file name and a v<N> folder level.

Exit 0 on pass, 1 on any failure.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
BLUEPRINTS_DIR = ROOT / "blueprints"
DOCS_INDEX = ROOT / "docs" / "blueprints" / "README.md"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def extract_folder_version(path: Path) -> int:
    """Return the integer N from the nearest ancestor matching ^v(\\d+)$, or 0."""
    rel_parts = path.relative_to(BLUEPRINTS_DIR).parent.parts
    for part in reversed(rel_parts):
        m = re.match(r"^v(\d+)$", part)
        if m:
            return int(m.group(1))
    return 0


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def is_blueprint_yaml(text: str) -> bool:
    return bool(re.search(r"(?m)^blueprint:\s*$", text))


def parse_matrix(text: str) -> dict[str, str]:
    """Return {yaml_filename: version_string} from the compatibility matrix.

    Expects rows like:
      | `witb_plus.yaml` | automation | `v4.2.0` | `2026.3.0` | `witb_plus.md` |

    Returned version strings are normalized (leading 'v' stripped).
    """
    rows: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(
            r"\|\s*`([^`]+\.yaml)`\s*\|\s*\w+\s*\|\s*`v?([^`]+)`\s*\|",
            line,
        )
        if m:
            rows[m.group(1)] = m.group(2).strip()
    return rows


def extract_name_field(text: str) -> str:
    """Extract the blueprint-level 'name:' field (2-space-indented, direct child of blueprint:).

    Input-level name fields are indented much deeper and must not be matched.
    """
    # Single-quoted
    m = re.search(r"^  name:\s*'([^']*)'\s*$", text, re.MULTILINE)
    if m:
        return m.group(1)
    # Double-quoted
    m = re.search(r'^  name:\s*"([^"]*)"\s*$', text, re.MULTILINE)
    if m:
        return m.group(1)
    # Unquoted (rest of line)
    m = re.search(r"^  name:\s*(.+?)\s*$", text, re.MULTILINE)
    if m:
        return m.group(1)
    return ""


def extract_blueprint_version(text: str) -> str | None:
    """Return the blueprint version as a normalized string (no leading 'v'), or None.

    Strategy:
      1. Explicit 'Version: X.Y.Z' tag in the description block.
      2. Version pattern 'vX[.Y[.Z]]' embedded in the name field.
    """
    # 1. Explicit tag in description
    m = re.search(r"Version:\s*(\d[\d.]*)", text)
    if m:
        return m.group(1).rstrip(".")

    # 2. Version in name field
    name = extract_name_field(text)
    if name:
        m = re.search(r"\bv(\d+(?:\.\d+)*)\b", name, re.IGNORECASE)
        if m:
            return m.group(1)

    return None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    errors: list[str] = []

    if not DOCS_INDEX.exists():
        print(f"ERROR: Docs index not found: {DOCS_INDEX.relative_to(ROOT)}")
        return 1

    matrix = parse_matrix(read_text(DOCS_INDEX))
    if not matrix:
        print("ERROR: No rows parsed from the compatibility matrix.")
        return 1

    # Discover all blueprint YAML files deterministically; newest v<N> folder wins.
    discovered: dict[str, tuple[int, Path, str]] = {}
    seen_name_version: dict[tuple[str, int], list[Path]] = {}
    for path in sorted(BLUEPRINTS_DIR.rglob("*.yaml")):
        text = read_text(path)
        if not is_blueprint_yaml(text):
            continue
        folder_v = extract_folder_version(path)
        seen_name_version.setdefault((path.name, folder_v), []).append(path)
        if path.name not in discovered:
            discovered[path.name] = (folder_v, path, text)
        else:
            existing_v, existing_path, _ = discovered[path.name]
            if folder_v > existing_v or (folder_v == existing_v and path < existing_path):
                discovered[path.name] = (folder_v, path, text)

    for (filename, folder_v), paths in sorted(seen_name_version.items()):
        if len(paths) > 1:
            rel_paths = ", ".join(str(p.relative_to(ROOT)) for p in sorted(paths))
            errors.append(
                f"Duplicate blueprint filename '{filename}' in version folder "
                f"v{folder_v}: {rel_paths}"
            )

    blueprint_map: dict[str, tuple[Path, str]] = {
        filename: (path, text)
        for filename, (_, path, text) in sorted(discovered.items(), key=lambda item: item[1][1])
    }

    # Check each matrix row
    for filename, matrix_version in matrix.items():
        if filename not in blueprint_map:
            errors.append(
                f"Matrix references '{filename}' but no blueprint YAML with that "
                f"name was found under blueprints/"
            )
            continue

        path, text = blueprint_map[filename]
        bp_version = extract_blueprint_version(text)

        if bp_version is None:
            errors.append(
                f"{path.relative_to(ROOT)}: could not extract a version string "
                f"from the blueprint YAML (add 'Version: X.Y.Z' to the description, "
                f"or include 'vX.Y.Z' in the name field)"
            )
            continue

        if bp_version != matrix_version:
            errors.append(
                f"Version mismatch — '{filename}': "
                f"blueprint is v{bp_version}, "
                f"compatibility matrix says v{matrix_version}"
            )

    # Check for blueprints not in the matrix
    for filename, (path, _) in blueprint_map.items():
        if filename not in matrix:
            errors.append(
                f"Blueprint '{path.relative_to(ROOT)}' is not listed in the "
                f"compatibility matrix (docs/blueprints/README.md)"
            )

    if errors:
        print("Blueprint version check failed:")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("Blueprint version check passed.")
    print(f"Checked: {len(matrix)} blueprint(s) against the compatibility matrix")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
