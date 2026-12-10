# ha-blueprints

Home Assistant blueprints and helper package generators.

This repository holds 41 blueprints (the docs checker counts 41). The center is a WITB+ occupancy/action
workflow; the rest cover lighting, switches and remotes, garage doors, locks, notifications and vacuum. The WITB family:
- Occupancy inference for enclosed rooms (`WITB+ v4`)
- Occupancy inference for transit areas / hallways (`WITB Transit Room v2`, WITB+ minus doors; v1 legacy)
- Bedroom sleep guard to prevent false vacancy while in bed (`WITB+ Bed → Force Occupied v1`)
- Actions control for lights/fan (`V3 WITB+ Actions - Lights + Fan`)
- Bathroom fan control from humidity delta (`Bathroom Fan From Humidity Delta`)
- Vacuum Job Manager automation for iRobot jobs + helper state + optional WITB overrides
- Optional resilient light hook scripts for VZW31-SN and ZEN71 smart-bulb setups

## Quick Links

- Getting started (full guide): [`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md)
- Getting started (quick start): [`docs/QUICKSTART.md`](docs/QUICKSTART.md)
- Blueprint docs index: [`docs/blueprints/README.md`](docs/blueprints/README.md)
- Example configs: [`examples/README.md`](examples/README.md)
- Reference links: [`references/README.md`](references/README.md)
- Naming standards: [`NAMING.md`](NAMING.md)
- Blueprint standards: [`STANDARDS.md`](STANDARDS.md)
- Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md)
- Doc backlog: [`todo.md`](todo.md)

## Active Blueprint Files

Every active blueprint, its version, minimum Home Assistant version, source file and doc page is listed in the
[blueprint docs index](docs/blueprints/README.md) (kept in sync with the YAML by CI). Blueprints by folder:
[`blueprints/automation/`](blueprints/automation/README.md) and [`blueprints/script/`](blueprints/script/README.md).

## Helper Packages and Generators

Run from repo root. The generator writes `<room slug>.yaml` per room into `--out`. Generated `packages/` folders are
git-ignored. Give each template its own `--out` folder and `--key-suffix` so two packages for one room never share a
package key. See [`docs/GETTING_STARTED.md`](docs/GETTING_STARTED.md) for the full walk-through.

1. Generate occupancy helpers/templates (package key `<slug>_witb`):

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" "Master Bathroom Toilet" \
  --template blueprints/automation/witb_plus/v4/witb_plus_package_template.yaml \
  --out packages/witb
```

2. Generate actions helpers (package key `<slug>_witb_actions`):

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Office" "Master Bathroom Toilet" \
  --key-suffix _witb_actions \
  --template blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan_package_template.yaml \
  --out packages/witb_actions
```

3. Generate bathroom humidity helper packages. The template needs the `__HUMIDITY_SENSOR__` and `__FAN_ENTITY__`
   tokens per room, set under `tokens:` in a `--config` file (see
   [`blueprints/README_generate_witb_packages_templated.md`](blueprints/README_generate_witb_packages_templated.md)):

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --config humidity_rooms.yaml \
  --key-suffix _humidity \
  --template blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan_package_template.yaml \
  --out packages/humidity
```

Generated files are helper/package YAML files. Automations are created in the Home Assistant UI from blueprints.

4. Vacuum helpers: generate from the template so the entity IDs carry the vacuum's name (`roomba_vacjob_*` below):

```bash
python3 blueprints/generate_witb_packages_templated.py \
  --rooms "Roomba" \
  --key-suffix _vacuum \
  --template blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager_package_template.yaml \
  --out packages/vacuum
```

```yaml
# Ensure packages are loaded in Home Assistant
homeassistant:
  packages: !include_dir_merge_named packages/
```

## Repository Layout

- `blueprints/automation/`: current blueprint work.
- `blueprints/script/`: current script blueprint work.
- `docs/`: setup guides, implementation docs and blueprint compatibility matrix.
- `examples/`: copy-ready package and automation examples.
- `references/`: official Home Assistant docs links and third-party references.
- `tools/`: utility scripts and validation helpers.
- `legacy/v1/`: older blueprint collection and docs.

## Legacy

Older content remains under [`legacy/v1/README.md`](legacy/v1/README.md).
