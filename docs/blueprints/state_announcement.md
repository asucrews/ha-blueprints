# State Announcement

Implementation documentation for `state_announcement.yaml` (`v1.2.1`).

## Source

- Blueprint: `blueprints/automation/state_announcement/v1/state_announcement.yaml`
- Blueprint README: `blueprints/automation/state_announcement/v1/README_state_announcement_v1.md`
- Changelog: `blueprints/automation/state_announcement/v1/CHANGELOG_state_announcement.md`
- Examples:
  - `examples/state_announcement/front_door_lock_automation.yaml`
  - `examples/state_announcement/garage_door_automation.yaml`

## Scope

Speaks a text-to-speech announcement via `tts.speak` and/or sends a Companion app phone notification whenever a monitored entity of any domain transitions into State A or an optional State B.

- **Does:** Support any entity domain (`lock`, `binary_sensor`, `sensor`, `cover`, etc.), one or two target states with separate spoken messages, single or multiple `media_player` targets, configurable TTS caching, optional speaker playback verification with one retry (`speaker_verify` / `speaker_verify_timeout`), self-trigger protection via `monitored_targets` and `speaker_targets` overlap (skipping the entire speaker path while still sending phone notifications when the monitored entity or its direct group members share any entity with a target speaker or its direct group members), optional Companion app phone notifications (recipients from a `mobile_app` device label and/or selected devices, deduplicated, with optional urgent high-priority / time-sensitive delivery), optional per-channel `input_boolean` switches for speakers and phones, optional `extra_conditions` (such as quiet hours), queuing up to 5 overlapping runs (`mode: queued`), safe ignoring of manual runs and attribute-only updates, filtering out non-target states (for example `jammed`) before a run starts, and restart-safe filtering of `unavailable`/`unknown` transitions.
- **Does not:** Announce a speaker's own state on itself (the whole speaker path is skipped when `monitored_targets` and `speaker_targets` share any entity), detect groups nested deeper than one level on either side (only direct `entity_id` attributes on `entity` and `media_player` targets are expanded), retry TTS more than once per announcement (at most two `tts.speak` calls per run), announce on manual runs, start a run for states other than `state_a` or configured `state_b` (for example `jammed`), speak on attribute-only updates, or fire announcements when any entity recovers from `unavailable`/`unknown`.

## Min HA Version

`2026.12.1` (the features used need at least `2024.10.0`: it uses `triggers:`/`actions:` automation syntax and `action:` sequence steps).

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
| `speaker_verify` | `boolean` | `false` | Wait for a target media player to enter `playing` and repeat `tts.speak` once on timeout |
| `speaker_verify_timeout` | `number` (`seconds`) | `10` | Seconds (`3`–`30`) to wait for `playing` before retrying `tts.speak` |
| `notify_label` | `label` | `""` | Label whose `mobile_app` devices receive phone notifications (non-`mobile_app` devices on it are skipped) |
| `notify_device` | `device` (`mobile_app`, multiple) | `[]` | Companion app devices to notify; combined with `notify_label` and deduplicated |
| `notify_title` | `text` | `""` | Notification title; empty uses the monitored entity's friendly name (or entity ID) |
| `urgent_notifications` | `boolean` | `false` | Send high-priority / time-sensitive phone alerts on channel `State announcements (urgent)` |
| `speaker_switch` | `entity` (`input_boolean`) | `""` | Optional switch; speaker announcements are skipped only when it is `off` |
| `notify_switch` | `entity` (`input_boolean`) | `""` | Optional switch; phone notifications are skipped only when it is `off` |
| `extra_conditions` | `condition` | `[]` | Optional conditions checked before speaking |

## Behavior

- **Mode:** `queued` (`max: 5`, `max_exceeded: silent`) — queues overlapping state changes arriving while an earlier run is sitting in the speaker-verify wait rather than dropping them; runs without `speaker_verify` still finish without waiting.
- **Triggers:**
  - `state_changed`: a single `state` trigger on `entity` with `not_from: [unavailable, unknown]` and no `to:` filter.
