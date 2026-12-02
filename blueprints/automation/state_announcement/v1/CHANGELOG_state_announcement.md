# CHANGELOG — State Announcement

## v1.0.0

Initial release.

- Generalized entity-state TTS announcement blueprint supporting any entity domain, a primary `state_a` + `message_a`, and an optional secondary `state_b` + `message_b` (trigger `b` disabled automatically when `state_b` is empty).
- Uses `to:` triggers without `from:` while explicitly ignoring transitions from `unavailable`, `unknown`, or empty `from_state` so Home Assistant restarts and integration reloads do not trigger false spoken announcements.
- Calls `tts.speak` targeting `tts_entity` with `media_player_entity_id`, `message`, and configurable `cache` (default `true`), gated by optional `extra_conditions` (default `[]`).
- Keeps `mode: single` to match the original lock/door announcement automations.
