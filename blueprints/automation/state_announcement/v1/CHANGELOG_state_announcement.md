# CHANGELOG — State Announcement

## v1.1.0

Add optional Companion app phone notifications and independent per-channel switches while remaining backward-compatible with `v1.0.0` defaults.

- Added **Phone notifications** section (`notify_label`, `notify_device`, `notify_title`, all optional with empty defaults):
  - Resolves recipients as the deduplicated union (preserving order) of `mobile_app` devices carrying `notify_label` and devices selected in `notify_device`; non-`mobile_app` devices on `notify_label` are skipped.
  - Sends the selected `message_a`/`message_b` to `notify.mobile_app_<device name | slugify>` with `continue_on_error: true` per device (only use devices that receive Companion app notifications; a device without push support stops the remaining sends for that alert).
  - Uses `notify_title` when non-empty, falling back to the monitored entity's `friendly_name` (or entity ID).
  - Sets normal-priority notification metadata: `tag: announce-<entity object_id>`, `group: state-announcements`, `channel: State announcements`, `clickAction: entityId:<entity>`, and `url: /?more-info-entity-id=<entity>`.
- Added **Channel switches** section (`speaker_switch`, `notify_switch`, optional `input_boolean` selectors defaulting to `""`):
  - Empty means always enabled; a channel is skipped only when its switch state is `off` (`unknown`/`unavailable` still runs so a broken helper does not silence announcements).
- Runs phone notifications before `tts.speak` so a slow or failing speaker does not delay or block phone alerts; `extra_conditions` still gate both channels and `mode: single` is preserved.
- Computes the selected `announcement_message` once in `actions` after the manual-run/transition `stop` guard instead of duplicating channel steps across branches.

## v1.0.0

Initial release.

- Generalized entity-state TTS announcement blueprint supporting any entity domain, a primary `state_a` + `message_a`, and an optional secondary `state_b` + `message_b`.
- Uses a single `state` trigger (`id: state_changed`, `not_from: [unavailable, unknown]`, no `to:`) and `choose` on `trigger.to_state.state` (branching to `state_a`, optional non-empty `state_b`, or doing nothing).
- Guards against manual runs (`trigger`, `trigger.to_state`, and `trigger.from_state` checked with `is defined and is not none`), initial state creation, `unavailable`/`unknown` prior states, and attribute-only changes (`from_state.state != to_state.state`) in both `conditions` and an early `stop` in `actions` so manual runs and attribute updates do nothing cleanly.
- Adds a top-level template condition (before `extra_conditions`, guarded when `trigger` is undefined) requiring `trigger.to_state.state` to equal `state_a` or a non-empty `state_b`, so transitions to other states (for example `jammed`) do not start a run.
- Calls `tts.speak` targeting `tts_entity` with `media_player_entity_id`, `message`, and configurable `cache` (default `true`), gated by optional `extra_conditions` (default `[]`), in `mode: single`.
- Deliberate differences from legacy hand-written automations: any entity (including the garage door example, not just locks) no longer announces on recovery from `unavailable`/`unknown`, trigger IDs in traces differ (`state_changed`), and manual runs do nothing.
