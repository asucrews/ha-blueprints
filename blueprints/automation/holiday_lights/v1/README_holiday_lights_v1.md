# Holiday Lights v1

Automation blueprint (`v1.1.1`) for monthly holiday RGB colours during a daily
colour window, white light outside that window, white-override re-application
during colour hours, optional moving LIFX theme effects, post-command
verification/retries, and optional override/blocker/condition gating. Only lights
that are already `"on"` are commanded; no helper entities or companion package
template are required.

## Files

- `holiday_lights.yaml` — automation blueprint (`v1.1.1`).
- `CHANGELOG_holiday_lights.md` — version history.

## What the Blueprint Does

- **Colour day & window:**
  - The colour day runs from `colour_start_time` (default `12:00:00`) until the
    next `colour_start_time`, generalising the noon-to-noon month rule (hours
    from `00:00:00` up to `colour_start_time` belong to the previous day's
    month).
  - Within that colour day, the colour window spans `[colour_start_time,
    white_time)` (supporting both cross-midnight windows such as `12:00:00` →
    `00:00:00` and same-day windows; if `colour_start_time == white_time`, the
    colour window is empty).
  - Month entries in `month_colors` are validated at runtime in `actions:`
    (mapping of `"1"`–`"12"` to `[r, g, b]` integers `0`–`255`). Months without
    an entry or with malformed entries are treated as having no colour and stop
    with a logged reason without issuing any service call.
- **Triggers (`mode: restart`):**
  1. `turned_on`: any light in `lights` transitions `"off"` → `"on"` (`300 ms` settle delay).
  2. `power_restored`: any light in `lights` transitions `unavailable` / `unknown` → `"on"` (`1 s` settle delay).
  3. `white_override`: any light in `lights` changes `color_mode` to `color_temp` (`1 s` settle delay; short-circuited in top-level `conditions:` and post-delay `actions:` outside the colour window, so outside-window white changes do not re-send `white_kelvin` or call `lifx.effect_stop` — `white_time` still stops any running effect).
  4. `colour_start`: daily time trigger at `colour_start_time` (immediate; colours lights that are already `"on"`).
  5. `white_time`: daily time trigger at `white_time` (immediate; stops optional LIFX effect and sets white on currently-on lights).
  6. `ha_start`: Home Assistant `start` event (`10 s` settle delay).
  7. `reloaded`: `automation_reloaded` event (immediate reconcile).
  8. `override_off` / `blocker_off`: state triggers (`to: "off"`, enabled only when configured) that fire when a gate entity changes to `"off"` (including from `"on"`, `"unavailable"`, or `"unknown"`) to reconcile currently-on lights once gating clears.
- **Controls (priority order):**
  1. `automation_override` ON, unavailable, or unknown → skips all actions; when it transitions to `"off"`, reconciles currently-on lights.
  2. `blocking_entities` (any ON, unavailable, or unknown) → skips all actions; when the last one transitions to `"off"`, reconciles currently-on lights.
  3. `extra_conditions` → evaluated in `actions:` before acting (and re-checked after any settle delay and after every awaited service call that can lead to another command).
  Override and blocking entities fail closed on `"on"`, `"unavailable"`, `"unknown"`, or missing state (`[]` defaults pass, and valid entity registry UUIDs resolve natively; a deleted registry UUID fails automation validation at load/reload).
