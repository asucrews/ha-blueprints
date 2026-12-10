# Vacuum Job Manager (iRobot) v1.3.1

## Scope

- Source blueprint: `blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager.yaml`
- Blueprint name: `Vacuum Job Manager - iRobot (1.3.1)`
- Domain: `automation`
- Home Assistant minimum: `2026.12.1`

This blueprint manages vacuum job lifecycle and helper state with iRobot mission-counter completion, watchdog handling, and optional WITB/light integration.

## Companion File

- Helper package template: `blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager_package_template.yaml`

Generate the helpers per vacuum with the shared generator (a direct copy leaves a literal `room_slug` in the entity IDs):

```bash
python3 blueprints/generate_witb_packages_templated.py --rooms "Roomba" --key-suffix _vacuum --template blueprints/automation/vacuum_job_manager/v1/vacuum_job_manager_package_template.yaml --out packages/vacuum
```

This writes `packages/vacuum/roomba.yaml` (package key `roomba_vacuum`) with entities named `<slug>_vacjob_*` (for example `input_boolean.roomba_vacjob_enabled`, `counter.roomba_vacjob_canceled`, `timer.roomba_vacjob_watchdog`).

It defines the required helper entities:
- booleans (`enabled`, `requested`, `active`, `error`)
- phase `input_select`
- last start/end `input_datetime`
- failures `counter` and canceled `counter`
- max runtime and the three baseline `input_number` helpers (`base_successful`, `base_failed`, `base_canceled`)
- run-now `input_button`
- watchdog `timer`

## Core Behavior

1. Request flow:
   - `request_button` press or schedule hit can set `requested` ON and phase to `queued`.
2. Start gate:
   - Starts only when `enabled=on`, `requested=on`, `active=off`, and vacuum is `docked`.
3. Active-job setup:
   - Snapshots baseline mission counters.
   - Starts watchdog timer.
   - Optionally enables WITB overrides and turns on configured lights/switches.
4. Completion detection:
   - Ends job only when mission counters increment (`successful`, `failed`, `canceled`).
   - Does not use `docked` as completion by itself.
5. End-job cleanup:
   - Cancels watchdog.
   - Disables WITB overrides.
   - Turns lights/switches off only when no configured occupancy entity is ON.
   - Updates phase and timestamps.
6. Watchdog timeout:
   - Sends `vacuum.return_to_base` and optional notification.

## Input Reference

### Required Entities

- `vacuum_entity`
- `enabled_boolean`
- `requested_boolean`
- `active_boolean`
- `error_boolean`
- `phase_select`
- `last_start_datetime`
- `last_end_datetime`
- `failures_counter` (failed missions and watchdog force-closes)
- `canceled_counter` (iRobot-reported canceled missions, added in v1.3)
- `watchdog_timer`
- `max_runtime_min`
- `request_button`
- `successful_missions_sensor`
- `failed_missions_sensor`
- `canceled_missions_sensor`
- `base_successful_input`
- `base_failed_input`
- `base_canceled_input`

### Schedule

- `use_schedule` (default: `false`)
- `schedule_time` (default: `10:00:00`)
- `schedule_days` (default: `mon, tue, wed, thu, fri`)

### Notifications

- `notify_service` (default: empty; full service name, for example `notify.example_service`, because the value is used as the action as written)

### v1.1 Integration Controls

- `vacuum_lighting_entities` (default: empty)
- `witb_automation_override_booleans` (default: empty)
- `occupancy_entities` (default: empty)

## Trigger Summary

- request button press
- schedule time tick
- requested boolean ON
- vacuum state changes
- watchdog timer finished
- mission counter changes (`successful`, `failed`, `canceled`)

## Recommended Setup Order

1. Generate and load the helpers from `vacuum_job_manager_package_template.yaml` (see Companion File), then reload or restart so they exist.
2. Create automation from blueprint and bind all required entities.
3. Verify phase transitions and mission-counter completion behavior.
4. Add optional lights/WITB override/occupancy gating after baseline behavior is stable.
