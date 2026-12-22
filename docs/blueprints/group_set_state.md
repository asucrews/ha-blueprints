# Set group state

Implementation documentation for `group_set_state.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/script/group_set_state/v1/group_set_state.yaml`
- Family README: `blueprints/script/group_set_state/README.md`
- Version README: `blueprints/script/group_set_state/v1/README_group_set_state_v1.md`
- Changelog: `blueprints/script/group_set_state/v1/CHANGELOG_group_set_state.md`
- Example: `examples/group_set_state/room_group_scripts.yaml`
- Runtime test: `tests/group_set_state_runtime.py`

## Scope

Turns a configured list of entities on or off in one script call, optionally filtering to entities currently in the opposite state.

- **Does:** Accept multiple `light`, `fan`, `switch`, and `input_boolean` entities; command all entities unconditionally when `only_opposite` is false; filter to `is_state('off')` / `is_state('on')` when `only_opposite` is true; call `homeassistant.turn_on` or `homeassistant.turn_off` only when at least one target remains.
- **Does not:** Retry failed commands, read brightness/color parameters, or act on entities in `unavailable`/`unknown` state when `only_opposite` is enabled.

## Min HA Version

`2026.12.1` (uses `action:` syntax and collapsible input sections).

## Inputs

### Entities & Target State

| Input | Type | Default | Purpose |
|---|---|---|---|
| `entities` | `entity` (`light`/`fan`/`switch`/`input_boolean`, multiple) | required | Entities to turn on or off |
| `target_state` | `select` (`on` / `off`) | required | Target state to command |

### Filtering (optional)

| Input | Type | Default | Purpose |
|---|---|---|---|
| `only_opposite` | `boolean` | `false` | When true, act only on entities currently in the opposite state |

## Behavior

- **Mode:** `single` (`max_exceeded: silent`) so overlapping calls do not interleave.
- **Target resolution:**
  - `only_opposite: false` → `targets` is the exact normalized `entities` list.
  - `only_opposite: true` → `targets` includes only entities whose state is `'off'` (for `target_state: 'on'`) or `'on'` (for `target_state: 'off'`).
- **Execution:** When `target_state` is `'on'` or `'off'` and `targets` is non-empty, calls `homeassistant.turn_on` or `homeassistant.turn_off` with `target.entity_id: targets`. Home Assistant forwards `homeassistant.turn_on`/`turn_off` to each entity's domain service (`light.turn_on`, `fan.turn_off`, etc.). Otherwise stops cleanly with no service call.

## Setup Order

1. Install `blueprints/script/group_set_state/v1/group_set_state.yaml` into Home Assistant (`blueprints/script/<namespace>/group_set_state.yaml`).
2. Create a script instance from `Set group state (1.0.0)`.
3. Select `entities`, choose `target_state` (`on` or `off`), and enable `only_opposite` if any devices use a toggle power command.