- **Conditions:**
  1. `trigger is defined and trigger is not none and trigger.to_state is defined and trigger.to_state is not none and trigger.from_state is defined and trigger.from_state is not none and trigger.from_state.state not in ['unavailable', 'unknown'] and trigger.from_state.state != trigger.to_state.state`.
  2. Target-state check (guarded for undefined `trigger`): `trigger.to_state.state` equals `state_a`, or `state_b` is non-empty and `trigger.to_state.state` equals `state_b`. Transitions to other states (for example `jammed`) fail this condition and do not start a run or update `last_triggered`.
  3. `extra_conditions` (evaluated as `and`).
- **Actions:**
  1. Early `if` guard repeating the valid-transition check and calling `stop` if missing or invalid—so manual runs (which bypass `conditions` by default) and attribute-only updates do nothing cleanly.
  2. Computes `branch` (`a`, `b` or empty) from the new state and non-empty message; stops cleanly when empty. Also computes `monitored_targets` (the monitored `entity` plus its direct `entity_id` attribute members, one level, unique), `speaker_targets` (each `media_player` target plus its direct `entity_id` attribute members, one level, unique), and `speaker_self_target` (whether `monitored_targets` and `speaker_targets` share any entity).
  3. Speakers first (when `speaker_switch` is not `off` and `monitored_targets` does not overlap `speaker_targets`): `tts.speak` (`continue_on_error: true`) with `message_a` or `message_b`.
  4. Phone notifications (when `notify_switch` is not `off` and at least one recipient resolves): for each `mobile_app` recipient whose device-name slug is unique, calls `notify.mobile_app_<device name slug>` (`continue_on_error: true`) with the message, tag `announce-<entity_id>`, group `state-announcements`, and a tap action opening the entity's more-info dialog. With `urgent_notifications` off (default), uses normal priority and channel `State announcements`; with `urgent_notifications` on, uses channel `State announcements (urgent)` and adds `importance: high`, `ttl: 0`, `priority: high`, and `push: {interruption-level: time-sensitive}`. Recipients whose slug is shared by more than one `mobile_app` device are skipped. Phone notifications still send when speakers are skipped by the self-trigger guard.
  5. Speaker playback verification and retry (when `speaker_switch` is not `off`, `speaker_verify` is on, and `monitored_targets` does not overlap `speaker_targets`): runs after phone notifications so the wait never delays phone delivery. Waits up to `speaker_verify_timeout` seconds (`continue_on_timeout: true`) for any entity in `media_player` to report `playing`; if the wait times out without completing, repeats the same `tts.speak` call once (`continue_on_error: true`).

## Deliberate Differences from Unconverted Automations

- **No entity announces on recovery from `unavailable`/`unknown`:** Any monitored entity (including the garage door `binary_sensor` example, not just locks) stays silent on initial state creation and when recovering from `unavailable` or `unknown` after a Home Assistant restart or integration reload.
- **Trace trigger IDs differ:** Traces record the single `state_changed` trigger ID and `choose` branch evaluation rather than the separate per-state trigger IDs from the old hand-written automations.
- **Manual runs do nothing:** Running the automation manually (via UI "Run" or `automation.trigger`) stops cleanly without speaking or failing on undefined `trigger` variables.

## Limitations

- Do not announce a speaker's own state on itself: if `monitored_targets` and `speaker_targets` share any entity, the whole speaker path (initial `tts.speak`, verify wait, and retry) is skipped to avoid self-triggering loops under `mode: queued`, while phone notifications still send.
- Both `monitored_targets` and `speaker_targets` expand group `entity_id` attributes one level deep; groups nested deeper than one level on either side are not detected.

## Setup Order

1. Install `blueprints/automation/state_announcement/v1/state_announcement.yaml`.
2. Create an automation from `State Announcement (1.2.1)` and bind `entity`, `state_a`/`message_a` (and optionally `state_b`/`message_b`), `tts_entity`, and `media_player`.
3. Optionally configure `cache`, speaker verification (`speaker_verify`, `speaker_verify_timeout`), the phone notification inputs (`notify_label`, `notify_device`, `notify_title`, `urgent_notifications`), the channel switches and `extra_conditions` (for example time-of-day quiet hours).
4. Give each Companion app device a unique name; devices sharing a name slug are skipped.
