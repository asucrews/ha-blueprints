# Blueprint Standards

The standard every blueprint in this repository is written to. New blueprints follow it from the start; older
blueprints are brought up to it when they are next changed (see [Bringing an older blueprint up to standard](#bringing-an-older-blueprint-up-to-standard)).

This file covers **how a blueprint is written and how it behaves**. File names and folder layout are in
[`NAMING.md`](NAMING.md); the steps for adding or changing a blueprint and the PR checklist are in
[`CONTRIBUTING.md`](CONTRIBUTING.md). The blueprints closest to this standard, and the best examples to copy from
(each still has small gaps, tracked in the issues):
[`light_brightness_window`](blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml),
[`smart_night_light`](blueprints/automation/smart_night_light/v1/smart_night_light.yaml),
[`device_offline_alert`](blueprints/automation/device_offline_alert/v1/device_offline_alert.yaml).

"Must" is required for a blueprint to count as meeting the standard. "Should" is the default; leave it out only
with a reason written in the blueprint's README.

---

## 1. Header

```yaml
blueprint:
  homeassistant:
    min_version: 2024.11.0
  domain: automation
  source_url: https://github.com/asucrews/ha-blueprints/blob/main/blueprints/automation/<name>/v<N>/<slug>.yaml
  name: Friendly Name (1.2.0)
  description: |
    Version: 1.2.0 — see CHANGELOG_<slug>.md for full version history.

    One or two sentences on what it does.

    HOW IT WORKS
      • ...
    CONTROLS (priority order)
      1. ...
    KNOWN LIMITS (v1.2.0)
      • ...
```

- Must: `min_version` set to the oldest Home Assistant release the blueprint actually works on (raise it when you
  use a newer feature, never guess low).
- Must: `source_url` points at the file's path on `main`, so Home Assistant's re-import works.
- Must: the version appears in both `name` (`(x.y.z)`) and the first description line (`Version: x.y.z`), and
  matches the CHANGELOG and the docs compatibility matrix. `tools/check_blueprint_versions.py` compares one version
  from the YAML with the compatibility matrix; check the `name`, the `Version:` line and the CHANGELOG by hand.
- Must: the description explains behaviour in plain words: HOW IT WORKS, then CONTROLS (if any) in the order
  they take priority, then KNOWN LIMITS. A user should be able to predict what the automation will do from the
  description alone.
- Must: `author`, when present, is `asucrews`.

## 2. Inputs

- Must: inputs are grouped into **sections** (`input:` groups with `name`, `icon`, `description`, `collapsed`).
  Sections needed for a basic setup are `collapsed: false`; advanced and optional ones are `collapsed: true`.
- Must: every input has a `name`, a `description` that says what it does and what happens when it is left empty,
  and a `selector` that limits it to what works (domain, device class, `multiple`, min/max/step, unit).
- Must: every optional input has a `default`, and its name ends with `(optional)`, or with `(overrides static)` for a
  helper input that replaces a static value. The empty default must pass the schema of every field the input is
  used in: `[]` for multi-entity and condition selectors and for an entity input used in a state trigger's
  `entity_id`, `{}` for target selectors, and `""` only for text or an entity read in templates. If a field needs
  exactly one ID (for example a device trigger's `entity_id`), make that input required or use a trigger that
  accepts an empty list.
- Should: a value the user may want to change at run time can come from a helper (an optional
  `input_number` / `input_datetime` / `input_boolean`) with a static input as the fallback, as
  `light_brightness_window` does for its times and brightness.
- Must: no instance details in defaults or examples: no real entity IDs, names, RF codes, times or places
  from one home. Use placeholders (`light.example`, `binary_sensor.room_occupancy`).

## 3. Controls

Blueprints that act on devices (lights, fans, covers, locks, climate, media) should offer these, in a
`Controls & Gating (optional)` section, and apply them in this priority order:

1. **Automation override** (`automation_override`, `input_boolean`, optional): when ON the automation does
   nothing at all. When it turns OFF the automation reconciles to the state it would be in now.
2. **Blocking entities** (`blocking_entities`, `input_boolean` / `binary_sensor`, multiple, optional): while any
   is ON, device commands are held; bookkeeping (snapshots, helper writes) may continue. Reconcile when the last
   one turns OFF.
3. **Extra conditions** (`extra_conditions`, condition selector, optional): user conditions checked before acting.

Should: respect other automations. If the device's current state looks like it was set by another automation or
script to a deliberate level, leave it alone until it is turned off. The usual check is `context.parent_id` is not
none; this is a heuristic (a script run directly from the UI may have no parent ID, and the blueprint's own writes
can have one), so list its limits under KNOWN LIMITS. Make this a toggle (`respect_others`, default on) when it
applies.

Notification-only blueprints (alerts, announcements) need only extra conditions.

## 4. Mode and concurrency

- Must: `mode` is set on purpose, and the description, the README or a comment next to `mode` says why:
  - `restart` when a newer event should replace the run in progress (timers, waits, "latest wins");
  - `queued` (with `max`) when every event must be handled in order;
  - `single` when a run must never overlap and dropped events are harmless.
- Must (modes other than `restart`, where it has no effect): `max_exceeded: silent` unless a dropped run is an
  error worth logging.

## 5. Triggers, variables and syntax

The trigger rules in this section and in section 6 apply to automation blueprints. Script blueprints (`sequence:`,
no triggers) follow the rest.

- Must: current syntax: `triggers:` / `conditions:` / `actions:`, `- trigger: state` (not `platform:`),
  `- action:` (not `service:`). This needs `min_version` 2024.10.0 or later.
- Must: every trigger has an `id`, and actions branch on `trigger.id` with `choose`, so traces show which path ran.
- Must: inputs used in trigger templates go through `trigger_variables` (limited templates: `!input` values and
  constants, no state access); everything else goes through `variables`.
- Should: a trigger for an optional input is turned off with `enabled:` when the input is empty, rather than
  pointing a trigger at nothing. The input's empty default must still pass the trigger's schema (`[]` works for
  a state trigger; device triggers need one ID, so their inputs are required), because the trigger is validated
  before `enabled:` is evaluated.
- Should: state triggers that should ignore startup noise use `not_from: [unavailable, unknown]` (and `not_to`
  where it matters), or the actions guard the old and new state instead.

## 6. Robustness

- Must: guard every state you read: `has_value()`, `| float(0)` / `| int(0)` defaults, and explicit handling of
  `unavailable` / `unknown`. A missing or offline entity must lead to a logged no-op, not an error or a wrong action.
- Must: survive restarts and reloads. `for:` timers, waits and delays are lost on a Home Assistant restart or an
  automation reload. If the blueprint depends on them, add a `homeassistant` `start` trigger (and an
  `event: automation_reloaded` trigger where a reload would drop a pending wait) that re-checks the current state
  and finishes or resets what was pending.
- Must: never act on an entity that is not in the state the rule assumes (for example, do not turn on a light
  that is off unless that is the blueprint's job); re-check state after any wait or delay before acting.
- Should: skip commands that would not change anything (already at target, within a tolerance), to avoid
  needless device traffic and log noise.
- Must: manual runs (Run actions from the UI) do not crash. A manual run has no `trigger.id`, `from_state` or
  `to_state`, so guard every trigger field the automation reads (for example
  `trigger.id if trigger is defined and trigger.id is defined else 'manual'`) and give the manual case a safe
  path: re-check the current state and reconcile, or do nothing.
- Should: use `continue_on_error: true` only on a step whose failure is acceptable, and say why in a comment.

## 7. Helpers and packages

- Must: if the blueprint needs helpers, ship a `<descriptive>_package_template.yaml` and document every helper in
  the README. Generated room packages come from `blueprints/generate_witb_packages_templated.py`.
- Must: helper and entity IDs in templates follow `<domain>.<room_slug>_<thing>` (see [`NAMING.md`](NAMING.md)
  for slugs).

## 8. Comments and style

- Comments explain why, not what, and stay short.
- Long Jinja goes in `variables` with a clear name, not inline in conditions.
- Keep diffs small: don't reformat a whole file in a change about one behaviour.

## 9. Documentation and examples

Per [`CONTRIBUTING.md`](CONTRIBUTING.md): family `README.md`, version `README_<slug>_v<N>.md`,
`CHANGELOG_<slug>.md`, docs page `docs/blueprints/<slug>.md` (Scope, Source, Min HA version, Inputs, Behavior,
Setup order), a row in the docs compatibility matrix, and an example under `examples/<name>/`.
Should: complex blueprints add `rules_<slug>.md` (rules and invariants) and `use_cases_<slug>.md` (cases with
expected outcomes, including races).

## 10. Versions

- Semantic versions: patch = fix with no behaviour change for working setups; minor = new optional input or new
  behaviour that is off by default; major = breaking (input removed or renamed, behaviour changed by default),
  in a new `v<N>` folder with migration notes.
- Every change gets a CHANGELOG entry that says what changed and why.

## 11. Review and testing

- Must: YAML lint and `tools/check_blueprint_docs.py` / `tools/check_blueprint_versions.py` show no new errors.
- Must: before release, test on a real Home Assistant instance: for automations, run each trigger path (or force
  it), read the trace (Settings > Automations > Traces) and check restart/reload recovery; for scripts, run each
  branch and read the script trace.
- Must: an independent review checks the change against this standard and its plan before merge.
- Must: issues, PRs, commits and docs in this repository contain no instance details (IPs, hostnames, URLs,
  tokens, coordinates, people's names, schedules, lock/alarm/garage specifics, pasted logs or traces).

## 12. Working with WITB+

WITB+ is this repository's room-occupancy system: `witb_plus` decides whether a room is occupied,
`witb_plus_actions_lights_fan` runs the room's lights and fan from that, and the `witb_switch_light_profiles` hook
scripts hold switch-specific light behaviour. A blueprint that acts in a room that may run WITB+ should fit in
rather than compete:

- Should: take occupancy as an input and document `binary_sensor.<room_slug>_occupied_effective` (the WITB+ output)
  as the value to use, not a raw motion sensor.
- Should: for the automation override, point at the room's existing `input_boolean.<room_slug>_automation_override`
  from the WITB+ package instead of asking for a new helper.
- Should: read shared values from the WITB+ Actions helpers instead of keeping a second copy, for example the night
  window (`input_datetime.<room_slug>_actions_night_start` / `_night_end`) and day/night brightness
  (`input_number.<room_slug>_actions_brightness_day_pct` / `_night_pct`), with static inputs as the fallback.
- Must: don't fight WITB+ Actions over the same lights or fan. Defer while the room is occupied, or let its commands
  land first (a short delay before correcting). While the room is occupied, don't turn off the lights or fan that
  WITB+ Actions controls if it may own them: its auto-tag helpers are one ownership flag for all its configured
  lights and one for its fan targets (set when it turns them on or claims ones already on), not a per-device
  record, so when a flag is ON, or ownership is unknown because no tag is configured, defer the shutoff until the
  room is empty. Say in KNOWN LIMITS how the two interact.
- Should: put switch- or dimmer-specific light behaviour in a light-profile hook script, called through WITB+
  Actions' lights ON/OFF script inputs, not in a second automation on the same lights.
- Must: new room helpers come from a `_package_template.yaml` and `blueprints/generate_witb_packages_templated.py`
  with a `rooms.yaml`, using the same `<room_slug>` as the room's WITB+ package.

---

## Bringing an older blueprint up to standard

1. Start from the copy that is actually in use (it may be newer than the repo).
2. Keep behaviour the same for existing setups unless the change is deliberate and listed in the CHANGELOG.
3. Work through sections 1-9 above; note in the CHANGELOG which standard items were added.
4. Bump the version (section 10); a new `v<N>` folder only if existing setups would break.
5. Test and review as in section 11.
