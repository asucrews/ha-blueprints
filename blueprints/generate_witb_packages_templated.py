#!/usr/bin/env python3
from __future__ import annotations

r"""
Template-driven generator for Home Assistant merge_named packages for:
  WITB Standard Helpers (Occupied, Override, Latched, Failsafe)
  WITB Actions Helpers  (Lights, Fan, Thresholds, Timers)
  Room Humidity Baseline + Delta
  Room Lux Baseline + Delta
  Transit Room v2 Helpers (WITB+ minus doors) and legacy v1 Transit Room Helpers
  Vacuum Job Helpers
  … and any future template files.

Supports per-room configuration overrides via config file.

Current version: v4.3
See CHANGELOG_generate_witb_packages_templated.md for full change history.
"""

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Static feature registry
# ---------------------------------------------------------------------------
# This list documents known features and supplies --no-X (default-on) and
# --X (opt-in) flags for names absent from the resolved template (for example,
# when invoked WITHOUT a template, such as --help).
# When a template is resolved, its own markers always decide each block's
# class (normal vs opt-in), overriding these static defaults.
#
# witb_plus_package_template.yaml blocks:
#   helpers       - occupancy (input_boolean) + last_motion, last_door
#                   (input_datetime) + exit_eval (timer)
#   controls      - automation_override, force_occupied, manual_occupied (input_boolean)
#   latched       - latched debug (input_boolean)
#   door_entry    - (opt-in) door_entry_pending (input_boolean)
#   exit_close    - last_exit_door (input_datetime)
#   failsafe      - failsafe (timer) + failsafe_timeout (input_number)
#   entry_gating  - entry_window_seconds (input_number)
#
# room_witb_actions_package_template.yaml blocks:
#   lights        - auto_lights_on, keep_on (input_boolean) + brightness helpers
#                   (input_number) + actions_cooldown (timer)
#   fan           - auto_fan_on (input_boolean) + fan speed/delay/runon helpers
#                   (input_number) + fan_runon (timer)
#   lux           - lux_threshold (input_number)
#   humidity      - humidity_high/low (input_number)
#   night         - night_start/end (input_datetime)
#
# room_humidity_baseline_delta_package_template.yaml blocks:
#   tuning_helpers - input_boolean + input_number tuning entities
#
# room_lux_baseline_delta_package_template.yaml blocks:
#   tuning_helpers - input_boolean + input_number tuning entities
#
# witb_transit_room v2 witb_transit_room_package_template.yaml blocks:
#   helpers       - occupied (input_boolean) + last_motion (input_datetime) +
#                   occupied_effective / override / clear_blocked binary_sensors
#   controls      - automation_override, force_occupied, manual_occupied (input_boolean)
#   failsafe      - failsafe (timer) + failsafe_timeout (input_number) + failsafe_active
#   (these reuse the block names above, so no new --no-X flags are needed)
#
# legacy v1 Transit Room template (file name in v1/: witb_transit_room_package_template.yaml):
#   (no feature blocks — flat template, no # --- BEGIN/END --- markers)
#
# vacuum_job_helpers.yaml:
#   (no feature blocks — flat template, no # --- BEGIN/END --- markers)
#
# room_witb_profile_with_sbm_helpers_template.yaml blocks:
#   sbm           - sbm_cooldown_seconds (input_number) + last_sbm_reset
#                   (trigger timestamp sensor) + sbm_cooldown_active
#                   (binary_sensor) + sbm_cooldown_remaining (sensor)
_STATIC_FEATURES: list[str] = [
    # witb_plus core template
    "helpers", "controls", "latched", "exit_close", "failsafe", "entry_gating",
    # witb_actions template
    "lights", "fan", "lux", "humidity", "night",
    # humidity / lux templates
    "tuning_helpers",
    # witb_profile sbm helpers template
    "sbm",
]

# Opt-in feature blocks: excluded by default, enabled per-room via `<name>: true`
# or globally via `--<name>` (never exposed as `--no-<name>`).
_STATIC_OPT_IN_FEATURES: list[str] = [
    "door_entry",
]

# All HA platform section keys that may become empty after block stripping.
# Extend this list if future templates introduce new HA platform keys.
_HA_SECTIONS: tuple[str, ...] = (
    "input_boolean",
    "input_button",
    "input_datetime",
    "input_number",
    "input_select",
    "input_text",
    "timer",
    "counter",
    "template",
    "binary_sensor",
    "sensor",
    "automation",
    "script",
)

# _AREA_ENTITY_PATTERNS removed — entity IDs are now auto-discovered from
# the generated package YAML files so any template is supported automatically.

# HA entity domain prefixes we care about assigning to areas.
# template sensors/binary_sensors use unique_id-based entity IDs that HA
# derives at load time — we cannot predict them from slugs alone, so we
# only assign the directly-named helper types here.
_ASSIGNABLE_DOMAINS: frozenset[str] = frozenset([
    "input_boolean",
    "input_datetime",
    "input_number",
    "input_select",
    "input_text",
    "timer",
    "counter",
])


