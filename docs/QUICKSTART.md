# Quick Start

**Audience:** Experienced Home Assistant users comfortable with YAML packages, blueprint imports, and running Python scripts. No explanations — just the steps.

> New to HA packages or blueprints? Use [`GETTING_STARTED.md`](GETTING_STARTED.md) instead.

---

## Prerequisites

- Home Assistant 2026.12.1+
- A packages directory configured in `configuration.yaml`:
  ```yaml
  homeassistant:
    packages: !include_dir_merge_named packages/
  ```
- Python 3 available on your workstation (for the helper generator)
- Sensors: one seal door contact, one PIR motion sensor (minimum)

---

## Step 1 — Import blueprints into Home Assistant

In HA: **Settings → Automations & Scenes → Blueprints → Import Blueprint**

| Blueprint | Raw GitHub URL |
|---|---|
| WITB+ (4.6.2) | `https://raw.githubusercontent.com/asucrews/ha-blueprints/main/blueprints/automation/witb_plus/v4/witb_plus.yaml` |
| V3 WITB+ Actions - Lights + Fan (3.7.0) | `https://raw.githubusercontent.com/asucrews/ha-blueprints/main/blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml` |

---

## Step 2 — Generate helper packages

Run from repo root. Replace room names with your own. Use a different `--key-suffix` per template so the packages for one room get different package keys.

```bash
# Occupancy helpers -> packages/witb/office.yaml (package key office_witb)
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" \
  --template blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml \
  --out packages/witb

# Actions helpers -> packages/witb_actions/office.yaml (package key office_witb_actions)
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" \
  --key-suffix _witb_actions \
  --template blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml \
  --out packages/witb_actions
```

Use `--dry-run` to preview without writing files. `packages/` is git-ignored in this repo.

---

## Step 3 — Copy packages to Home Assistant

Copy the generated folders to your HA packages directory (both files are called `office.yaml`, so keep the folders):

```bash
cp -r packages/witb packages/witb_actions /path/to/ha/packages/
```

Then reload: **Developer Tools → YAML → Reload All YAML** (or restart HA). Keep the generated files in your own HA config repo if you want them version controlled.

---

## Step 4 — Create automations in Home Assistant

In HA: **Settings → Automations & Scenes → Create Automation → Use Blueprint**

1. Create one automation from **WITB+ (4.6.2)** — bind `seal_door`, `transition_doors`, `motion_sensor` and the generated helpers: `occupancy_helper` (`input_boolean.office_occupied`), `last_motion_helper`, `last_door_helper`, `exit_eval_timer` (`timer.office_exit_eval`, required), plus the optional `last_exit_door_helper`, `latched_helper`, `automation_override`, `force_occupied`, `manual_occupied`, `failsafe_timer`, `failsafe_timeout_helper`, `entry_window_helper`.
2. Create one automation from **V3 WITB+ Actions - Lights + Fan (3.7.0)** — bind `binary_sensor.<slug>_occupied_effective` as `occupied_effective` (the only required input), then your `lights`, `fan_entity`, `auto_tag_lights`, `auto_tag_fan` and the matching `timer.<slug>_actions_*` / `input_number.<slug>_actions_*` helpers. The full input-to-entity mapping is in [`GETTING_STARTED.md`](GETTING_STARTED.md#step-4--create-automations-in-home-assistant). For a room with no fan, leave the fan inputs empty and set `fan_turn_on_on_occupy` and `fan_turn_off_on_vacant` to `false`, or the startup check posts a Config Warning.

---

## Step 5 — Verify

Check these entities exist and respond:

| Entity | Expected |
|---|---|
| `input_boolean.office_occupied` | Controlled by WITB+ automation |
| `binary_sensor.office_occupied_effective` | `on` when occupied, force occupied or manual occupied is on |
| `input_boolean.office_latched` | `on` while the seal door is closed and the room is occupied |
| `binary_sensor.office_witb_override_active` | `on` when Automation Override or Force Occupied is on |
| `sensor.office_last_motion_age` | Minutes since the last motion event |
| `sensor.office_clear_blocked_reason` | Why clearing is blocked (`none` when nothing blocks it) |

Trigger motion — `input_boolean.office_occupied` should turn `on`. Leave with the transition and seal doors open and no motion for `exit_timeout_seconds` (60 by default) — it should turn `off`.

---

## Other blueprints

| Blueprint | Template | Notes |
|---|---|---|
| WITB Transit Room (2.0.3) (hallway, stairs) | `witb_transit_room/v2/witb_transit_room_package_template.yaml` | WITB+ minus doors; v1 template is legacy |
| Bathroom Fan From Humidity Delta | `humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml` | Needs `__HUMIDITY_SENSOR__` and `__FAN_ENTITY__` tokens in a rooms config; use `--key-suffix _humidity` |
| Vacuum Job Manager | `vacuum_job_manager/v1/vacuum_job_manager_package_template.yaml` | Generate with `--rooms "Roomba" --key-suffix _vacuum` so the entities are `*.roomba_vacjob_*`; a direct copy keeps the literal `room_slug` in every entity ID |
| WITB+ Bed → Force Occupied | none | Reuses WITB+ v4 helpers |

See [`docs/blueprints/README.md`](blueprints/README.md) for the full compatibility matrix.
