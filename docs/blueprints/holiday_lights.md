# Holiday Lights

Implementation documentation for `holiday_lights.yaml` (`v1.1.1`).

## Source

- Blueprint: `blueprints/automation/holiday_lights/v1/holiday_lights.yaml`
- Blueprint README: `blueprints/automation/holiday_lights/v1/README_holiday_lights_v1.md`
- Changelog: `blueprints/automation/holiday_lights/v1/CHANGELOG_holiday_lights.md`
- Example: `examples/holiday_lights/exterior_lights_automation.yaml`

## Scope

Applies monthly RGB holiday colours to already-on lights during a configurable daily colour window, switches already-on lights to white outside that window, re-applies the monthly colour if white mode (`color_mode: color_temp`) is selected during colour hours, and optionally runs a moving LIFX theme on a single LIFX light.

- **Does:**
  - Generalise the noon-to-noon colour day (`colour_start_time` to the next `colour_start_time`, default `12:00:00` → `00:00:00` colour window).
  - Validate `month_colors` (`"1"`–`"12"` → `[r, g, b]` integers `0`–`255`) and `month_themes` (`"1"`–`"12"` → non-empty string) inside `actions:` after any settle delay.
  - Target only lights that are already `"on"` via a scoped `expand()` (`HL-P14` / `HL-P15`) recomputed immediately before every `light.turn_on` call (after any settle delay or `lifx.effect_stop`), expanding HA Light Groups to `"on"` members and dropping integration aggregates (`entity_id` list attribute, `is_hue_group: true`, or `lights` list attribute) on all paths (including `trigger.entity_id` on per-light triggers).
  - Record dropped aggregates and `light.turn_on` skip reasons as aliased no-op trace steps even when an independent `lifx_light` call runs.
  - Reapply on `turned_on` (`300 ms`), `power_restored` (`1 s`), `white_override` (`1 s`, inside colour window only), `colour_start`, `white_time`, `ha_start` (`10 s`), `reloaded`, `override_off`, `blocker_off`, and manual UI runs.
  - Guard optional `lifx.effect_move` and `lifx.effect_stop` calls (`continue_on_error: true`) behind `has_lifx_light`, `lifx_effect_enabled`, and native `condition: state` (`state: "on"`), and use `continue_on_error: true` on both `light.turn_on` calls so a single failing light never aborts remaining lights or LIFX commands.
  - Verify commanded lights and LIFX effect after a `15 s` settle (up to 3 checks, up to 2 retries on checks 1 and 2, checking only targets commanded on the first pass and re-checking controls and live states before retry commands), and log a `system_log.write` warning naming missed targets if anything still misses on check 3.
  - Enforce fail-closed `automation_override`, `blocking_entities`, and `extra_conditions` initially, after settle delays, and after every awaited service call that can lead to another command (`lifx.effect_stop`, RGB `light.turn_on`).
- **Does not:**
  - Turn on lights that are `"off"`, `unavailable`, or `unknown`.
  - Act on months with no entry or invalid entries in `month_colors`.
  - Override manual changes outside the colour window, or re-send `white_kelvin` / `lifx.effect_stop` on `white_override` outside the colour window (`white_time` still stops the LIFX effect).
  - Apply `respect_others` (overriding white changes during colour hours is intentional).

## Min HA Version