def _extract_entity_ids_from_yaml(text: str, domains: frozenset[str]) -> list[str]:
    """
    Extract top-level entity IDs from a generated package YAML string.
    Looks for lines of the form `  entity_slug:` nested under a domain key.
    Returns entity IDs in the form `domain.entity_slug`.
    """
    entity_ids: list[str] = []
    current_domain: str | None = None
    # Track indent of domain key so we know when we've left it
    domain_indent: int = 0

    for line in text.splitlines():
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue

        leading = len(line) - len(stripped)

        # Top-level or package-key lines (indent 0 or 2 after unwrap)
        # Domain section headers look like `input_boolean:` at a consistent indent
        if stripped.endswith(":") and "." not in stripped:
            key = stripped[:-1]
            if key in domains:
                current_domain = key
                domain_indent = leading
                continue
            elif leading <= domain_indent:
                # Stepped back out of the domain section
                current_domain = None

        # Entity slug lines: indented one level deeper than the domain header
        # and end with `:` (YAML mapping key)
        if current_domain and leading > domain_indent and stripped.endswith(":"):
            slug = stripped[:-1]
            # Skip sub-keys like `name:`, `icon:` etc. — they contain no dots
            # and are always indented deeper than the entity slug level.
            # Entity slugs sit at exactly domain_indent + 2 (or +4) spaces.
            if leading == domain_indent + 2 or leading == domain_indent + 4:
                entity_ids.append(f"{current_domain}.{slug}")

    return entity_ids


# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def slugify(name: str) -> str:
    """Convert a room name to a valid HA entity slug (ASCII lowercase + underscore)."""
    s = name.strip().lower()
    s = s.replace("&", " and ")
    # Use re.ASCII so \w only matches [a-zA-Z0-9_], stripping accented and
    # other non-ASCII characters that would make invalid HA entity IDs.
    s = re.sub(r"[^\w\s-]", "", s, flags=re.ASCII)
    s = re.sub(r"[\s-]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def indent(text: str, spaces: int) -> str:
    """Indent every non-blank line by `spaces` spaces."""
    pad = " " * spaces
    return "\n".join((pad + line) if line.strip() else line for line in text.splitlines())


def load_config(path: Path) -> dict[str, Any]:
    """Load a JSON or YAML config file."""
    if not path.exists():
        sys.exit(f"Error: Config file not found: {path}")
    txt = path.read_text(encoding="utf-8")
    if path.suffix.lower() in [".yaml", ".yml"]:
        try:
            import yaml
            return yaml.safe_load(txt)
        except ImportError:
            sys.exit("Error: YAML config requested but PyYAML not installed. Run: pip install pyyaml")
    return json.loads(txt)


_BEGIN_MARKER_RE = re.compile(
    r"^[ \t]*# --- BEGIN (\S+?)(?: \((opt-in)\))? ---[ \t]*$",
    re.MULTILINE,
)

_RESERVED_ROOM_KEYS: frozenset[str] = frozenset({
    "name", "slug", "area", "area_id", "tokens",
})


def discover_features_from_text(text: str) -> tuple[list[str], list[str]]:
    """
    Return (normal_features, opt_in_features) found via
    `# --- BEGIN X ---` and `# --- BEGIN X (opt-in) ---` markers in *text*.
    """
    normal: list[str] = []
    opt_in: list[str] = []
    for name, tag in _BEGIN_MARKER_RE.findall(text):
        if tag == "opt-in":
            if name not in opt_in:
                opt_in.append(name)
        elif name not in normal:
            normal.append(name)
    return normal, opt_in


def _check_mixed_feature_names(normal: list[str], opt_in: list[str]) -> None:
    """Exit with code 2 if any block name is marked both normal and (opt-in)."""
    opt_in_set = set(opt_in)
    mixed = [name for name in normal if name in opt_in_set]
    if mixed:
        for name in mixed:
            print(
                f"ERROR: template block '{name}' is marked both normal and (opt-in); use one",
                file=sys.stderr,
            )
        sys.exit(2)


def _resolve_config_path(config_path: Path, value: str | Path) -> Path:
    """Resolve a path from a config file relative to the config file's directory."""
    return config_path.parent / value


def _extract_cli_template_and_config(argv: list[str]) -> tuple[Path | None, Path | None]:
    """Scan *argv* for --template and --config values before argparse runs."""
    cli_template: Path | None = None
    cli_config: Path | None = None
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            break
        if arg == "--template" and i + 1 < len(argv):
            cli_template = Path(argv[i + 1])
            i += 2
        elif arg.startswith("--template="):
            cli_template = Path(arg.split("=", 1)[1])
            i += 1
        elif arg == "--config" and i + 1 < len(argv):
            cli_config = Path(argv[i + 1])
            i += 2
        elif arg.startswith("--config="):
            cli_config = Path(arg.split("=", 1)[1])
            i += 1
        else:
            i += 1
    return cli_template, cli_config


def _prescan_template_features() -> tuple[list[str], list[str]]:
    """
    Pre-scan sys.argv for --template or --config's `template:` key and extract
    normal and opt-in feature names before argparse is fully configured.
    Returns empty lists if no template is resolved or if loading/parsing fails,
    so normal argparse/error handling takes over.
    """
    cli_template, cli_config = _extract_cli_template_and_config(sys.argv[1:])

    text: str | None = None
    try:
        path: Path | None = cli_template
        if path is None and cli_config is not None:
            cfg = load_config(cli_config)
            if isinstance(cfg, dict):
                tpl_val = cfg.get("template")
                if isinstance(tpl_val, (str, Path)) and str(tpl_val):
                    path = _resolve_config_path(cli_config, tpl_val)
        if path is not None and path.is_file():
            text = path.read_text(encoding="utf-8")
    except (SystemExit, Exception):
        return [], []

    if text is None:
        return [], []

    normal, opt_in = discover_features_from_text(text)
    _check_mixed_feature_names(normal, opt_in)
    return normal, opt_in


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Room:
    name: str
    slug: str
    package_key: str
    # Per-room feature flag overrides (True = include, False = strip)
    overrides: dict[str, bool] = field(default_factory=dict)
    # Per-room opt-in feature overrides (`<name>: true` in room config)
    opt_in_overrides: dict[str, bool] = field(default_factory=dict)
    # Area assignment fields (NEW #5)
    area: str = ""      # Friendly area name, e.g. "Master Bathroom"
    area_id: str = ""   # HA area slug, e.g. "master_bathroom" (auto-derived if absent)
    # Per-room custom token substitutions (NEW #8)
    # e.g. {"__LUX_SENSOR__": "sensor.office_motion_illuminance"}
    tokens: dict[str, str] = field(default_factory=dict)


def build_room(obj: str | dict[str, Any], key_suffix: str) -> Room:
    """Build a Room from either a plain string name or a config dict."""
    if isinstance(obj, str):
        name = obj
        overrides: dict[str, bool] = {}
        opt_in_overrides: dict[str, bool] = {}
        slug = slugify(name)
        area = ""
        area_id = ""
        tokens: dict[str, str] = {}  # NEW #8
    else:
        name = str(obj["name"])
        slug = str(obj.get("slug") or slugify(name))

        # NEW #6: parse area and optional explicit area_id
        area = str(obj.get("area", ""))
        area_id = str(obj.get("area_id") or (slugify(area) if area else ""))

        # Per-room overrides use `no_X: true` for normal blocks, and `<name>: true`
        # for opt-in blocks. `emit_X` is reserved for config root-level overrides.
        overrides = {}
        opt_in_overrides = {}
        for k, v in obj.items():
            if k.startswith("no_"):
                feature = k[3:]
                overrides[feature] = not bool(v)
            elif k not in _RESERVED_ROOM_KEYS:
                opt_in_overrides[k] = bool(v)

        # NEW #8: parse arbitrary per-room token substitutions
        tokens = {str(k): str(v) for k, v in obj.get("tokens", {}).items()}

    return Room(
        name=name,
        slug=slug,
        package_key=f"{slug}{key_suffix}",
        overrides=overrides,
        opt_in_overrides=opt_in_overrides,
        area=area,
        area_id=area_id,
        tokens=tokens,  # NEW #8
    )


# ---------------------------------------------------------------------------
# Text processing
# ---------------------------------------------------------------------------

def strip_marked_block(text: str, block: str) -> str:
    """
    Remove the block delimited by:
      # --- BEGIN block --- (or # --- BEGIN block (opt-in) ---)
      ...
      # --- END block ---
    including the delimiter lines themselves.
    """
    start = rf"# --- BEGIN {re.escape(block)}(?: \(opt-in\))? ---"
    end = rf"# --- END {re.escape(block)} ---"
    pattern = rf"(?ms)^[ \t]*{start}.*?{end}[ \t]*\n?"
    return re.sub(pattern, "", text)


def strip_block_markers(text: str) -> str:
    """
    Remove all remaining # --- BEGIN X --- and # --- END X --- comment lines.
    These are template scaffolding and serve no purpose in generated output.
    Also collapse 3+ consecutive blank lines down to 2 for clean formatting.
    """
    text = re.sub(r"(?m)^[ \t]*# --- (BEGIN|END) [^\n]+ ---[ \t]*\n?", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def remove_empty_section(text: str, section: str) -> str:
    """
    Remove a top-level YAML key (e.g. `input_boolean:`) if its body contains
    only comments and/or blank lines — i.e. all real content was stripped.

    The `s` (DOTALL) flag is intentionally omitted and `.*` replaced with
    `[^\n]*` so comment matching is strictly single-line (avoids eating real
    content that follows a comment in the same section).
    """
    pat = rf"(?m)^(?P<hdr>{re.escape(section)}:\s*\n)(?P<body>(?:[ \t]*#[^\n]*\n|[ \t]*\n)*)(?=^[A-Za-z0-9_]+:\s*$|\Z)"
    return re.sub(pat, "", text)


def extract_inner_if_single_package(text: str) -> str:
    """
    Smart unwrapping: if the template has a single top-level wrapper key
    (e.g. `room_witb_actions:` or `roomba_vacjob:`), unwrap its content by
    removing the wrapper line and de-indenting by the wrapper's indent width.

    The de-indent width is detected from the first non-blank/non-comment line
    *inside* the wrapper, so templates indented by 2, 4, or any other depth
    all unwrap correctly.

    Header comments above the wrapper key are preserved.
    If no wrapper key is found, the content is returned as-is.
    """
    lines = text.splitlines()

    # Strip leading blank lines and optional YAML document separator
    while lines and not lines[0].strip():
        lines.pop(0)
    if lines and lines[0].strip() == "---":
        lines.pop(0)
    while lines and not lines[0].strip():
        lines.pop(0)

    if not lines:
        return ""

    # Find the first non-comment, non-blank line and check for a bare top-level key
    wrapper_index = -1
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if re.match(r"^[A-Za-z0-9_]+:\s*$", line):
            wrapper_index = i
        break  # Only inspect the very first content line

    if wrapper_index == -1:
        return "\n".join(lines)

    # If the detected "wrapper" key is actually an HA platform section key
    # (e.g. input_boolean, template, input_number) the template has no package
    # wrapper and should be used as-is.  This handles templates like the lux /
    # humidity baseline packages that start directly with HA section keys rather
    # than a custom package key like `room_slug_witb:`.
    wrapper_key = lines[wrapper_index].strip().rstrip(":")
    if wrapper_key in _HA_SECTIONS:
        return "\n".join(lines)

    # Detect actual indentation width from the first substantive child line
    indent_width = 2  # sensible default
    for line in lines[wrapper_index + 1:]:
        if line.strip() and not line.strip().startswith("#"):
            leading = len(line) - len(line.lstrip())
            if leading > 0:
                indent_width = leading
            break

    # Preserve header comments; de-indent wrapper body
    result_lines: list[str] = list(lines[:wrapper_index])
    for line in lines[wrapper_index + 1:]:
        if line.startswith(" " * indent_width):
            result_lines.append(line[indent_width:])
        elif not line.strip():
            result_lines.append("")
        else:
            # Line at column 0 inside a wrapper — unusual, pass through
            result_lines.append(line)

    return "\n".join(result_lines)


def apply_tokens(text: str, room: Room) -> str:
    """
    Replace template tokens with room-specific values.

    Two friendly-name token styles are supported:
      "Room Friendly Name"  — used by witb_plus, witb_actions, humidity templates
      "Friendly Name"       — used by transit template (no "Room" prefix)

    "room_slug" is shared across all templates.

    Processing order:
      1. Replace "Room Friendly Name" first (more specific, must come first to
         avoid the bare "Friendly Name" replacement consuming it partially).
      2. Replace any remaining "Friendly Name" occurrences (transit compat).
      3. Replace "room_slug".
      4. Apply per-room custom tokens from room.tokens (NEW #8).
         Keys substituted literally as written (e.g. __LUX_SENSOR__).

    After all substitutions, any remaining __TOKEN__ patterns produce a warning
    on stderr so missing tokens: entries are caught immediately (NEW #9).
    """
    text = text.replace("Room Friendly Name", room.name)
    text = text.replace("Friendly Name", room.name)
    text = text.replace("room_slug", room.slug)

    # NEW #8: apply per-room custom tokens
    for token, value in room.tokens.items():
        text = text.replace(token, value)

    # NEW #9: warn if any __TOKEN__ placeholders remain unsubstituted
    remaining = re.findall(r"__[A-Z_]+__", text)
    if remaining:
        unique_remaining = sorted(set(remaining))
        print(
            f"WARNING: {room.name}: unsubstituted token(s): {', '.join(unique_remaining)}\n"
            f"         Add them under  tokens:  in rooms.yaml for this room.",
            file=sys.stderr,
        )

    return text


# ---------------------------------------------------------------------------
# Area assignment script generator (NEW #7)
# ---------------------------------------------------------------------------

def _write_areas_script(
    path: Path,
    rooms: list[Room],
    room_yaml_texts: dict[str, str],
    dry_run: bool,
) -> None:
    """
    Generate a standalone Python script that assigns HA areas via WebSocket API.

    Entity IDs are auto-discovered from the generated package YAML text for
    each room — no static pattern list required, works for any template.
    """

    assignment_blocks: list[str] = []

    for room in rooms:
        if not room.area_id:
            continue

        yaml_text = room_yaml_texts.get(room.slug, "")
        entity_ids = _extract_entity_ids_from_yaml(yaml_text, _ASSIGNABLE_DOMAINS)

        if not entity_ids:
            continue

        lines = [f'    # {room.name} → area: {room.area_id}']
        for eid in entity_ids:
            lines.append(f'    "{eid}": "{room.area_id}",')
        assignment_blocks.append("\n".join(lines))

    if not assignment_blocks:
        print("Note: No area assignments to write (no rooms with area + entities).")
        return

    assignments_str = "\n\n".join(assignment_blocks)

    script = f'''\
#!/usr/bin/env python3
"""
Auto-generated by generate_witb_packages_templated.py
Assigns Home Assistant areas to WITB+ helper entities via the WebSocket API.

Area and entity registry operations require the WebSocket API in HA 2022+.
The REST API (/api/config/...) is not available for registry operations.

Run once after loading the generated packages and restarting HA so all
entities are registered.  Safe to re-run (idempotent).

Credentials are loaded from the nearest .env walking up from this script:
    HA_URL=http://homeassistant.local:8123
    HA_TOKEN=your_long_lived_token_here

Usage:
    pip install websocket-client python-dotenv
    python assign_areas.py

Requirements:
    pip install websocket-client python-dotenv
"""

import json
import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Load credentials from .env — walks up to repo root automatically
# ---------------------------------------------------------------------------
try:
    from dotenv import load_dotenv
except ImportError:
    sys.exit(
        "Error: python-dotenv is not installed.\\n"
        "Run: pip install python-dotenv"
    )

try:
    import websocket
except ImportError:
    sys.exit(
        "Error: websocket-client is not installed.\\n"
        "Run: pip install websocket-client"
    )


def _find_dotenv(start: Path) -> Path | None:
    for parent in [start, *start.parents]:
        candidate = parent / ".env"
        if candidate.is_file():
            return candidate
    return None


_env_path = _find_dotenv(Path(__file__).parent)
if _env_path is None:
    sys.exit(
        "Error: No .env file found in this directory or any parent.\\n"
        "Copy .env.example to .env at the repo root and fill in HA_URL and HA_TOKEN."
    )
load_dotenv(_env_path)

HA_URL = os.getenv("HA_URL", "").rstrip("/")
TOKEN  = os.getenv("HA_TOKEN", "")

if not HA_URL:
    sys.exit("Error: HA_URL not set in .env  (e.g. HA_URL=http://homeassistant.local:8123)")
if not TOKEN:
    sys.exit("Error: HA_TOKEN not set in .env  (e.g. HA_TOKEN=your_long_lived_token_here)")

# ---------------------------------------------------------------------------
# entity_id → area_id
# ---------------------------------------------------------------------------
ASSIGNMENTS: dict[str, str] = {{
{assignments_str}
}}


# ---------------------------------------------------------------------------
# WebSocket helpers
# ---------------------------------------------------------------------------

def ws_send(ws: websocket.WebSocket, msg_id: int, payload: dict) -> dict:
    """Send a command and block until the matching response arrives."""
    payload["id"] = msg_id
    ws.send(json.dumps(payload))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == msg_id:
            return msg


def ws_connect() -> websocket.WebSocket:
    """Open a WebSocket connection to HA and authenticate."""
    ws_url = HA_URL.replace("https://", "wss://").replace("http://", "ws://") + "/api/websocket"
    print(f"Connecting to {{ws_url}} ...")
    ws = websocket.WebSocket()
    ws.connect(ws_url)

    # auth_required
    msg = json.loads(ws.recv())
    if msg.get("type") != "auth_required":
        raise SystemExit(f"Expected auth_required, got: {{msg}}")

    # authenticate
    ws.send(json.dumps({{"type": "auth", "access_token": TOKEN}}))
    msg = json.loads(ws.recv())
    if msg.get("type") != "auth_ok":
        raise SystemExit(f"Authentication failed: {{msg}}")

    print("  Authenticated OK\\n")
    return ws


def main() -> None:
    ws = ws_connect()
    msg_id = 1

    # ------------------------------------------------------------------
    # Step 1: fetch existing areas
    # ------------------------------------------------------------------
    print("Checking areas...")
    result = ws_send(ws, msg_id, {{"type": "config/area_registry/list"}})
    msg_id += 1
    if not result.get("success"):
        raise SystemExit(f"Failed to list areas: {{result}}")

    existing_areas: dict[str, str] = {{
        a["area_id"]: a["name"] for a in result.get("result", [])
    }}

    # Collect unique area_ids needed and reconstruct friendly names from slug
    needed: dict[str, str] = {{}}
    for area_id in ASSIGNMENTS.values():
        if area_id not in needed:
            needed[area_id] = area_id.replace("_", " ").title()

    # Create any missing areas; build a resolved area_id map in case HA
    # assigns a different area_id than the slug we derived.
    resolved: dict[str, str] = dict(existing_areas)  # area_id → area_id passthrough
    for area_id, area_name in needed.items():
        if area_id in existing_areas:
            print(f"  EXISTS  {{area_id}}  ({{existing_areas[area_id]}})")
        else:
            result = ws_send(ws, msg_id, {{
                "type": "config/area_registry/create",
                "name": area_name,
            }})
            msg_id += 1
            if result.get("success"):
                created_id = result["result"]["area_id"]
                resolved[area_id] = created_id
                print(f"  CREATED {{created_id}}  ({{area_name}})")
            else:
                print(f"  FAILED  Could not create '{{area_name}}': {{result.get('error')}}")

    # ------------------------------------------------------------------
    # Step 2: assign entities to areas
    # ------------------------------------------------------------------
    print("\\nAssigning entities...")
    ok = fail = 0
    for entity_id, area_id in ASSIGNMENTS.items():
        target_area_id = resolved.get(area_id, area_id)
        result = ws_send(ws, msg_id, {{
            "type": "config/entity_registry/update",
            "entity_id": entity_id,
            "area_id": target_area_id,
        }})
        msg_id += 1
        if result.get("success"):
            print(f"  OK    {{entity_id}}  →  {{target_area_id}}")
            ok += 1
        else:
            err = result.get("error", {{}})
            print(f"  FAIL  {{entity_id}}  →  {{target_area_id}}  ({{err.get('code')}}: {{err.get('message')}})")
            fail += 1

    ws.close()
    print(f"\\nDone. {{ok}} assigned, {{fail}} failed.")


if __name__ == "__main__":
    main()
'''

    if dry_run:
        print(f"[DRY RUN] Would write area assignment script: {path}")
        rooms_with_area = sum(1 for r in rooms if r.area_id)
        print(f"          Rooms with areas: {rooms_with_area}")
    else:
        path.write_text(script, encoding="utf-8")
        print(f"\nArea assignment script written: {path}")
        print("  Populate .env with HA_URL and HA_TOKEN, then run:")
        print("  pip install websocket-client python-dotenv")
        print("  python assign_areas.py")


def _merge_feature_lists(
    discovered_normal: list[str],
    discovered_opt_in: list[str],
) -> tuple[list[str], list[str]]:
    """
    Combine static registries with features discovered from a resolved template.

    The template's own markers always decide each block's class:
    - A name marked normal in the template gets `--no-X` only, even if listed
      in `_STATIC_OPT_IN_FEATURES`.
    - A name marked `(opt-in)` in the template gets `--X` only, even if listed
      in `_STATIC_FEATURES`.
    - Static lists only contribute flags for names absent from the template
      (e.g. `--help` with no template resolved).
    """
    normal_set = set(discovered_normal)
    opt_in_set = set(discovered_opt_in)

    all_features: list[str] = []
    for f in _STATIC_FEATURES:
        if f not in opt_in_set and f not in all_features:
            all_features.append(f)
    for f in discovered_normal:
        if f not in all_features:
            all_features.append(f)

    all_opt_in: list[str] = []
    for f in _STATIC_OPT_IN_FEATURES:
        if f not in normal_set and f not in all_features and f not in all_opt_in:
            all_opt_in.append(f)
    for f in discovered_opt_in:
        if f not in all_features and f not in all_opt_in:
            all_opt_in.append(f)

    return all_features, all_opt_in


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    # Auto-discover feature block names from the template before configuring
    # argparse so that --no-X flags (normal) and --X flags (opt-in) exist for
    # ALL blocks, including those in templates written after this script was
    # last edited.
    discovered_features, discovered_opt_in = _prescan_template_features()

    # Merge: template markers decide each block's class; static lists supply
    # fallback flags only for names absent from the resolved template.
    all_features, all_opt_in_features = _merge_feature_lists(
        discovered_features, discovered_opt_in
    )

    ap = argparse.ArgumentParser(
        description="Generate HA merge_named package files from a WITB template.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Generate from a YAML config (recommended):
  python generate_witb_packages_templated.py \\
    --template witb_plus_package_template.yaml \\
    --config rooms.yaml \\
    --out ./packages/rooms

  # Generate packages AND area assignment script in one pass:
  python generate_witb_packages_templated.py \\
    --config rooms.yaml \\
    --areas-script ./assign_areas.py

  # Quick generation from CLI room names:
  python generate_witb_packages_templated.py \\
    --template witb_plus_package_template.yaml \\
    --rooms "Master Bedroom" "Office" "Bathroom" \\
    --out ./packages/rooms

  # Dry run to preview without writing files:
  python generate_witb_packages_templated.py \\
    --template witb_plus_package_template.yaml \\
    --rooms "Office" \\
    --out ./packages/rooms \\
    --dry-run

  # Transit Room v2 template (helpers, controls, failsafe blocks):
  python generate_witb_packages_templated.py \\
    --config automation/witb_transit_room/v2/rooms.yaml

  # Legacy v1 transit template (flat, no feature blocks):
  python generate_witb_packages_templated.py \\
    --template transit_helpers_package_template.yaml \\
    --rooms "Hallway" "Stairs" \\
    --key-suffix _transit \\
    --out ./packages/transit

  # Lux template with per-room sensor tokens:
  python generate_witb_packages_templated.py \\
    --template room_lux_baseline_delta_package_template.yaml \\
    --config rooms.yaml \\
    --out ./packages/lux

Per-room config override example (rooms.yaml):
  template: witb_plus_package_template.yaml
  out: ./packages
  areas_script: ./assign_areas.py   # auto-generate area assignment script
  rooms:
    - name: Master Bedroom
      area: Master Bedroom          # HA area friendly name
      no_latched: true              # Disable the latched helper for this room
    - name: Master Bathroom Toilet
      area: Master Bathroom         # Sub-space shares parent area
    - name: Office
      no_exit_eval: true            # Disable exit_eval timer (not using WITB v4.2)
    - name: Bathroom

Per-room tokens example (rooms.yaml for lux template):
  template: room_lux_baseline_delta_package_template.yaml
  out: ./packages/lux
  key_suffix: _lux_delta
  rooms:
    - name: Office
      area: Office
      tokens:
        __LUX_SENSOR__: sensor.office_motion_illuminance
    - name: Family Room
      area: Family Room
      tokens:
        __LUX_SENSOR__: sensor.family_room_motion_illuminance
""",
    )
    ap.add_argument("--out", type=Path, help="Output directory for generated files (can also be set in config as 'out:')")
    ap.add_argument("--template", type=Path, help="Template YAML file (can also be set in config as 'template:')")
    ap.add_argument("--rooms", nargs="+", metavar="ROOM", help="One or more room names (quoted if multi-word)")
    ap.add_argument("--config", type=Path, help="JSON or YAML config file defining rooms and global options")
    ap.add_argument("--key-suffix", default="_witb", help="Suffix appended to slug to form the package key (default: _witb)")
    ap.add_argument("--file-suffix", default=".yaml", help="Output file extension (default: .yaml)")
    ap.add_argument("--dry-run", action="store_true", help="Print what would be generated without writing any files")
    # NEW #7: area assignment script output path
    ap.add_argument(
        "--areas-script",
        type=Path,
        default=None,
        metavar="PATH",
        help=(
            "If set, write a standalone HA WebSocket area-assignment script to this path "
            "(e.g. assign_areas.py). Only rooms with 'area:' defined are included. "
            "Requires: pip install websocket-client python-dotenv"
        ),
    )

    # Global feature disable flags — built from the merged feature list so
    # new template blocks automatically get a --no-X flag.
    for f in all_features:
        flag = f"--no-{f.replace('_', '-')}"
        ap.add_argument(
            flag,
            dest=f"no_{f}",
            action="store_true",
            help=f"Disable the '{f}' block globally for all rooms",
        )

    # Global opt-in feature enable flags — opt-in blocks are off by default
    # and never get --no-X flags.
    for f in all_opt_in_features:
        flag = f"--{f.replace('_', '-')}"
        ap.add_argument(
            flag,
            dest=f,
            action="store_true",
            help=f"Enable the opt-in '{f}' block globally for all rooms",
        )

    args = ap.parse_args()

    # Load config early so template/out defined inside it are available
    # before validation. CLI values always take priority.
    cfg: dict[str, Any] = {}
    if args.config:
        cfg = load_config(args.config)
        if not cfg:
            ap.error(f"Config file is empty or contains no valid YAML: {args.config}")
        args.key_suffix = cfg.get("key_suffix", args.key_suffix)
        args.file_suffix = cfg.get("file_suffix", args.file_suffix)

        # Pull template and out from config if not supplied on CLI.
        # Resolved relative to the config file so the project is portable.
        if args.template is None and "template" in cfg:
            args.template = _resolve_config_path(args.config, cfg["template"])
        if args.out is None and "out" in cfg:
            args.out = _resolve_config_path(args.config, cfg["out"])
        # NEW #7b: areas_script can be set in config; CLI --areas-script takes priority.
        if args.areas_script is None and "areas_script" in cfg:
            args.areas_script = _resolve_config_path(args.config, cfg["areas_script"])

    # Validate required args now that config has had a chance to fill them in.
    if args.template is None:
        ap.error("--template is required (or set 'template:' in your config file)")
    if args.out is None:
        ap.error("--out is required (or set 'out:' in your config file)")

    # Validate template path exists with a clear error message.
    if not args.template.exists():
        ap.error(f"Template file not found: {args.template}")

    # 1. Parse rooms from config or CLI
    rooms: list[Room] = []

    if args.config:
        for obj in cfg.get("rooms", []):
            rooms.append(build_room(obj, args.key_suffix))

    elif args.rooms:
        for r in args.rooms:
            rooms.append(build_room(r, args.key_suffix))
    else:
        ap.error("Must provide --rooms or --config")

    # Detect duplicate slugs before generating any files.
    seen_slugs: dict[str, str] = {}
    duplicates: list[str] = []
    for room in rooms:
        if room.slug in seen_slugs:
            duplicates.append(
                f"  '{room.name}' and '{seen_slugs[room.slug]}' both slugify to '{room.slug}'"
            )
        else:
            seen_slugs[room.slug] = room.name
    if duplicates:
        sys.exit(
            "Error: Duplicate room slugs detected (would silently overwrite files):\n"
            + "\n".join(duplicates)
        )

    # 2. Read and unwrap template once
    raw_template = args.template.read_text(encoding="utf-8")
    base_inner = extract_inner_if_single_package(raw_template)

    # Detect which feature blocks are actually present in this template,
    # including opt-in blocks discovered from a config-referenced template.
    # Features with no matching marker are silently ignored, so the same
    # script works against any template without false warnings.
    tpl_normal, tpl_opt_in = discover_features_from_text(base_inner)
    _check_mixed_feature_names(tpl_normal, tpl_opt_in)

    # The selected template's markers decide each block's class (normal vs
    # opt-in), overriding static lists. Preserve all_features / all_opt_in_features
    # order where names match so output ordering stays stable.
    template_normal = [f for f in all_features if f in tpl_normal]
    for f in tpl_normal:
        if f not in template_normal:
            template_normal.append(f)

    template_opt_in = [f for f in all_opt_in_features if f in tpl_opt_in]
    for f in tpl_opt_in:
        if f not in template_opt_in:
            template_opt_in.append(f)

    template_features = template_normal + [
        f for f in template_opt_in if f not in template_normal
    ]

    # 3. Build global feature defaults strictly from the template's own markers
    #    (normal blocks: ON unless --no-X or emit_X: false; opt-in blocks: OFF
    #    unless --X or emit_X: true). CLI flags always override config emit_X.
    global_defaults: dict[str, bool] = {}
    for f in template_normal:
        if getattr(args, f"no_{f}", False):
            global_defaults[f] = False
        elif args.config and f"emit_{f}" in cfg:
            global_defaults[f] = bool(cfg[f"emit_{f}"])
        else:
            global_defaults[f] = True

    for f in template_opt_in:
        if getattr(args, f, False):
            global_defaults[f] = True
        elif args.config and f"emit_{f}" in cfg:
            global_defaults[f] = bool(cfg[f"emit_{f}"])
        else:
            global_defaults[f] = False

    # Warn on stderr (never fail) for unrecognised per-room keys or `no_X` keys
    # targeting blocks that are not default-on in this template (e.g. typos or
    # opt-in blocks misused as `no_X`).
    for room in rooms:
        for key in room.opt_in_overrides:
            if key not in template_opt_in:
                print(
                    f"WARNING: room '{room.name}': unknown key '{key}' "
                    f"(not an opt-in block in this template); ignored",
                    file=sys.stderr,
                )
        for feature in room.overrides:
            if feature not in template_normal:
                if feature in template_opt_in:
                    detail = (
                        f"'{feature}' is an opt-in block in this template — "
                        f"opt-in blocks are enabled with '{feature}: true' "
                        f"rather than disabled with 'no_{feature}'"
                    )
                else:
                    detail = (
                        f"not a default-on block in this template; opt-in "
                        f"blocks are enabled with '{feature}: true' rather "
                        f"than disabled with 'no_{feature}'"
                    )
                print(
                    f"WARNING: room '{room.name}': unknown key 'no_{feature}' "
                    f"({detail}); ignored",
                    file=sys.stderr,
                )

    # Create output directory (unless dry run)
    if not args.dry_run and not args.out.exists():
        args.out.mkdir(parents=True, exist_ok=True)

    # 4. Generate per room
    generated_count = 0
    room_yaml_texts: dict[str, str] = {}  # slug → final_yaml, for area discovery

    for room in rooms:
        # Effective flags scoped to this template's blocks only.
        # Unknown per-room overrides are ignored (warned on stderr above).
        effective_flags = global_defaults.copy()
        effective_flags.update({
            k: v for k, v in room.overrides.items() if k in template_normal
        })
        effective_flags.update({
            k: v for k, v in room.opt_in_overrides.items() if k in template_opt_in
        })
        # CLI --<opt_in> flag takes priority over per-room opt-in overrides.
        for f in template_opt_in:
            if getattr(args, f, False):
                effective_flags[f] = True

        # Strip disabled blocks from a fresh copy of the template
        current_text = base_inner
        for block, enabled in effective_flags.items():
            if not enabled:
                current_text = strip_marked_block(current_text, block)

        # Strip all remaining marker comment lines from the output
        current_text = strip_block_markers(current_text)

        # Clean up any now-empty section headers.
        # _HA_SECTIONS covers all known platform keys including input_text and
        # counter (transit / vacuum templates) — extend that tuple for future needs.
        for sec in _HA_SECTIONS:
            current_text = remove_empty_section(current_text, sec)

        # Replace tokens with room-specific values (NEW #8 + #9 applied inside)
        current_text = apply_tokens(current_text, room)

        # Wrap in package key
        final_yaml = f"---\n{room.package_key}:\n{indent(current_text, 2)}\n"

        # Stash generated text for area entity auto-discovery
        room_yaml_texts[room.slug] = final_yaml

        fname = f"{room.slug}{args.file_suffix}"
        active_features = [k for k, v in effective_flags.items() if v]

        if args.dry_run:
            print(f"[DRY RUN] Would write: {args.out / fname}")
            print(f"          Features:    {', '.join(active_features) or '(none — flat template)'}")
            print(f"          Package key: {room.package_key}")
            area_str = f"{room.area} ({room.area_id})" if room.area_id else "(none)"
            print(f"          Area:        {area_str}")
            if room.tokens:
                print(f"          Tokens:      {list(room.tokens.keys())}")
            print()
        else:
            out_path = args.out / fname
            out_path.write_text(final_yaml, encoding="utf-8")
            features_str = ", ".join(active_features) or "(none — flat template)"
            area_str = f"  [area: {room.area_id}]" if room.area_id else ""
            tokens_str = f"  [tokens: {list(room.tokens.keys())}]" if room.tokens else ""
            print(f"Generated {fname}  [pkg: {room.package_key}]  [features: {features_str}]{area_str}{tokens_str}")

        generated_count += 1

    if args.dry_run:
        print(f"Dry run complete. {generated_count} file(s) would be written to: {args.out}")
    else:
        print(f"\nDone. {generated_count} file(s) written to: {args.out}")

    # -------------------------------------------------------------------------
    # 5. Optionally emit the area-assignment companion script (NEW #7)
    # -------------------------------------------------------------------------
    if args.areas_script:
        rooms_with_areas = [r for r in rooms if r.area_id]
        if rooms_with_areas:
            _write_areas_script(
                args.areas_script,
                rooms,
                room_yaml_texts,
                args.dry_run,
            )
        else:
            print("Note: --areas-script set but no rooms have 'area:' defined — skipping.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
