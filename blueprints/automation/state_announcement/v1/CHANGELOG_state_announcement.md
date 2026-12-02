# CHANGELOG — State Announcement

## v1.0.0

Initial release.

- Generalized entity-state TTS announcement blueprint supporting any entity domain, a primary `state_a` + `message_a`, and an optional secondary `state_b` + `message_b`.
- Uses a single `state` trigger (`id: state_changed`, `not_from: [unavailable, unknown]`, no `to:`) and `choose` on `trigger.to_state.state` (branching to `state_a`, optional non-empty `state_b`, or doing nothing).
- Guards against manual runs (`trigger`, `trigger.to_state`, and `trigger.from_state` checked with `is defined and is not none`), initial state creation, `unavailable`/`unknown` prior states, and attribute-only changes (`from_state.state != to_state.state`) in both `conditions` and an early `stop` in `actions` so manual runs and attribute updates do nothing cleanly.
- Adds a top-level template condition (before `extra_conditions`, guarded when `trigger` is undefined) requiring `trigger.to_state.state` to equal `state_a` or a non-empty `state_b`, so transitions to other states (for example `jammed`) do not start a run.
- Calls `tts.speak` targeting `tts_entity` with `media_player_entity_id`, `message`, and configurable `cache` (default `true`), gated by optional `extra_conditions` (default `[]`), in `mode: single`.
- Deliberate differences from legacy hand-written automations: any entity (including the garage door example, not just locks) no longer announces on recovery from `unavailable`/`unknown`, trigger IDs in traces differ (`state_changed`), and manual runs do nothing.