- **Actions:**
  - Re-evaluates controls, `now()`, colour-day month, `month_colors`, and `month_themes` inside `actions:` after any settle delay, and re-checks controls natively after `lifx.effect_stop` (before white `light.turn_on`) and after RGB `light.turn_on` (before `lifx.effect_move`).
  - Inside the colour window: sets currently-on lights to the month's `[r, g, b]` at `brightness_pct` (default `100`) with `continue_on_error: true`. Independently of whether any `lights` are `"on"`, if `lifx_light` is configured, `lifx_effect_enabled` is true, `lifx_light` is natively `"on"`, and `month_themes` has a valid non-empty string theme for the colour-day month, calls `lifx.effect_move` (`power_on: false`, `continue_on_error: true`).
  - Outside the colour window: independently, if `lifx_light` is configured, `lifx_effect_enabled` is true, and `lifx_light` is natively `"on"`, calls `lifx.effect_stop` (`continue_on_error: true`) first, re-checks controls, then sets currently-on lights to `white_kelvin` (default `6500` K) at `brightness_pct` with `continue_on_error: true`.
  - **Verification & retries (`v1.1.0`):** After any commanded run, waits `15 s` before each of up to 3 checks (re-checking `automation_override`, `blocking_entities`, and `extra_conditions` after each wait and between chained retry commands). Verifies only the targets the first pass commanded (`eval_on_lights` still `"on"`, and `lifx_light` only if the first pass sent its LIFX command). Only `"on"` lights with the matching `supported_color_modes` are checked (`hs_color` within `15°` hue / `20` saturation in the colour window, saturation-only below `20`, `color_mode != "color_temp"`, skipping `lifx_light` and any light reporting `effect == "effect_move"` while a theme is expected; outside the window, `color_mode == "color_temp"` within `300 K` of clamped `white_kelvin`). Brightness is not checked. `lifx_light` (when commanded on the first pass and still `"on"`) is checked for `effect == "effect_move"` inside the window with a valid theme and `effect != "effect_move"` outside it (a registry-UUID `lifx_light` is resolved to the single `light.*` entity in `device_entities(device_id(uuid))` with matching `config_entry_id`; unresolvable or ambiguous UUIDs with zero or multiple matches skip effect verification/retries with no warning). Checks 1 and 2 retry only missed targets (never sending RGB to `lifx_light` on an effect-only retry; outside the window, white misses are recomputed with the full white check after any retry `lifx.effect_stop` and before white `light.turn_on`); if anything still misses on check 3, logs a `system_log.write` warning naming the missed lights and/or theme.
  - **Only-on targeting (`HL-P14` / `HL-P15`):** No native `match: all` fast path is used (a Light Group reports `"on"` when a single member is `"on"` and would forward `light.turn_on` to `"off"` members). Instead, `eval_light_resolution` / `eval_on_lights` is recomputed immediately before every `light.turn_on` call (after any settle delay or `lifx.effect_stop`) using `expand(...)` across `lights` (and `trigger.entity_id` on per-light triggers). Any expanded entity that still looks like an integration aggregate (`entity_id` list attribute, `is_hue_group: true`, or `lights` list attribute — such as Hue rooms/zones) is dropped on all paths, leaving only `"on"` individual lights. List individual lights in `lights`, not integration groups. When aggregates are dropped or `light.turn_on` is skipped (`uuid_or_no_expand`, `aggregates_dropped`, `none_on`, `no_lights_configured`), the reason is recorded as an aliased no-op step even when the independent LIFX step runs. Stops with a logged reason only if neither any configured light nor the LIFX effect acted.

## Key Inputs

| Input Group | Input | Type | Default | Purpose |
|---|---|---|---|---|
| `lights` | `lights` | `entity` (`light`, multiple) | required | Individual lights (or HA Light Groups, not integration groups) to colour or switch to white when already `"on"` |
| `schedule` | `month_colors` | `object` (`"1"`–`"12"` → `[r, g, b]`) | 7 seasonal colours | Monthly RGB colour map (`0`–`255` integer triples) |
| `schedule` | `colour_start_time` | `time` | `"12:00:00"` | Daily start of colour day and colour window |
| `schedule` | `white_time` | `time` | `"00:00:00"` | Daily switch-to-white time (end of colour window) |
| `schedule` | `brightness_pct` | `number` (`1`–`100` %) | `100` | Brightness percentage applied to colour and white calls |
| `schedule` | `white_kelvin` | `color_temp` (`2000`–`6500` K) | `6500` | White colour temperature outside the colour window |
| `lifx` | `lifx_light` | `entity` (`light`) | `[]` | Optional single LIFX light for animated month themes |
| `lifx` | `lifx_effect_enabled` | `boolean` | `true` | Enables `lifx.effect_move` / `lifx.effect_stop` when `lifx_light` is set |
| `lifx` | `month_themes` | `object` (`"1"`–`"12"` → `string`) | `{}` | Optional monthly LIFX theme map |
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | Fail-closed override boolean |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | Fail-closed blocking entities |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions checked before acting |

