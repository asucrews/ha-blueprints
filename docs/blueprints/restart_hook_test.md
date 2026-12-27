# Restart Hook Test

Implementation documentation for `restart_hook_test.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/script/restart_hook_test/v1/restart_hook_test.yaml`
- Family README: `blueprints/script/restart_hook_test/README.md`
- Version README: `blueprints/script/restart_hook_test/v1/README_restart_hook_test_v1.md`
- Changelog: `blueprints/script/restart_hook_test/v1/CHANGELOG_restart_hook_test.md`
- Example: `examples/restart_hook_test/restart_hook_test_scripts.yaml`
- Runtime test: `tests/restart_hook_test_runtime.py`

## Scope

Exercises the Restart Hooks integration's hook success contract with a real script run.

- **Does:** Write one `system_log.write` warning with the hook label and variables, optionally command lights, sleep `delay_seconds`, and confirm with `{"ok": succeed}`.
- **Does not:** Touch any helper or notification; implement any real pre/post work.

## Min HA Version

`2026.12.1` (uses `action:` syntax and collapsible input sections).

## Inputs

### Hook identity

| Input | Type | Default | Purpose |
|---|---|---|---|
| `label` | `text` | `""` | Short label written into the log line (for example `pre` or `post`) |

### Behavior

| Input | Type | Default | Purpose |
|---|---|---|---|
| `delay_seconds` | `number` (`0–60`, `s`) | `0` | Seconds to sleep before confirming (`0` confirms at once; past the hook timeout exercises the timeout path) |
| `succeed` | `boolean` | `true` | Value of `ok` in the confirmation (`true` reads back as success; `false` records a failure for Repairs) |

### Lights (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `lights` | `entity` (`light`, multiple) | `[]` | Lights to command before the delay (empty runs no light action) |
| `light_action` | `select` (`none` / `turn_on` / `turn_off`) | `none` | Action sent to `lights` before the delay |

## Behavior

1. Writes the log line (`logger: restart_hooks.test`): label plus `reason`, `clean` and `previous_version`, each `n/a` when the run has none (pre-restart hooks take no variables).
2. Unless `lights` is empty or `light_action` is `none`, calls `light.turn_on` / `light.turn_off` on `lights` (no `continue_on_error`: a failing light call fails the hook).
3. Sleeps `delay_seconds`.
4. Returns `{"ok": succeed}` via `stop` + `response_variable`.

## Setup order

1. Import the blueprint (GitHub import) so it lands as `asucrews/restart_hook_test.yaml`.
2. Create two scripts from it: one with `label: pre` for the pre-restart hooks list, one with `label: post` for the post-startup hooks list (both `delay_seconds: 0`, `succeed: true` for the passing case).
3. Point the Restart Hooks integration's options at the two script entities.
4. For the timeout case, set the pre script's `delay_seconds` past its hook timeout and restart.
