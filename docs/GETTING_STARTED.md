# Getting Started

**Audience:** Anyone new to this project — whether you are new to Home Assistant or just new to WITB+. This guide explains each step and why it exists.

> Already comfortable with HA blueprints, YAML packages, and Python? See [`QUICKSTART.md`](QUICKSTART.md) for the condensed version.

This guide walks you through setting up WITB+ room occupancy and light/fan automation from scratch for a standard enclosed room (e.g., an office or bedroom with a door).

---

## What Is WITB+?

WITB+ (Wasp-in-the-Box) infers whether a room is occupied by watching door and motion events — it does not poll sensors on a timer. The core idea:

- When the room's PIR motion sensor sees motion, the room is marked **occupied**.
- When a transition door is open and there has been no motion for the exit timeout (60 seconds by default),
  the room is marked **vacant**.
- A closed seal door (the room's main door) blocks clearing, so a sleeping or still occupant is not cleared (unless you turn on `allow_idle_when_sealed`, meant for garage-style rooms).
- A failsafe timer unsticks the room: it clears occupancy when the seal door is open and there is no motion, and restarts instead while the seal door is closed. Only if there has been no motion for 1.5 times the failsafe duration does it clear even with the seal door closed (never while a force-occupied or manual-occupied helper is on).

Two blueprints work together:

| Blueprint | What it does |
|---|---|
| **WITB+ Occupancy** | Watches doors and motion. Sets `input_boolean.<slug>_occupied`. |
| **V3 WITB+ Actions - Lights + Fan** | Watches `binary_sensor.<slug>_occupied_effective`. Turns lights/fan on and off. |

They are deliberately separate so you can pair one occupancy source with multiple action automations, or swap in a different occupancy source (like the Transit Room driver) without changing your light/fan logic.

---

## Before You Begin

### Home Assistant version

Minimum: **2026.12.1**. Check at **Settings → About**.

### Packages support

These blueprints use helper entities (booleans, datetime inputs, timers, template sensors) defined in YAML package files. To load them, your `configuration.yaml` must include:

```yaml
homeassistant:
  packages: !include_dir_merge_named packages/
```

If you don't have a `packages/` directory yet, create one alongside `configuration.yaml`.

### Sensors you need (minimum)

- **One door contact sensor** — the room's main door (`binary_sensor.*`, `on` = open)
- **One PIR motion sensor** — inside the room (`binary_sensor.*`, `on` = motion detected)

Optional but recommended:
- An mmWave presence sensor for more reliable occupancy hold
- A binary_sensor or input_boolean that is `on` when it is dark, to gate lights (optional `light_gating_entity` input of the Actions blueprint)

### Python 3 on your workstation

The helper generator is a Python script run from this repo on your computer — not on HA itself.

```bash
python3 --version   # should be 3.12+
```

PyYAML (`pip install pyyaml`) is needed only for `--config` files, such as the humidity example.

---

## Step 1 — Import the blueprints into Home Assistant

Blueprints live in Home Assistant, not in this repo directly. You import them once and then create as many automations from them as you need.

1. In HA go to **Settings → Automations & Scenes → Blueprints**.
2. Click **Import Blueprint** (top right).
3. Paste the raw URL and click **Preview → Import**.

Import both:

**WITB+ Occupancy (v4)**
```
https://raw.githubusercontent.com/asucrews/ha-blueprints/main/blueprints/automation/witb_plus/v4/witb_plus.yaml
```

**V3 WITB+ Actions - Lights + Fan (v3)**
```
https://raw.githubusercontent.com/asucrews/ha-blueprints/main/blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml
```

After importing, both appear in your blueprint list. You will create automations from them in Step 4.

---

## Step 2 — Generate helper packages

Each room needs its own set of helper entities. The generator reads a template and produces a ready-to-load YAML package file for each room you specify.

Run these commands from the root of this repo. Replace `"Office"` with your actual room name — use the full human-readable name, the generator handles the slug conversion.

**Occupancy helpers:**
```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" \
  --template blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml \
  --out packages/witb
```

**Actions helpers** (the `--key-suffix` keeps the two packages for the same room from colliding in Home Assistant):
```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" \
  --key-suffix _witb_actions \
  --template blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml \
  --out packages/witb_actions
```

This creates two files (the generator writes `<slug>.yaml` and ignores the template's own file name):
- `packages/witb/office.yaml` (package key `office_witb`)
- `packages/witb_actions/office.yaml` (package key `office_witb_actions`)

`packages/` is git-ignored in this repo, so the generated files are not tracked here.

> **Tip:** Add `--dry-run` to preview what would be generated without writing any files.

> **Multiple rooms:** List them all in one command — `--rooms "Office" "Master Bedroom" "Hallway"`.

---

## Step 3 — Load packages into Home Assistant

Copy the generated files into your HA `packages/` directory:

```bash
cp -r packages/witb packages/witb_actions /path/to/homeassistant/packages/
```

`!include_dir_merge_named` reads sub-directories too, so keep the two folders apart: both files are called `office.yaml`.

Then reload the configuration so HA creates the helper entities:

**Developer Tools → YAML → Reload All YAML**

Or do a full restart if you changed `configuration.yaml` to add the `packages:` line for the first time.

### What entities get created?

After loading, you should see these new entities for `office`. Occupancy package (`packages/witb/office.yaml`):

| Entity | Purpose |
|---|---|
| `input_boolean.office_occupied` | Core occupancy state — set by the WITB+ automation |
| `input_boolean.office_automation_override` | Hands control back to you: the WITB+ automation does nothing while it is on |
| `input_boolean.office_force_occupied` | Pins occupancy on and blocks all clearing (e.g., from a vacuum job or bed sensor) |
| `input_boolean.office_manual_occupied` | Asserts occupancy and holds it while on, like `force_occupied`; normal clearing resumes once every manual helper is off (e.g., from an adjoining room) |
| `input_boolean.office_latched` | On while the seal door is closed and the room is occupied (debug aid) |
| `input_datetime.office_last_motion` | Timestamp of last motion event |
| `input_datetime.office_last_door` | Timestamp of last door event |
| `input_datetime.office_last_exit_door` | Timestamp of the last "door closed behind you" exit |
| `input_number.office_failsafe_timeout` | Failsafe duration in minutes |
| `input_number.office_entry_window_seconds` | Entry-gating window in seconds |
| `timer.office_exit_eval` | Exit evaluation timer (required by the blueprint) |
| `timer.office_failsafe` | Clears occupancy if it gets stuck (see the failsafe rules above) |
| `binary_sensor.office_occupied_effective` | On when occupied, force occupied or manual occupied is on; the Actions blueprint watches this |
| `binary_sensor.office_occupied` | Mirrors `input_boolean.office_occupied` |
| `binary_sensor.office_clear_blocked` | Problem sensor: on when occupied and something is blocking a clear |
| `binary_sensor.office_witb_override_active` | On when Automation Override or Force Occupied is on |
| `binary_sensor.office_failsafe_active` | On while the failsafe timer runs |
| `sensor.office_clear_blocked_reason` | Why clearing is blocked (`force`, `manual`, `sealed`, `evaluating`, ...) |
| `sensor.office_last_motion_age` | Minutes since last motion — useful for dashboards |

Actions package (`packages/witb_actions/office.yaml`):

| Entity | Purpose |
|---|---|
| `input_boolean.office_auto_lights_on` | Tagged by the automation when it turns lights on (required for a safe lights-off) |
| `input_boolean.office_keep_on` | Bind it to `blocking_entities`: while it is on, vacancy (off) actions are blocked |
| `input_boolean.office_auto_fan_on` | Tagged by the automation when it turns the fan on |
| `input_datetime.office_actions_night_start`, `input_datetime.office_actions_night_end` | Night window |
| `input_number.office_actions_brightness_day_pct`, `input_number.office_actions_brightness_night_pct` | Day and night brightness |
| `input_number.office_actions_fan_pct_day`, `input_number.office_actions_fan_pct_night` | Day and night fan speed |
| `input_number.office_actions_fan_runon_minutes`, `input_number.office_actions_fan_on_delay_seconds` | Fan run-on and on-delay |
| `input_number.office_actions_verify_attempts`, `input_number.office_actions_on_verify_attempts` | Verify retry counters |
| `timer.office_actions_cooldown` | Prevents rapid re-triggering |
| `timer.office_actions_soft_off`, `timer.office_actions_lights_verify`, `timer.office_actions_lights_on_verify` | Soft-off and lights-verify timers |
| `timer.office_actions_fan_runon`, `timer.office_actions_fan_on_delay` | Keeps the fan running after vacancy; delays fan on |
| `binary_sensor.office_actions_cooldown_active`, `binary_sensor.office_soft_off_active`, `binary_sensor.office_lights_verify_active`, `binary_sensor.office_fan_runon_active`, `binary_sensor.office_fan_on_delay_active`, `binary_sensor.office_in_night_window` | Status sensors for the timers and the night window (entity IDs come from the template `name:`, so only the cooldown one has `actions_`) |

> **Note:** the `input_number` helpers are generated without an initial value, so each starts at its minimum. Set the
> brightness, fan and failsafe numbers (entity more-info dialog, or **Settings → Devices & Services → Helpers**) before relying on them.

---

## Step 4 — Create automations in Home Assistant

Now create the actual automations from the imported blueprints. The labels below are the input names in the blueprint (the label shown in the UI is the input's `name`).

### 4a — WITB+ Occupancy automation

1. Go to **Settings → Automations & Scenes → Create Automation**.
2. Choose **Use Blueprint** → select **WITB+ (4.6.2)**.
3. Fill in the inputs:

| Input | What to select |
|---|---|
| `seal_door` (required) | Your room's main door contact sensor |
| `transition_doors` (required) | One or more doors you walk through to enter or leave (include the seal door if it is one) |
| `motion_sensor` (required) | Your PIR sensor inside the room |
| `occupancy_helper` (required) | `input_boolean.office_occupied` |
| `last_motion_helper` (required) | `input_datetime.office_last_motion` |
| `last_door_helper` (required) | `input_datetime.office_last_door` |
| `exit_eval_timer` (required) | `timer.office_exit_eval` |
| `last_exit_door_helper` | `input_datetime.office_last_exit_door` (optional, "door closes behind you" path) |
| `latched_helper` | `input_boolean.office_latched` (optional) |
| `automation_override` | `input_boolean.office_automation_override` (optional) |
| `force_occupied` | `input_boolean.office_force_occupied` (optional) |
| `manual_occupied` | `input_boolean.office_manual_occupied` (optional) |
| `failsafe_timer` | `timer.office_failsafe` (needed while `enable_failsafe` is on, which is the default) |
| `failsafe_timeout_helper` | `input_number.office_failsafe_timeout` (optional) |
| `entry_window_helper` | `input_number.office_entry_window_seconds` (optional) |

4. Save the automation.

### 4b — WITB+ Actions automation

1. Create another automation → **Use Blueprint** → select **V3 WITB+ Actions - Lights + Fan (3.7.0)**.
2. Fill in the inputs:

| Input | What to select |
|---|---|
| `occupied_effective` (required) | `binary_sensor.office_occupied_effective` |
| `automation_override` | `input_boolean.office_automation_override` |
| `blocking_entities` | `input_boolean.office_keep_on` (optional) |
| `cooldown_timer` | `timer.office_actions_cooldown` |
| `lights` | Your room's light entities |
| `auto_tag_lights` | `input_boolean.office_auto_lights_on` |
| `soft_off_timer` | `timer.office_actions_soft_off` (needed only if you enable `lights_soft_off_enabled`) |
| `lights_verify_timer` | `timer.office_actions_lights_verify` |
| `lights_verify_attempts_helper` | `input_number.office_actions_verify_attempts` |
| `night_start_helper`, `night_end_helper` | `input_datetime.office_actions_night_start`, `input_datetime.office_actions_night_end` |
| `brightness_day_helper`, `brightness_night_helper` | `input_number.office_actions_brightness_day_pct`, `input_number.office_actions_brightness_night_pct` |
| `fan_percentage_day_helper`, `fan_percentage_night_helper` | `input_number.office_actions_fan_pct_day`, `input_number.office_actions_fan_pct_night` |
| `fan_entity` | Your fan entity (if applicable) |
| `auto_tag_fan` | `input_boolean.office_auto_fan_on` |
| `fan_runon_timer` | `timer.office_actions_fan_runon` |
| `fan_runon_minutes_helper` | `input_number.office_actions_fan_runon_minutes` |
| `fan_on_delay_timer`, `fan_on_delay_seconds_helper` | `timer.office_actions_fan_on_delay`, `input_number.office_actions_fan_on_delay_seconds` |

Leave an input empty to skip that feature; only `occupied_effective` is required. The on-verify helpers
(`lights_on_verify_timer`, `lights_on_verify_attempts_helper`) are only needed if you turn on `lights_on_verify_enabled`.

**Lights-only room (no fan):** leave the fan inputs empty and also set `fan_turn_on_on_occupy` and `fan_turn_off_on_vacant` to `false`. Both default to `true`, and with no `fan_entity` or `fan_switches` the startup check posts a `WITB+ Actions: Config Warning` persistent notification.

3. Set the helper values (brightness, night window, fan speeds) or, without helpers, the matching number and time inputs on the automation.
4. Save the automation.

---

## Step 5 — Verify it works

### Check entities exist

Go to **Developer Tools → States** and search for `office`. You should see all the entities from the table in Step 3.

### Trigger a test

1. Walk into the room so the PIR sees motion — `input_boolean.office_occupied` should turn `on`, and `binary_sensor.office_occupied_effective` should become `on`. The lights bound to the Actions automation should turn on (if `light_gating_entity` is set, it must be `on`).
2. Close the seal door while you are inside — `input_boolean.office_latched` should turn `on`.
3. To clear the room, leave with a transition door open and the seal door open, and stay out of the PIR's view. After the exit timeout (`exit_timeout_seconds`, 60 seconds by default) `office_occupied` should turn `off`; the lights turn off after `lights_off_delay` (2 minutes by default).

A closed seal door blocks clearing, so a room you left with the seal door closed stays occupied until the door is opened and the exit timeout passes. `sensor.office_clear_blocked_reason` shows why a clear is blocked.

### Check the automation trace

If something doesn't fire as expected:

1. Go to **Settings → Automations**.
2. Click your WITB+ automation → **Traces** (top right).
3. The trace shows exactly which trigger fired and which conditions passed or failed.

---

## Adding more room types

### Hallways and stairways (no door)

Use **WITB Transit Room v2** instead of WITB+ Occupancy. It is WITB+ minus doors: motion, optional mmWave, override/force/manual controls and a failsafe. Its package produces `binary_sensor.<slug>_occupied_effective`, consumed by WITB Actions V3 like any WITB+ room.

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Hallway" \
  --template blueprints/automation/witb_transit_room/v2/witb_transit_room_package_template.yaml \
  --out packages/witb_transit
```

This writes `packages/witb_transit/hallway.yaml` (package key `hallway_witb`). Load it into `packages/` as in Step 3, then import the blueprint the same way as in Step 1:

```
https://raw.githubusercontent.com/asucrews/ha-blueprints/main/blueprints/automation/witb_transit_room/v2/witb_transit_room.yaml
```

Create an automation from **WITB Transit Room (2.0.3)** and bind `motion_sensor` (required: your PIR `binary_sensor`, no default), `occupancy_helper` and `last_motion_helper` to `input_boolean.hallway_occupied` and `input_datetime.hallway_last_motion`, and `failsafe_timer` to `timer.hallway_failsafe`. See the [Transit Room setup flow](blueprints/witb_transit_room.md#setup-flow) for the full steps.

### Bathroom fan from humidity

Humidity-driven fan control, separate from occupancy-based control. The generated package computes a humidity baseline and delta sensor for the room; the **Bathroom Fan From Humidity Delta (1.1.3)** blueprint reads that delta. The template needs your humidity sensor and fan entity as tokens, so put them in a small config file (for example `humidity_rooms.yaml`):

```yaml
rooms:
  - name: Master Bathroom
    tokens:
      __HUMIDITY_SENSOR__: sensor.master_bathroom_humidity
      __FAN_ENTITY__: fan.master_bathroom_exhaust
```

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --config humidity_rooms.yaml \
  --key-suffix _humidity \
  --template blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml \
  --out packages/humidity
```

This writes `packages/humidity/master_bathroom.yaml` (package key `master_bathroom_humidity`) with `sensor.master_bathroom_humidity_baseline` and `sensor.master_bathroom_humidity_delta`. Bind `delta_sensor` to the delta sensor and `fan_entity` to your fan. Without `--key-suffix` the package key would be `master_bathroom_witb`, the same as the occupancy package.

### Bedroom sleep guard

Prevents WITB+ from clearing occupancy while someone is in bed. No separate helpers needed — reuses the WITB+ v4 helpers already generated for the bedroom.

Import `blueprints/automation/witb_plus_bed_sensor/v1/witb_plus_bed_force_occupied.yaml` (**WITB+ Bed → Force Occupied (1.0.1)**) and bind:
- `bed_sensor` → your bed presence sensor
- `occupied_effective` → `binary_sensor.<slug>_occupied_effective`
- `force_occupied` → `input_boolean.<slug>_force_occupied`

---

## Next steps

- [`docs/blueprints/README.md`](blueprints/README.md) — full compatibility matrix and links to per-blueprint reference docs
- [`examples/`](../examples/README.md) — example YAML for packages and automations (the index marks the legacy ones)
- [`QUICKSTART.md`](QUICKSTART.md) — condensed reference once you know the flow
