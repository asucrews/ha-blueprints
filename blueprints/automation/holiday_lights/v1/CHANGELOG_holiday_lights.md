# CHANGELOG — Holiday Lights

## v1.0.0

Initial release.

- Added `Holiday Lights (1.0.0)` (`min_version: 2024.10.0`) following `STANDARDS.md` and `NAMING.md`.
- **Colour day & window:** Generalised noon-to-noon month boundary (`colour_start_time` default `12:00:00` to `white_time` default `00:00:00`), applying configured monthly `[r, g, b]` colours (`month_colors`, with runtime shape/range validation) at `brightness_pct` inside the window and `white_kelvin` (default `6500` K) outside it. Months with no configured entry or invalid entries stop safely with a logged reason.
- **Only-on targeting (`HL-P13`):** Never turns on an `"off"` light. Uses native `condition: state` (`match: all`, `state: "on"`) as an all-on fast path, falling back to `expand(lights) | selectattr('state', 'eq', 'on')` (plus `trigger.entity_id` on per-light triggers; note `expand()` flattens light groups on the mixed path). Stops with a logged reason only when neither any configured light nor the independent LIFX step acts.
- **Triggers & settle delays:** Supports `turned_on` (`300 ms`), `power_restored` (`1 s`), `white_override` (`1 s`, inside colour window only so outside-window white never self-triggers), `colour_start`, `white_time`, `ha_start` (`10 s`), `reloaded` (`automation_reloaded`), `override_off`, `blocker_off`, and manual UI runs in `mode: restart`, re-evaluating controls, `now()`, and colour/theme maps in `actions:` after any settle delay.
- **Optional LIFX effects:** Supports an optional single `lifx_light`, `lifx_effect_enabled` toggle, and `month_themes` map, running independently of whether any `lights` are `"on"`; calls `lifx.effect_move` (`power_on: false`, `continue_on_error: true`) inside the window when the LIFX light is `"on"` and the month has a valid theme, and calls `lifx.effect_stop` (`continue_on_error: true`) before white outside the window when the LIFX light is `"on"`. Guarded so the blueprint works without the LIFX integration installed.
- **Controls & Gating:** Supports `automation_override`, `blocking_entities`, and `extra_conditions` with fail-closed evaluation on `"on"`, `unknown`, `unavailable`, or missing states (`[]` defaults pass).
