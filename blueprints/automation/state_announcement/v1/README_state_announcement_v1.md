# State Announcement v1

Speaks a configurable TTS announcement via `tts.speak` when an entity of any domain transitions into State A or an optional State B.

## Files

- `state_announcement.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_state_announcement.md` — version history.

## What the Blueprint Does

- **Trigger:**
  - `state_changed`: a single `state` trigger on `entity` with `not_from: [unavailable, unknown]` and no `to:` filter.
- **Conditions:**
  1. Requires `trigger`, `trigger.to_state`, and `trigger.from_state` to be defined and non-none, rejects transitions from `unavailable` or `unknown`, and rejects attribute-only changes (`trigger.from_state.state == trigger.to_state.state`).
  2. Requires `trigger.to_state.state` to equal `state_a`, or `state_b` to be non-empty and `trigger.to_state.state` to equal `state_b` (guarded when `trigger` is undefined). Transitions to other states (for example `jammed`) fail here and do not start a run.
  3. Evaluates optional `extra_conditions` (default `[]`).
- **Actions:**
  - Repeats the safe transition guard first (`if` missing `trigger`/`to_state`/`from_state`, prior `unavailable`/`unknown`, or `from_state.state == to_state.state` → `stop`), so manual runs (including UI "Run" with `skip_condition: true`) do nothing cleanly without errors.
  - Uses `choose` on `trigger.to_state.state`:
    - When `trigger.to_state.state == state_a` and `message_a` is non-empty → calls `tts.speak` with `message_a`.
    - When `state_b` is non-empty, `trigger.to_state.state == state_b`, and `message_b` is non-empty → calls `tts.speak` with `message_b`.
    - Otherwise does nothing.
- **Mode (`single`):** Matches the single-run mode of the original lock/door automations; any trigger arriving while a `tts.speak` service call is actively executing is dropped rather than queued.

## Deliberate Differences from Unconverted Automations

- **No announcements on recovery from `unavailable`/`unknown` (any entity):** Any entity using this blueprint (including binary-sensor entities such as the garage door example, not only locks) no longer announces when recovering from `unavailable` or `unknown` or on initial state creation after a Home Assistant restart or integration reload.
- **Different trace trigger IDs:** Automation traces show the single `state_changed` trigger ID with `choose` branch evaluation rather than the separate per-state trigger IDs of the old hand-written automations.
- **Manual runs do nothing:** Triggering the automation manually (via the UI "Run" button or `automation.trigger`) stops cleanly with no spoken announcement and no undefined-`trigger` error.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `entity` | `entity` (any domain) | required | Entity whose state transitions trigger announcements |
| `state_a` | `text` | required | Primary target state value (e.g. `unlocked`, `on`) |
| `message_a` | `text` (multiline) | required | Spoken message when entering `state_a` |
| `state_b` | `text` | `""` | Optional secondary target state value (e.g. `locked`, `off`) |
| `message_b` | `text` (multiline) | `""` | Spoken message when entering `state_b` |
| `tts_entity` | `entity` (`tts`) | required | TTS engine entity (e.g. `tts.piper`) |
| `media_player` | `entity` (`media_player`, multiple) | required | Media player(s) or speaker group |
| `cache` | `boolean` | `true` | Whether to cache generated TTS audio |
| `extra_conditions` | `condition` | `[]` | Optional gating conditions (e.g. quiet hours) |

## Setup

1. Create an automation from `State Announcement (1.0.0)` in the Home Assistant UI (or YAML).
2. Choose `entity`, set `state_a` and `message_a` (and optionally `state_b` and `message_b`).
3. Choose `tts_entity`, `media_player`, `cache`, and any `extra_conditions`.
