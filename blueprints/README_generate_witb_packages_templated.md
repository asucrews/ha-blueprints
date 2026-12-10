# generate_witb_packages_templated.py

Template-driven generator for Home Assistant
[merge_named](https://www.home-assistant.io/docs/configuration/packages/) package files.

Point it at a template YAML file and a list of rooms — it produces one fully
populated, ready-to-use package file per room with all tokens replaced and any
unwanted feature blocks stripped.

Works with all WITB+ template files out of the box, and automatically adapts
to any new template you create in the future without needing script edits.

---

## Requirements

- Python 3.12 or later
- [PyYAML](https://pypi.org/project/PyYAML/) (only needed for YAML config files)

```bash
pip install pyyaml
```

---

## Quickstart

### Option A — config file (recommended)

Create a `rooms.yaml` next to your template files:

```yaml
template: witb_plus_package_template.yaml
out: ./packages/rooms
key_suffix: _witb

rooms:
  - name: "Office"
  - name: "Master Bedroom"
  - name: "Bathroom"
```

Then run:

```bash
python generate_witb_packages_templated.py --config rooms.yaml
```

See [rooms.md](rooms.md) for the full config reference.

### Option B — command line only

```bash
python generate_witb_packages_templated.py \
  --template witb_plus_package_template.yaml \
  --rooms "Office" "Master Bedroom" "Bathroom" \
  --out ./packages/rooms
```

---

## Always preview first

`--dry-run` prints exactly what would be generated without writing any files:

```bash
python generate_witb_packages_templated.py --config rooms.yaml --dry-run
```

Example output:

```
[DRY RUN] Would write: packages/rooms/office.yaml
          Features:    helpers, controls, latched, exit_close, failsafe, entry_gating
          Package key: office_witb
          Area:        (none)

[DRY RUN] Would write: packages/rooms/master_bedroom.yaml
          Features:    helpers, controls, latched, exit_close, failsafe, entry_gating
          Package key: master_bedroom_witb
          Area:        (none)

Dry run complete. 2 file(s) would be written to: packages/rooms
```

---

## Command-line reference

```
usage: generate_witb_packages_templated.py
       [--config CONFIG]
       [--template TEMPLATE]
       [--out OUT]
       [--rooms ROOM [ROOM ...]]
       [--key-suffix KEY_SUFFIX]
       [--file-suffix FILE_SUFFIX]
       [--dry-run]
       [--no-helpers] [--no-controls] [--no-latched] [--no-exit-close]
       [--no-failsafe] [--no-entry-gating]
       [--no-lights] [--no-fan] [--no-lux] [--no-humidity] [--no-night]
       [--no-sbm]
       [--door-entry] [--tuning-helpers] [--no-tuning-helpers]
```

| Flag | Description |
|---|---|
| `--config FILE` | YAML or JSON config file (recommended — can contain template, out, key_suffix, and rooms) |
| `--template FILE` | Template YAML file to generate from |
| `--out DIR` | Directory to write generated package files into |
| `--rooms NAME …` | One or more room names on the command line (quote multi-word names) |
| `--key-suffix SUFFIX` | Suffix appended to the room slug to form the HA package key (default: `_witb`) |
| `--file-suffix EXT` | File extension for output files (default: `.yaml`) |
| `--dry-run` | Preview output without writing any files |
| `--no-X` | Disable feature block `X` for all rooms in this run |
| `--<name>` | Enable opt-in feature block `<name>` (e.g. `--door-entry`, `--tuning-helpers`) for all rooms in this run |
| `--no-tuning-helpers` | Deprecated (no effect): `tuning_helpers` is now opt-in via `--tuning-helpers` |

CLI flags always take priority over values in the config file.

---

## How it works

### Templates

Templates are standard YAML files with two kinds of special markers:

**Token placeholders** — replaced with room-specific values at generation time:

| Token | Replaced with |
|---|---|
| `room_slug` | ASCII slug derived from the room name, e.g. `master_bedroom` |
| `Room Friendly Name` | The room name as written, e.g. `Master Bedroom` |
| `Friendly Name` | Same as above — alternate style used by some templates |

**Feature blocks** — optional sections that can be stripped per-room or globally:

```yaml
# --- BEGIN latched ---
room_slug_latched:
  name: "Room Friendly Name latched"
  icon: mdi:door-closed-lock
# --- END latched ---
```

Any block can be disabled with `--no-latched` on the CLI or `no_latched: true`
in a room's config entry. The script auto-discovers block names from the
template — no changes to the script are needed when you add new blocks.

**Opt-in feature blocks** — sections that are **excluded by default** and only
included for rooms that opt in:

```yaml
# --- BEGIN door_entry (opt-in) ---
room_slug_door_entry_pending:
  name: "Room Friendly Name door entry pending"
  icon: mdi:door-open
# --- END door_entry ---
```

Enable an opt-in block per room with `<name>: true` (e.g. `door_entry: true`)
in the room's config entry, or globally for all rooms with `--<name>` on the
CLI (e.g. `--door-entry`) or `emit_<name>: true` in the config root. Opt-in
blocks do not produce `--no-<name>` flags. A CLI `--<name>` flag always
overrides a per-room `<name>: false`. Dynamic `--<name>` and `--no-<name>`
flags are discovered from `--template` or from `--config`'s `template:` path, the
selected template's own markers decide whether each block is normal or opt-in (the static
registries only supply flags for names absent from the template, e.g. `--help` with no
template), and a block name cannot be marked both normal and `(opt-in)` in the same
template (doing so exits with code 2 before writing files).

### Output

Each room produces one file named `{slug}.yaml` containing a single HA
`merge_named` package key:

```yaml
---
master_bedroom_witb:
  input_boolean:
    master_bedroom_occupied:
      name: "Master Bedroom occupied"
      ...
```

---

## Recommended folder layout

Keep all template files, config files, and the script in the same directory
so that `template:` and `out:` paths in your config files resolve correctly:

```
ha-packages/
  generate_witb_packages_templated.py
  witb_plus_package_template.yaml
  witb_plus_actions_lights_fan_package_template.yaml
  witb_transit_room_package_template.yaml
  humidity_controled_fan_package_template.yaml
  rooms_witb_plus.yaml        ← one config per template
  rooms_witb_actions.yaml
  rooms_transit.yaml          ← Transit Room v2 keeps its own rooms.yaml next to its template
  rooms_humidity.yaml
  packages/
    rooms/
    actions/
    transit/
    humidity/
```

---

## Per-room feature overrides

Disable specific blocks for individual rooms in the config file:

```yaml
rooms:
  - name: "Half Bathroom"
    no_exit_close: true      # no door-behind-you pattern
    no_entry_gating: true

  - name: "Master Bedroom"
    no_latched: true

  - name: "Office"            # all defaults — no overrides
```

Any unrecognised room key (not reserved, not `no_*`, and not an opt-in block in
the template) or `no_X` key whose block `X` is not a default-on block in the
template prints a `WARNING:` on `stderr` and is ignored without failing the run
(opt-in blocks are enabled with `X: true` rather than disabled with `no_X`).

---

## Per-room tokens

Templates that need values from your system (a humidity sensor, a lux sensor, a fan) use `__UPPER_CASE__`
placeholders. Set them per room under `tokens:`:

```yaml
rooms:
  - name: "Master Bathroom"
    tokens:
      __HUMIDITY_SENSOR__: sensor.master_bathroom_humidity
      __FAN_ENTITY__: fan.master_bathroom_exhaust
```

A token left unset is not replaced; the generator prints a `WARNING:` naming it. Templates that use tokens:
`humidity_controled_fan_package_template.yaml` (`__HUMIDITY_SENSOR__`, `__FAN_ENTITY__`) and
`lux_sensor_sync_package_template.yaml` (`__LUX_SENSOR__`).

---

## Global feature overrides

Disable a block for every room in a run using `emit_X: false` in the config,
or `--no-X` on the CLI:

```yaml
# rooms.yaml
emit_latched: false    # strips latched from all rooms in this file
```

```bash
# CLI equivalent (also strips latched from all rooms)
python generate_witb_packages_templated.py --config rooms.yaml --no-latched
```

Priority order (highest → lowest):

```
Normal blocks:  CLI --no-X   >  per-room no_X: true        >  config emit_X: false  >  default (on)
Opt-in blocks:  CLI --<name> >  per-room <name>: true/false >  config emit_<name>: true > default (off)
```

For opt-in blocks, passing `--<name>` on the CLI overrides a per-room
`<name>: false` in `rooms.yaml`.

---

## Supported templates

| Template file | Key suffix convention | Feature blocks |
|---|---|---|
| `witb_plus_package_template.yaml` | `_witb` | helpers, controls, latched, exit_close, failsafe, entry_gating, door_entry (opt-in) |
| `witb_plus_actions_lights_fan_package_template.yaml` | `_witb_actions` | lights, fan, night |
| `humidity_controled_fan_package_template.yaml` | `_humidity_delta` | tuning_helpers (opt-in) |
| `lux_sensor_sync_package_template.yaml` | `_lux_delta` | tuning_helpers (opt-in) |
| `witb_transit_room/v2/witb_transit_room_package_template.yaml` | `_witb` | helpers, controls, failsafe |
| `witb_transit_room/v1/witb_transit_room_package_template.yaml` (legacy) | `_transit` | *(flat — no feature blocks)* |
| `vacuum_job_manager_package_template.yaml` | `_vacuum` | *(flat — no feature blocks)* |
| `witb_profile_package_template.yaml` (script hooks) | `_witb_profile` | sbm |

The key suffix is a convention taken from the `rooms.yaml` / example configs in this repo (the generator default is `_witb`).
Give each template used for the same room a different suffix, since two packages with the same key collide in Home Assistant.

---

## Writing your own templates

1. Use `room_slug` and `Room Friendly Name` as placeholders anywhere in the file.
2. Wrap optional sections in `# --- BEGIN name ---` / `# --- END name ---` markers
   (or `# --- BEGIN name (opt-in) ---` / `# --- END name ---` for blocks that should be
   excluded unless explicitly enabled).
3. Optionally wrap the whole file in a single top-level key (e.g. `my_template:`) —
   the script detects and unwraps it automatically.
4. Point a config file at it — new block names are discovered automatically
   and get their own `--no-name` CLI flag (or `--name` for opt-in blocks) with no script
   changes required.