`2026.12.1` (the release the author runs and tests on; the features used need at least `2024.10.0`: plural `triggers:`/`conditions:`/`actions:` and `- trigger:` syntax [`2024.10.0`, HA 2024.10 release notes], `- action:` syntax [`2024.8.0`, HA 2024.8 release notes], collapsible input sections with `icon`/`description` and templated `enabled:` on triggers [`2024.6.0`, HA 2024.6 release notes / blueprint schema], `color_temp` selector `unit: kelvin` [`2023.12.0`, [`home-assistant/core#103799`](https://github.com/home-assistant/core/pull/103799) / [`home-assistant/frontend#18627`](https://github.com/home-assistant/frontend/pull/18627)], `condition` selector [`2023.8.0`, HA 2023.8 release notes], `entity` selector `filter:` list syntax [`2023.4.0`, `home-assistant/core#87536`], `color_temp_kelvin` in `light.turn_on` [`2022.11.0`, HA 2022.11 release notes], `if`/`then`/`else`, `stop:`, `continue_on_error: true`, `match: all`, and `match: any` on state conditions [`2022.5.0`, HA 2022.5 release notes], `is_state` Jinja test [`2021.12.0`], `is_number` Jinja helper [`2021.4.0`], `object` selector [`2021.2.0`, HA 2021.2 release notes], `repeat` [`0.113+`], `system_log.write`, and `timedelta()` in Jinja templates [`0.116+` / HA templating]).

## Inputs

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
| `controls` | `automation_override` | `entity` (`input_boolean`) | `[]` | When ON, unavailable, unknown, or missing, skips all actions; `"off"` reconciles |
| `controls` | `blocking_entities` | `entity` (`input_boolean` / `binary_sensor`, multiple) | `[]` | When any is ON, unavailable, unknown, or missing, skips all actions; `"off"` reconciles |
| `controls` | `extra_conditions` | `condition` | `[]` | Additional conditions evaluated before acting (and after settle delays) |

## Behavior

- **Mode:** `restart` (a newer trigger supersedes any in-flight settle delay; safe because all `light.turn_on` and `lifx.effect_*` calls are idempotent).
- **Triggers:**
  - `turned_on`: state trigger on `lights` from `"off"` to `"on"` (`300 ms` settle).
  - `power_restored`: state trigger on `lights` from `unavailable` / `unknown` to `"on"` (`1 s` settle).
  - `white_override`: state trigger on `lights` (`attribute: color_mode`, `to: color_temp`, `1 s` settle).
  - `colour_start`: `time` trigger at `colour_start_time` (immediate).
  - `white_time`: `time` trigger at `white_time` (immediate).
  - `ha_start`: `homeassistant` `start` event (`10 s` settle).
  - `reloaded`: `automation_reloaded` event (immediate).
  - `override_off` / `blocker_off`: state triggers `to: "off"` (enabled when configured) that fire when a gate entity changes to `"off"` to reconcile currently-on lights once gating clears.
- **Conditions:**
  - Uses native `condition: state` with `match: any` and `state: ["on", unknown, unavailable]` inside `not` for `automation_override` and `blocking_entities` (so `"on"`, `unknown`, `unavailable`, and missing entities fail closed while `[]` defaults pass).
  - Short-circuits `white_override` outside the colour window via an `or` condition so setting white at `white_time` never causes a self-restart loop.
- **Actions:**
  1. Evaluates `automation_override`, `blocking_entities` (positive-match native `if` guards with `else: stop`), and `extra_conditions`, catching manual UI runs too.
  2. Runs the trigger-specific settle delay (`10 s` for `ha_start`, `1 s` for `power_restored`/`white_override`, `300 ms` for `turned_on`, none for schedule/reload/gating/manual), and re-checks controls after any delay.
  3. Evaluates `now()`, `eval_in_colour_window`, `eval_color_status`, `eval_target_rgb`, `eval_has_valid_theme`, and `eval_target_theme` directly inside `actions:`, stopping with a logged reason if time inputs are invalid, `month_colors` is invalid or unconfigured for the colour-day month, or `white_override` fired outside the window.
  4. Outside the colour window, independently stops any LIFX effect first via `lifx.effect_stop` (`continue_on_error: true`) when `lifx_light` is configured, enabled, and natively `"on"`, then re-checks controls natively (`automation_override`, `blocking_entities`, `extra_conditions`) before proceeding.
  5. Immediately before calling `light.turn_on` (after any settle delay or `lifx.effect_stop`), recomputes `eval_light_resolution` (`eval_on_lights`, `eval_dropped_aggregates`, `eval_expanded_count`) via `expand(lights)` combined with `expand(trigger.entity_id)` on per-light triggers, flattening HA Light Groups to currently-on members and dropping integration aggregates (`entity_id` list attribute, `is_hue_group: true`, or `lights` list attribute). Records an aliased no-op step whenever aggregates are dropped or `light.turn_on` is skipped (`uuid_or_no_expand`, `aggregates_dropped`, `none_on`, `no_lights_configured`), even when the LIFX call runs.
  6. Inside the colour window: applies `eval_target_rgb` at `brightness_pct` to `eval_on_lights` (`continue_on_error: true`, when non-empty), re-checks controls natively (`automation_override`, `blocking_entities`, `extra_conditions`), and independently (if `lifx_light` is configured, `lifx_effect_enabled` is true, `eval_has_valid_theme` is true, and `lifx_light` is natively `"on"`) starts `lifx.effect_move` (`power_on: false`, `continue_on_error: true`).
  7. Outside the colour window: applies `white_kelvin` at `brightness_pct` to `eval_on_lights` (`continue_on_error: true`, when non-empty). Stops with a logged reason only if neither any configured light nor the eligible LIFX call ran.
  8. Post-command verification & retries (`repeat: count: 3`): waits `15 s` before each check, re-checks controls, then computes `verify_status` (`verify_missed_lights` and `verify_theme_missed`) from live states for first-pass-commanded targets only (`eval_on_lights` still `"on"`, and `lifx_light` only if the first pass sent its LIFX command). Colour window checks `hs_color` within `15°` hue (wrapping at `360°`) and `20` saturation of target RGB converted to HS (saturation-only if target saturation `< 20`), requires `color_mode != "color_temp"`, skips incapable lights and leaves out `lifx_light` (and any light reporting `effect == "effect_move"`) while a theme is expected, and ignores `"off"`/`unavailable`/`unknown` lights. Outside the window checks `color_mode == "color_temp"` within `300 K` of `white_kelvin` clamped to each light's `min_color_temp_kelvin`/`max_color_temp_kelvin`. LIFX `effect` is checked for `== "effect_move"` inside the window with an active theme, and `!= "effect_move"` outside it. Stops early once everything is verified; on checks 1 and 2 retries only missed lights/effect after re-checking controls and live states (never sending RGB to `lifx_light` on an effect-only retry; outside the window, white misses are recomputed with the full white check after any retry `lifx.effect_stop` before white `light.turn_on`); on check 3 logs a `system_log.write` warning naming anything still missed.

## Known Limits

- **Registry-UUID values for `lights` (scoped exception to `SS-P11` / `HL-P14`):** Whole-group paths (`colour_start`, `white_time`, `ha_start`, `reloaded`, `override_off`, `blocker_off`, and manual UI runs) cannot expand registry UUIDs (`expand()` returns empty), so `light.turn_on` is skipped with an aliased no-op trace step (and a logged stop reason if no LIFX call runs; independent `lifx_light` calls still run if `lifx_light` is natively `"on"`). Per-light triggers (`turned_on`, `power_restored`, `white_override`) still work with registry UUIDs via Home Assistant's resolved `trigger.entity_id` (and filter Light Groups / aggregates). Standard UI entity-ID lists expand normally on all paths. All other inputs (`lifx_light`, `automation_override`, `blocking_entities`) stay strictly native-only.
- **Light groups and integration groups (Hue rooms/zones):** `expand()` flattens Home Assistant light groups into their member entities on every path (including `trigger.entity_id` on per-light triggers), so only members currently `"on"` are commanded directly instead of the group entity (never forwarding `light.turn_on` to `"off"` members). Integration-level groups/aggregates (such as Hue rooms or zones) survive `expand()` without an `entity_id` member list; any expanded entity with an `entity_id` list attribute, `is_hue_group: true`, or a `lights` list attribute is dropped on all paths with an aliased no-op trace step. List individual lights in `lights`, not integration groups.
- `override_off` and `blocker_off` trigger when a configured gate entity changes `to: "off"` (including from `unavailable`/`unknown`), which is safe because only currently-on lights are ever commanded.
- Deleted registry UUIDs fail automation validation at load/reload until reselected or cleared.
- `white_override` is ignored outside the colour window (no self-trigger loop at `white_time`; manual outside-window colour or white changes do not re-send `white_kelvin` or stop the LIFX effect, while `white_time` still stops it).
- `mode: restart` supersedes any in-flight settle delay when a newer trigger arrives (if `lights` uses registry UUIDs and two lights turn on within 300 ms, only the latest `trigger.entity_id` is coloured).
- Manual UI runs skip top-level conditions and evaluate all controls, window, month colour, and currently-on lights in `actions:`.
- LIFX and `light.turn_on` calls use `continue_on_error: true` so a single light or LIFX integration failure does not abort the rest of the pass or skip post-command verification.
- Post-command verification keeps `current: 1` for `15 s` on a clean run (up to ~`45 s` of delays plus call time across 2 retries); a newer trigger supersedes it via `mode: restart`. Brightness is not verified so manual dimming is preserved, though a manual colour (or white-temperature) change during the check window on a light the run commanded may be reverted by a retry.
- Unresolvable or ambiguous registry-UUID `lifx_light`: when `lifx_light` is given as a registry UUID (no state under its own value), the blueprint resolves it to the single `light.*` entity in `device_entities(device_id(uuid))` with matching `config_entry_id`. If zero or multiple `light.*` entities match (unresolvable or ambiguous UUID), effect verification and effect retries are skipped (with no warning). While a moving theme is expected, any light with `effect == "effect_move"` is still excluded from the colour check so a running strip listed in both `lifx_light` (by UUID) and `lights` (by entity ID) gets no RGB retry and no false warning.

## Setup Order

1. Confirm your target light entities are in Home Assistant and support RGB colour (`rgb_color`) and white colour temperature (`color_temp_kelvin`).
2. Install `blueprints/automation/holiday_lights/v1/holiday_lights.yaml`.
3. Create an automation from `Holiday Lights (1.1.1)` and select `lights`, `month_colors`, `colour_start_time`, `white_time`, `brightness_pct`, and `white_kelvin`.
4. Optionally configure **LIFX effects (optional)** (`lifx_light`, `lifx_effect_enabled`, `month_themes`) and **Controls & Gating (optional)** (`automation_override`, `blocking_entities`, `extra_conditions`).
