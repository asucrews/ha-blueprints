# CHANGELOG — Restart Hook Test

## v1.1.0

- New optional inputs `lights` (light entities, default empty) and
  `light_action` (`none` / `turn_on` / `turn_off`, default `none`): unless
  the lights list is empty or the action is `none`, the script calls
  `light.turn_on` / `light.turn_off` on them before the delay, with no
  `continue_on_error` so a failing light call fails the hook visibly.
- Defaults behave exactly as v1.0.0 (no light call).

## v1.0.0

Initial release.

- Script blueprint (`mode: parallel`, `max_exceeded: silent`) that logs the hook variables (`reason`, `clean`, `previous_version`, each `n/a` when absent), sleeps `delay_seconds` (0–60, default `0`), and confirms with `{"ok": succeed}` (`succeed` default `true`).
