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

- **Does:** Support any entity domain (`lock`, `binary_sensor`, `sensor`, `cover`, etc.), one or two target states with separate spoken messages, single or multiple `media_player` targets, configurable TTS caching, optional `extra_conditions` (such as quiet hours), and restart-safe filtering of `unavailable`/`unknown` transitions.
- **Does not:** Queue rapid overlapping announcements (`mode: single` drops overlapping triggers while `tts.speak` is running) or fire announcements when an entity recovers from `unavailable`/`unknown`.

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
  - `a`: `state` trigger on `entity` with `to: state_a` and `not_from: [unavailable, unknown]`.
  - `b`: `state` trigger on `entity` with `to: state_b` and `not_from: [unavailable, unknown]`, enabled only when `state_b` is non-empty.
- **Conditions:**
  1. `trigger.from_state is not none and trigger.from_state.state not in ['unavailable', 'unknown']`.
  2. `extra_conditions` (evaluated as `and`).
- **Actions:**
  - `choose` on trigger `a` (when `message_a` is non-empty) or trigger `b` (when `message_b` is non-empty), calling `tts.speak` with `target.entity_id: tts_entity` and `data: { cache, media_player_entity_id, message }`.

## Deliberate Difference from Unconverted Automations

The unconverted lock automations used `from: null` (matching any previous state), which could speak when a lock initialized or recovered from `unavailable`/`unknown` after a Home Assistant restart or Z-Wave reload. This blueprint uses `to:` without `from:` and ignores transitions from `unavailable`, `unknown`, or empty `from_state`, keeping restarts quiet while still handling all valid state transitions.

## Setup Order

1. Install `blueprints/automation/state_announcement/v1/state_announcement.yaml`.
2. Create an automation from `State Announcement (1.0.0)` and bind `entity`, `state_a`/`message_a` (and optionally `state_b`/`message_b`), `tts_entity`, and `media_player`.
3. Optionally configure `cache` and `extra_conditions` (for example time-of-day quiet hours).
