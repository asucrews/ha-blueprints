# State Announcement

Implementation documentation for `state_announcement.yaml` (`v1.0.0`).

## Source

- Blueprint: `blueprints/automation/state_announcement/v1/state_announcement.yaml`
- Blueprint README: `blueprints/automation/state_announcement/v1/README_state_announcement_v1.md`
- Changelog: `blueprints/automation/state_announcement/v1/CHANGELOG_state_announcement.md`
- Examples:
  - `examples/state_announcement/front_door_lock_automation.yaml`
  - `examples/state_announcement/garage_door_automation.yaml`

## Scope

Speaks a text-to-speech announcement via `tts.speak` whenever a monitored entity of any domain transitions into State A or an optional State B.

- **Does:** Support any entity domain (`lock`, `binary_sensor`, `sensor`, `cover`, etc.), one or two target states with separate spoken messages, single or multiple `media_player` targets, configurable TTS caching, optional `extra_conditions` (such as quiet hours), safe ignoring of manual runs and attribute-only updates, filtering out non-target states (for example `jammed`) before a run starts, and restart-safe filtering of `unavailable`/`unknown` transitions.
- **Does not:** Queue rapid overlapping announcements (`mode: single` drops overlapping triggers while `tts.speak` is running), announce on manual runs, start a run for states other than `state_a` or configured `state_b` (for example `jammed`), speak on attribute-only updates, or fire announcements when any entity recovers from `unavailable`/`unknown`.

## Min HA Version

`2024.10.0` (uses `triggers:`/`actions:` automation syntax and `action:` sequence steps).

## Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `entity` | `entity` (any domain) | required | Entity to monitor for state transitions |
| `state_a` | `text` | required | Target state A value (e.g. `unlocked`, `on`) |
| `message_a` | `text` (multiline) | required | Spoken message when entering `state_a` |
| `state_b` | `text` | `""` | Optional target state B value (e.g. `locked`, `off`) |
| `message_b` | `text` (multiline) | `""` | Spoken message when entering `state_b` |
| `tts_entity` | `entity` (`tts`) | required | TTS entity (e.g. `tts.piper`) |
| `media_player` | `entity` (`media_player`, multiple) | required | Target media player(s) or speaker group |
| `cache` | `boolean` | `true` | Cache generated TTS audio |
| `extra_conditions` | `condition` | `[]` | Optional conditions checked before speaking |

## Behavior

- **Mode:** `single` — kept as `single` (rather than `queued`) to match the original lock and door announcement automations. Because `tts.speak` typically returns once playback is handed off to the media player, normal lock/unlock sequences separated by a second or more both speak; triggers arriving while the `tts.speak` service call is actively executing are dropped.
- **Triggers:**
  - `state_changed`: a single `state` trigger on `entity` with `not_from: [unavailable, unknown]` and no `to:` filter.
- **Conditions:**
  1. `trigger is defined and trigger is not none and trigger.to_state is defined and trigger.to_state is not none and trigger.from_state is defined and trigger.from_state is not none and trigger.from_state.state not in ['unavailable', 'unknown'] and trigger.from_state.state != trigger.to_state.state`.
  2. Target-state check (guarded for undefined `trigger`): `trigger.to_state.state` equals `state_a`, or `state_b` is non-empty and `trigger.to_state.state` equals `state_b`. Transitions to other states (for example `jammed`) fail this condition and do not start a run or update `last_triggered`.
  3. `extra_conditions` (evaluated as `and`).
- **Actions:**
  1. Early `if` guard repeating the valid-transition check and calling `stop` if missing or invalid—so manual runs (which bypass `conditions` by default) and attribute-only updates do nothing cleanly.
  2. `choose` on `trigger.to_state.state`:
     - Matches `state_a` (non-empty) and `message_a` is non-empty → calls `tts.speak` with `message_a`.
     - `state_b` is non-empty, matches `state_b`, and `message_b` is non-empty → calls `tts.speak` with `message_b`.
     - Otherwise does nothing.

## Deliberate Differences from Unconverted Automations

- **No entity announces on recovery from `unavailable`/`unknown`:** Any monitored entity (including the garage door `binary_sensor` example, not just locks) stays silent on initial state creation and when recovering from `unavailable` or `unknown` after a Home Assistant restart or integration reload.
- **Trace trigger IDs differ:** Traces record the single `state_changed` trigger ID and `choose` branch evaluation rather than the separate per-state trigger IDs from the old hand-written automations.
- **Manual runs do nothing:** Running the automation manually (via UI "Run" or `automation.trigger`) stops cleanly without speaking or failing on undefined `trigger` variables.

## Setup Order

1. Install `blueprints/automation/state_announcement/v1/state_announcement.yaml`.
2. Create an automation from `State Announcement (1.0.0)` and bind `entity`, `state_a`/`message_a` (and optionally `state_b`/`message_b`), `tts_entity`, and `media_player`.
3. Optionally configure `cache` and `extra_conditions` (for example time-of-day quiet hours).
