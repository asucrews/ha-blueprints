# rooms.yaml Config Reference

The config file is the single source of truth for a generation run — it tells
the script which template to use, where to write output, and what rooms to
generate, along with any per-room feature overrides.

Pass it to the script with `--config`:

```bash
python generate_witb_packages_templated.py --config rooms.yaml
```

---

## Top-level keys

| Key | Required | Description |
|---|---|---|
| `template` | Yes* | Path to the template YAML file, relative to this config file |
| `out` | Yes* | Output directory for generated files, relative to this config file |
| `areas_script` | No | Path to a helper script (e.g. `./assign_areas.py`) run after generation to assign HA areas to generated entities |
| `key_suffix` | No | Suffix appended to the room slug to form the HA package key (default: `_witb`) |
| `file_suffix` | No | File extension for generated files (default: `.yaml`) |
| `rooms` | Yes | List of rooms to generate (see below) |
| `emit_X` | No | Global feature override — see [Global feature flags](#global-feature-flags) |

\* Required unless supplied on the command line via `--template` / `--out`.

---

## Room entries

Each entry in `rooms:` is either a plain string or a mapping with `name` and
optional feature flags.

### Plain string

```yaml
rooms:
  - name: "Office"
```

### With area assignment

```yaml
rooms:
  - name: "Office"
    area: "Office"
```

The `area` field is passed to `areas_script` (if configured) to assign the generated
entities to the matching HA area after generation.

### With per-room feature flags

```yaml
rooms:
  - name: "Master Bedroom"
    no_latched: true
    no_entry_gating: true
```

A `no_X: true` flag strips that feature block from this room's output only.
All other rooms are unaffected.

### Custom slug

By default the slug is derived from the name (`Master Bedroom` → `master_bedroom`).
Override it explicitly if needed:

```yaml
rooms:
  - name: "Master Bathroom (Ensuite)"
    slug: master_bathroom
```

---

## Available feature flags

These map directly to `# --- BEGIN X ---` block markers in the template file.
The script auto-discovers which features a given template actually has — flags
for features not present in the template are silently ignored.

### witb_plus_package_template.yaml

| Flag | What it controls |
|---|---|
| `no_helpers: true` | Removes the core helpers and every template sensor: `occupied` input_boolean, last_motion/last_door datetimes, exit_eval timer, and the occupied, occupied_effective, override_active, clear_blocked, failsafe_active, clear_blocked_reason and last_motion_age sensors. Without it the Actions blueprint has no `occupied_effective` to watch |
| `no_controls: true` | Removes automation_override, force_occupied, manual_occupied input_booleans |
| `no_latched: true` | Removes the latched debug input_boolean |
| `no_exit_close: true` | Removes last_exit_door datetime (for rooms without a "door closes behind you" pattern) |
| `no_failsafe: true` | Removes the failsafe timer, the failsafe_timeout input_number and the failsafe_active sensor |
| `no_entry_gating: true` | Removes the entry_window_seconds input_number |
| `door_entry: true` | Opt-in block (off by default); see the template for the helpers it adds |

The exit_eval timer belongs to the `helpers` block; there is no separate flag to remove it.

### witb_plus_actions_lights_fan_package_template.yaml

| Flag | What it controls |
|---|---|
| `no_lights: true` | Removes auto_lights_on, keep_on, the brightness day/night and verify-attempt helpers, the cooldown, soft_off, lights_verify and lights_on_verify timers, and their status sensors |
| `no_fan: true` | Removes auto_fan_on, the fan speed/on-delay/run-on helpers, the fan_runon and fan_on_delay timers, and their status sensors |
| `no_night: true` | Removes night_start/end input_datetimes and the in_night_window sensor |

### witb_transit_room/v2/witb_transit_room_package_template.yaml

| Flag | What it controls |
|---|---|
| `no_helpers: true` | Removes the occupied input_boolean, last_motion datetime and the occupied_effective, override_active, clear_blocked and failsafe_active sensors |
| `no_controls: true` | Removes automation_override, force_occupied, manual_occupied input_booleans |
| `no_failsafe: true` | Removes the failsafe timer, the failsafe_timeout input_number and the failsafe_active sensor |

### humidity_controled_fan_package_template.yaml

| Flag | What it controls |
|---|---|
| `tuning_helpers: true` | Opt-in: adds the freeze/band/alpha/clamp/delta-floor `input_boolean` and `input_number` tuning helpers (omitted by default so the template uses its built-in defaults) |

### lux_sensor_sync_package_template.yaml

| Flag | What it controls |
|---|---|
| `tuning_helpers: true` | Opt-in: adds the freeze/band/alpha/clamp/delta-floor `input_boolean` and `input_number` tuning helpers (omitted by default so the template uses its built-in defaults) |

---

## Global feature flags

Set at the top level to disable a feature for **all** rooms in one run.
CLI `--no-X` flags override these; per-room `no_X: true` overrides both.

```yaml
emit_latched: false       # disable latched block for every room
emit_entry_gating: false  # disable entry_gating block for every room
```

Priority order (highest → lowest):

```
CLI --no-X flag  >  per-room no_X: true  >  config emit_X: false  >  default (on)
```

---

## Full example

```yaml
# rooms.yaml — WITB+ core helpers
template: witb_plus_package_template.yaml
out: ./packages/rooms
key_suffix: _witb

# Disable latched globally — no room in this file uses it
emit_latched: false

rooms:
  - name: "Garage"

  - name: "Half Bathroom"
    no_exit_close: true     # no "door closes behind you" pattern
    no_entry_gating: true

  - name: "Master Bedroom"

  - name: "Master Bedroom Closet"
    no_failsafe: true
    no_entry_gating: true

  - name: "Master Bathroom"

  - name: "Master Bathroom Toilet"
    no_exit_close: true
    no_entry_gating: true

  - name: "Laundry"

  - name: "Office"
```

---

## Multiple config files (one per template)

Each template typically gets its own config file in the same directory:

```
ha-packages/
  generate_witb_packages_templated.py
  witb_plus_package_template.yaml
  witb_plus_actions_lights_fan_package_template.yaml
  witb_transit_room_package_template.yaml   (Transit Room v2: blocks helpers, controls, failsafe)
  rooms_witb_plus.yaml
  rooms_witb_actions.yaml
  rooms_transit.yaml
  packages/
```

Run each one independently:

```bash
python generate_witb_packages_templated.py --config rooms_witb_plus.yaml
python generate_witb_packages_templated.py --config rooms_witb_actions.yaml
python generate_witb_packages_templated.py --config rooms_transit.yaml   # v2: blueprints/automation/witb_transit_room/v2/rooms.yaml
```