## Setup

1. Create an automation from `Holiday Lights (1.1.1)` in the Home Assistant UI (or YAML).
2. Select `lights`, review `month_colors`, and adjust `colour_start_time`, `white_time`, `brightness_pct`, and `white_kelvin` as needed.
3. Optionally configure `lifx_light`, `lifx_effect_enabled`, and `month_themes` under **LIFX effects (optional)** (leave `lifx_light` empty if you do not use LIFX).
4. Optionally configure **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`).

## Standards Notes

- **"Respect other automations" (`STANDARDS.md` §3):** Not applied (`HL-P11`). Re-applying the configured holiday colour when someone (or another automation) sets white during the colour window (`white_override`) is an explicit user requirement (`HL-U2`).
- **Scoped `expand()` exception for `lights` (`SS-P11` / `HL-P14` / `HL-P15`):** Home Assistant has no native condition or target filter that returns the `"on"` subset of a multi-entity input (and a Light Group's state is `"on"` even when some members are `"off"`). Every `light.turn_on` call therefore computes `expand(...)` immediately before acting (after any settle delay or `lifx.effect_stop`), flattening Light Groups to currently-on members only on both whole-group paths and per-light triggers (`trigger.entity_id`), and dropping any expanded entity that still looks like an integration aggregate (`entity_id` list attribute, `is_hue_group: true`, or `lights` list attribute — such as Hue rooms/zones) so it cannot forward `light.turn_on` to off members. List individual lights in `lights`, not integration groups. Because `expand()` returns empty for entity registry UUIDs, registry-UUID values for `lights` are skipped on all whole-group paths (`colour_start`, `white_time`, `ha_start`, `reloaded`, `override_off`, `blocker_off`, and manual UI runs), except on per-light triggers (`turned_on`, `power_restored`, `white_override`), which use Home Assistant's resolved `trigger.entity_id` (and also filter Light Groups / aggregates). Whenever aggregates are dropped or `light.turn_on` is skipped (`uuid_or_no_expand`, `aggregates_dropped`, `none_on`, `no_lights_configured`), an aliased no-op step is recorded in the trace even when the independent `lifx_light` call runs. Standard UI entity-ID lists work on all paths. All other inputs (`lifx_light`, `automation_override`, `blocking_entities`) remain strictly native-only.
- **Mode (`STANDARDS.md` §4 / `HL-P5`):** Uses `mode: restart` because all `light.turn_on` and `lifx.effect_*` commands are idempotent and a newer trigger should supersede any in-flight settle delay.
- **Companion package template (`STANDARDS.md` §7):** None needed; this blueprint requires no helper entities.
- **Minimum Home Assistant version (`2026.12.1`):** The release the author runs and tests on. The features used need at least `2024.10.0`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax (`2024.10.0`, HA 2024.10 release notes), `- action:` syntax (`2024.8.0`, HA 2024.8 release notes), collapsible input sections and templated `enabled:` on triggers (`2024.6.0`, HA 2024.6 release notes), `color_temp` selector `unit: kelvin` (`2023.12.0`, [`home-assistant/core#103799`](https://github.com/home-assistant/core/pull/103799) / [`home-assistant/frontend#18627`](https://github.com/home-assistant/frontend/pull/18627)), `condition` selector (`2023.8.0`, HA 2023.8 release notes), `entity` selector `filter:` list syntax (`2023.4.0`, `home-assistant/core#87536`), `color_temp_kelvin` in `light.turn_on` (`2022.11.0`, HA 2022.11 release notes), `if`/`then`/`else`, `stop:`, `continue_on_error: true`, and `match: all`/`match: any` on state conditions (`2022.5.0`, HA 2022.5 release notes), `object` selector (`2021.2.0`, HA 2021.2 release notes), and `timedelta()` in templates (`0.116+` / HA templating).
