# State Announcement v1

Speaks a configurable TTS announcement via `tts.speak` and/or sends Home Assistant Companion app phone notifications when an entity of any domain transitions into State A or an optional State B, with optional per-channel `input_boolean` switches.

## Files

- `state_announcement.yaml` — automation blueprint (`v1.2.1`).
- `CHANGELOG_state_announcement.md` — version history.

## What the Blueprint Does

- **Trigger:**
  - `state_changed`: a single `state` trigger on `entity` with `not_from: [unavailable, unknown]` and no `to:` filter.
- **Conditions:**
  1. Requires `trigger`, `trigger.to_state`, and `trigger.from_state` to be defined and non-none, rejects transitions from `unavailable` or `unknown`, and rejects attribute-only changes (`trigger.from_state.state == trigger.to_state.state`).
  2. Requires `trigger.to_state.state` to equal `state_a`, or `state_b` to be non-empty and `trigger.to_state.state` to equal `state_b` (guarded when `trigger` is undefined). Transitions to other states (for example `jammed`) fail here and do not start a run.
  3. Evaluates optional `extra_conditions` (default `[]`), which gate both phone and speaker channels.
- **Actions:**
  - Repeats the safe transition guard first (`if` missing `trigger`/`to_state`/`from_state`, prior `unavailable`/`unknown`, or `from_state.state == to_state.state` → `stop`), so manual runs (including UI "Run" with `skip_condition: true`) do nothing cleanly without errors.
  - Evaluates `branch` (`a`, `b`, or empty) in a single template comparing original state strings (`state_a`, or non-empty `state_b`, with a non-empty corresponding message) and resolves `announcement_message`; stops cleanly if `branch` or `announcement_message` is empty.
  - Builds `monitored_targets` from `entity` plus any direct `entity_id` attribute members (one level of group expansion, unique) and `speaker_targets` from the `media_player` input entities plus any direct `entity_id` attribute members of each (one level of group expansion, unique) to detect target overlap.
  - **Speaker announcement first (when `speaker_switch` is not `off` and `monitored_targets` does not overlap `speaker_targets`):**
    - Uses `choose` on `branch` to call `tts.speak` (`continue_on_error: true`) with `message_a` or `message_b`. Running speakers first ensures a missing phone notify action cannot abort the run before TTS, while `continue_on_error: true` ensures a TTS error does not block phone notifications.
  - **Phone notifications second (when `notify_switch` is not `off` and at least one recipient resolves):**
    - Resolves recipients as the deduplicated union (preserving order) of `mobile_app` devices carrying `notify_label` and devices in `notify_device` (non-`mobile_app` devices on `notify_label` are skipped).
    - Computes the list of ambiguous `mobile_app` device-name slugs across all `mobile_app` devices (`integration_entities('mobile_app') | map('device_id') | reject('none') | unique`) and skips any recipient whose slug appears more than once (other recipients still receive the alert). Companion device names must be unique after `slugify` because duplicate slugs share one `notify.mobile_app_<slug>` action; to fix a collision, rename the device in the Companion app (**Settings > Companion app > device name**) and restart the app.
    - Sends the selected message input (`message_a` or `message_b`, rendered as a string directly inside the single `data:` mapping template rather than via `announcement_message`) as a Companion app notification (`continue_on_error: true` per device) via `notify.mobile_app_<device name | slugify>` using `notify_title` (falling back to the monitored entity's `friendly_name`, or its entity ID if `friendly_name` is missing/empty), `tag: announce-<entity_id>` (for example `announce-lock.front_door`), `group: state-announcements`, `clickAction: entityId:<entity>`, and `url: /?more-info-entity-id=<entity>`. By default (`urgent_notifications` off), uses `channel: State announcements` at normal priority; when `urgent_notifications` is on, uses `channel: State announcements (urgent)` and adds `importance: high`, `ttl: 0`, `priority: high`, and `push: {interruption-level: time-sensitive}`. Phone notifications still send when speakers are skipped by the self-trigger guard.
    - Only use devices that receive Companion app notifications; a device without push support stops the remaining sends for that alert.
  - **Speaker verification and retry third (when `speaker_switch` is not `off`, `speaker_verify` is on, and `monitored_targets` does not overlap `speaker_targets`):**
    - Runs after phone notifications so the wait never delays phone delivery.
    - Waits up to `speaker_verify_timeout` seconds (`continue_on_timeout: true`) for any entity in `media_player` to enter `playing`.
    - If the wait times out without completing (`not wait.completed`), repeats the same `tts.speak` call once (`continue_on_error: true`) for the matched branch (at most two speaks per announcement).
  - **Channel switches:** Leaving `speaker_switch` or `notify_switch` empty keeps that channel always enabled. A channel is skipped only when its switch state is `off` (`unknown` or `unavailable` still runs).
- **Mode (`queued`, `max: 5`, `max_exceeded: silent`):** Queues overlapping transitions arriving during a speaker-verify wait instead of dropping them; runs with `speaker_verify` off still complete without waiting.
- **Limitations:** Do not announce a speaker's own state on itself: if `monitored_targets` and `speaker_targets` share any entity, the whole speaker path (initial speak, verify wait, and retry) is skipped while phone notifications still send. Group expansion checks direct `entity_id` attributes one level deep on both sides; groups nested deeper than one level on either side are not detected.

## Deliberate Differences from Unconverted Automations

- **No announcements on recovery from `unavailable`/`unknown` (any entity):** Any entity using this blueprint (including binary-sensor entities such as a garage door, not only locks) no longer announces when recovering from `unavailable` or `unknown` or on initial state creation after a Home Assistant restart or integration reload.
- **Different trace trigger IDs:** Automation traces show the single `state_changed` trigger ID instead of the separate per-state trigger IDs of the old hand-written automations.
- **Manual runs do nothing:** Triggering the automation manually (via the UI "Run" button or `automation.trigger`) stops cleanly with no spoken announcement, no phone notification, and no undefined-`trigger` error.

## Key Inputs

| Input | Type | Default | Purpose |
|---|---|---|---|
| `entity` | `entity` (any domain) | required | Entity whose state transitions trigger announcements (e.g. `lock.front_door`) |
| `state_a` | `text` | required | Primary target state value (e.g. `unlocked`, `on`) |
| `message_a` | `text` (multiline) | required | Spoken and notified message when entering `state_a` |
| `state_b` | `text` | `""` | Optional secondary target state value (e.g. `locked`, `off`) |
| `message_b` | `text` (multiline) | `""` | Spoken and notified message when entering `state_b` |
| `tts_entity` | `entity` (`tts`) | required | TTS engine entity (e.g. `tts.piper`) |
| `media_player` | `entity` (`media_player`, multiple) | required | Media player(s) or speaker group |
| `cache` | `boolean` | `true` | Whether to cache generated TTS audio |
| `speaker_verify` | `boolean` | `false` | Wait for a target media player to enter `playing` and repeat `tts.speak` once on timeout |
| `speaker_verify_timeout` | `number` (`seconds`) | `10` | Seconds (`3`–`30`) to wait for `playing` before retrying `tts.speak` |
| `notify_label` | `label` | `""` | Optional label whose `mobile_app` devices receive notifications (names must be unique after `slugify`) |
| `notify_device` | `device` (`mobile_app`, multiple) | `[]` | Optional Companion app devices to notify (combined with `notify_label`; names must be unique after `slugify`) |
| `notify_title` | `text` | `""` | Optional notification title (falls back to entity's `friendly_name`, or entity ID) |
| `urgent_notifications` | `boolean` | `false` | Send high-priority / time-sensitive phone notifications on `State announcements (urgent)` |
| `speaker_switch` | `entity` (`input_boolean`) | `""` | Optional switch (e.g. `input_boolean.example`) to enable/disable speakers |
| `notify_switch` | `entity` (`input_boolean`) | `""` | Optional switch (e.g. `input_boolean.example`) to enable/disable phone notifications |
| `extra_conditions` | `condition` | `[]` | Optional gating conditions (e.g. quiet hours) |

## Setup

1. Create an automation from `State Announcement (1.2.1)` in the Home Assistant UI (or YAML).
2. Choose `entity`, set `state_a` and `message_a` (and optionally `state_b` and `message_b`).
3. Choose `tts_entity`, `media_player`, and `cache` (and optionally enable `speaker_verify` and `speaker_verify_timeout`).
4. Optionally configure `notify_label`, `notify_device`, `notify_title`, `urgent_notifications`, `speaker_switch`, `notify_switch`, and `extra_conditions`.
