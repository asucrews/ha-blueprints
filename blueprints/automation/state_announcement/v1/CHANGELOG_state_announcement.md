# CHANGELOG — State Announcement

## v1.2.1 — 2026-12-14 — Skip speakers when announcing a speaker's own state (#72)

Prevent self-triggering announcement loops under `mode: queued` when the monitored entity (or a direct member of a monitored group) overlaps with any target media player or direct member of a target speaker group.

- Added **`monitored_targets`** (monitored `entity` plus any direct `entity_id` attribute members, one level, deduplicated) and **`speaker_targets`** (configured `media_player` input entities plus any direct `entity_id` attribute members, one level, deduplicated).
- Added **`speaker_self_target`** guard: when `monitored_targets` and `speaker_targets` share any entity, the entire speaker path (initial `tts.speak`, playback verification wait, and retry `tts.speak`) is skipped while phone notifications still send.
- Kept `mode: queued` (`max: 5`, `max_exceeded: silent`).
- Documented the limitation in the blueprint description, README, and docs page: do not announce a speaker's own state on itself, and groups nested deeper than one level on either side are not detected.
- Added regression tests in `tests/state_announcement_runtime.py`.

## v1.2.0 — 2026-12-14 — Urgent phone delivery and speaker playback verify/retry (#72)

Add optional urgent phone notification delivery and optional speaker playback verification with one retry, keeping existing default behaviour unchanged.

- Added **`urgent_notifications`** boolean input (default `false`) in **Phone notifications**:
  - When `false` (default), sends normal-priority notifications on channel `State announcements` (identical to `v1.1.1`).
  - When `true`, adds `importance: high`, `ttl: 0`, `priority: high`, and `push: {interruption-level: time-sensitive}` and switches the Android channel to `State announcements (urgent)` so Android creates a high-importance channel instead of reusing the existing normal-importance channel.
- Added **`speaker_verify`** (boolean, default `false`) and **`speaker_verify_timeout`** (number in seconds, default `10`, range `3`–`30`) inputs in **Text-to-Speech Output**:
  - When `speaker_verify` is enabled (and speakers are enabled via `speaker_switch`), runs after phone notifications so waiting never delays phone delivery: waits up to `speaker_verify_timeout` seconds (`continue_on_timeout: true`) for any entity in `media_player` to report `playing`.
  - If the wait times out without completing (`not wait.completed`), repeats the same `tts.speak` call once (`continue_on_error: true`) for the matched branch (`a` or `b`) — at most two speaks per announcement.
- Changed concurrency mode from `single` to `queued` (`max: 5`, `max_exceeded: silent`) so a second state transition arriving during a speaker-verify wait is queued in order instead of dropped.

## v1.1.1 — 2026-12-10 — Minimum Home Assistant 2026.12.1 (#56)

- Minimum Home Assistant version raised to 2026.12.1 (`min_version`). No behaviour change.

## v1.1.0

Add optional Companion app phone notifications and independent per-channel switches while remaining backward-compatible with `v1.0.0` defaults.

- Added **Phone notifications** section (`notify_label`, `notify_device`, `notify_title`, all optional with empty defaults):
  - Resolves recipients as the deduplicated union (preserving order) of `mobile_app` devices carrying `notify_label` and devices selected in `notify_device`; non-`mobile_app` devices on `notify_label` are skipped.
  - Detects `mobile_app` device-name slugs shared by more than one `mobile_app` device (`integration_entities('mobile_app') | map('device_id') | reject('none') | unique`) and skips any recipient with an ambiguous slug while continuing to other recipients; documents the unique-name requirement and Companion app rename steps (**Settings > Companion app > device name**, then restart the app) in the notify inputs and README.
  - Sends the selected `message_a`/`message_b` to `notify.mobile_app_<device name | slugify>` with `continue_on_error: true` per device (only use devices that receive Companion app notifications; a device without push support stops the remaining sends for that alert).
  - Uses `notify_title` when non-empty, falling back to the monitored entity's `friendly_name` (or entity ID).
  - Sets normal-priority notification metadata: `tag: announce-<entity_id>` (for example `announce-lock.front_door`, preventing collisions across domains with the same object ID), `group: state-announcements`, `channel: State announcements`, `clickAction: entityId:<entity>`, and `url: /?more-info-entity-id=<entity>`.
- Added **Channel switches** section (`speaker_switch`, `notify_switch`, optional `input_boolean` selectors defaulting to `""`):
  - Empty means always enabled; a channel is skipped only when its switch state is `off` (`unknown`/`unavailable` still runs so a broken helper does not silence announcements).
- Runs speaker announcement (`tts.speak` via `choose` on `branch`, with `continue_on_error: true`) first, followed by phone notifications, so a missing phone notify action cannot abort the run before TTS and a TTS error does not block phone alerts; `extra_conditions` still gate both channels and `mode: single` is preserved.
- Computes `branch` (`a` / `b` / empty) in a single template comparing original state strings (preventing per-variable type coercion) and `announcement_message` (for the empty-message stop guard) once in `actions` after the manual-run/transition `stop` guard, then speaks `!input message_a` / `!input message_b` via `choose` on `branch` and builds the phone notify `data` payload as a single mapping template computing `title`, `message`, `tag` (`announce-<entity_id>`), `clickAction`, and `url` directly from the plain `!input` variables (`| string`) so literal strings such as `"None"` or `"1.00"` are not coerced by scalar template parsing.

## v1.0.0

Initial release.

- Generalized entity-state TTS announcement blueprint supporting any entity domain, a primary `state_a` + `message_a`, and an optional secondary `state_b` + `message_b`.
- Uses a single `state` trigger (`id: state_changed`, `not_from: [unavailable, unknown]`, no `to:`) and `choose` on `trigger.to_state.state` (branching to `state_a`, optional non-empty `state_b`, or doing nothing).
- Guards against manual runs (`trigger`, `trigger.to_state`, and `trigger.from_state` checked with `is defined and is not none`), initial state creation, `unavailable`/`unknown` prior states, and attribute-only changes (`from_state.state != to_state.state`) in both `conditions` and an early `stop` in `actions` so manual runs and attribute updates do nothing cleanly.
- Adds a top-level template condition (before `extra_conditions`, guarded when `trigger` is undefined) requiring `trigger.to_state.state` to equal `state_a` or a non-empty `state_b`, so transitions to other states (for example `jammed`) do not start a run.
- Calls `tts.speak` targeting `tts_entity` with `media_player_entity_id`, `message`, and configurable `cache` (default `true`), gated by optional `extra_conditions` (default `[]`), in `mode: single`.
- Deliberate differences from legacy hand-written automations: any entity (including the garage door example, not just locks) no longer announces on recovery from `unavailable`/`unknown`, trigger IDs in traces differ (`state_changed`), and manual runs do nothing.
