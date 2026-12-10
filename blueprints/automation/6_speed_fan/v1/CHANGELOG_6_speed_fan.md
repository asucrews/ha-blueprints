# CHANGELOG — 6 Speed Ceiling Fan Remote

## v1.2.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.2.0

Brought up to `STANDARDS.md` and added multi-code matching, `input_number` light toggle support, optional speed percentage updates, and an optional echo filter.

- **Header & docs (Section 1):** Bumped to `1.2.0` and structured `description` into `HOW IT WORKS`, `CONTROLS (priority order)`, and `KNOWN LIMITS (v1.2.0)`.
- **Inputs & sections (Sections 2–3):** Grouped inputs into `Event`, `Helpers`, `RF codes`, `Echo filter (optional)`, and `Controls & Gating (optional)` (`automation_override`, `blocking_entities`, `extra_conditions`), added selectors and descriptions to all inputs, added defaults (`""` for helpers and RF codes so buttons or helpers can remain unmapped), allowed `protocol` `0` (min `0`) to match any protocol while keeping default `4`, allowed `light_state` to accept either `input_boolean` or `input_number`, and added optional `percentage` (`input_number`), `ignore_entity` (`script` / `automation`), and `ignore_seconds` (`0`–`30` s).
- **Bug fixes:**
  - **Direction matching:** Fixed the `code_direction` comparison so `event_code` and configured direction codes are both parsed and compared as integers instead of comparing an int to a raw string.
  - **Manual runs:** Guarded `trigger` access so running actions manually from the UI is a clean no-op instead of failing on undefined `trigger.event`.
- **Syntax, concurrency & robustness (Sections 4–6):** Migrated to `triggers:` / `conditions:` / `actions:`, added trigger ID `rf_code`, documented the `mode: single` (`max_exceeded: silent`) reason, added `has_value()` and numeric guards before every helper read, and added one shared guard sequence before the `choose` block.
- **Package template (Section 7):** Added [`6_speed_fan_package_template.yaml`](./6_speed_fan_package_template.yaml) defining generic helper templates (`input_boolean` fan state, `0`–`100` `input_number` light brightness and speed percentage, and `input_select` speed preset `off`/`1`–`6` and direction `forward`/`reverse`).
- **Deliberate behaviour additions (off/unchanged by default):**
  - **Multiple codes per button:** Each `code_*` input accepts a single integer code, comma/space-separated codes, or a YAML list; if a code appears in multiple buttons, the first match in priority order (`light`, `fan`, `preset_1`–`preset_6`, `direction`) wins.
  - **Light `input_number` toggle:** When `light_state` is an `input_number`, pressing the light button toggles between `min` and `max` attributes (defaulting to `0` and `100`: `> min` sets `min`, otherwise `max`); unavailable or non-numeric helpers stop cleanly with no write.
  - **Speed `percentage` + `fan_state` turn-on:** When `percentage` is configured, pressing preset `1`–`6` also turns `fan_state` on (if configured and currently off) and sets `percentage` to `(n * 100 / 6) | int` (`16`, `33`, `50`, `66`, `83`, `100`). Leaving `percentage` empty keeps preset-only behaviour.
  - **Echo filter:** When `ignore_entity` and `ignore_seconds > 0` are configured, events arriving within `ignore_seconds` of `ignore_entity`'s `last_triggered` timestamp are ignored.

## v1.1.0

Promoted from legacy and removed instance-specific RF code defaults.

- Promoted `6_speed_fan.yaml` from legacy into `blueprints/automation/6_speed_fan/v1/` with updated `source_url`, `author: asucrews`, and `Version: 1.1.0` description line.
- Removed default RF codes from all 9 code inputs (`code_light`, `code_fan`, `code_preset_1`–`code_preset_6`, `code_direction`); each instance must now supply its own remote codes.
- Kept the generic `protocol` default (`4`) and `rf_event` default (`esphome.rf_code_received`).
- Preserved trigger, variable extraction, and `choose` action logic (`mode: single`, `max_exceeded: silent`).
