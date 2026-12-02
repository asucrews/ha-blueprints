# State Announcement v1

Speaks a configurable TTS announcement via `tts.speak` when an entity of any domain transitions into State A or an optional State B.

## Files

- `state_announcement.yaml` — automation blueprint (`v1.0.0`).
- `CHANGELOG_state_announcement.md` — version history.

## What the Blueprint Does

- **Triggers:**
  - `a`: `entity` enters `state_a` (`to:` only, `not_from: [unavailable, unknown]`).
  - `b`: `entity` enters `state_b` (`to:` only, `not_from: [unavailable, unknown]`), attached only when `state_b` is non-empty.
- **Conditions:**
  1. Ignores initial state registration (`trigger.from_state is none`) and any transition from `unavailable` or `unknown`.
  2. Evaluates optional `extra_conditions` (default `[]`).
- **Actions:**
  - Selects the matching trigger (`a` or `b`), verifies the corresponding message (`message_a` or `message_b`) is non-empty, and calls `tts.speak` targeting `tts_entity` with `media_player_entity_id`, `message`, and `cache`.
- **Mode (`single`):** Matches the single-run mode of the original lock/door automations; any trigger arriving while a `tts.speak` service call is actively executing is dropped rather than queued.

## Deliberate Difference from Unconverted Automations

The original lock automations specified `from: null` (any prior state), which could speak when a lock recovered from `unavailable` or `unknown` after a Home Assistant restart or integration reload. This blueprint intentionally uses `to:` without `from:` and ignores transitions from `unavailable`, `unknown`, or an empty `from_state` so restarts stay silent while still catching all real state transitions (for example `unlocked` → `locked`, `jammed` → `locked`, or `off` → `on`).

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
