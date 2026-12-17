"""Offline HA automation-runtime checks for ups_alerts; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. Real state
triggers are attached to a bare Home Assistant core, so trigger wiring, conditions and actions
are all exercised, and a fake `notify.test_phone` action captures every notification.
Usage: python tests/ups_alerts_runtime.py
Fixtures use generic entities. The parity baseline is a hand-written equivalent kept in this
file (three separate automations, the pattern the blueprint replaces); nothing is downloaded.
"""

import asyncio
import logging
from pathlib import Path
import tempfile
import time

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.helpers import condition as condition_helper, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/ups_alerts/v1/ups_alerts.yaml"

ON = "binary_sensor.test_ups_on_battery"
LOW = "binary_sensor.test_ups_low_battery"
REPLACE = "binary_sensor.test_ups_replace_battery"
LOAD = "sensor.test_ups_load"
CHARGE = "sensor.test_ups_battery_charge"
RUNTIME = "sensor.test_ups_battery_runtime"
NOTIFY = "notify.test_phone"
OTHER = "binary_sensor.test_other"

FULL = {
    "ups_name": "Test UPS",
    "on_battery_entity": ON,
    "low_battery_entity": LOW,
    "replace_battery_entity": REPLACE,
    "load_power_entity": LOAD,
    "battery_charge_entity": CHARGE,
    "battery_runtime_entity": RUNTIME,
    "notify_action": NOTIFY,
    "notification_tag_prefix": "test-ups",
}
MINIMAL = {  # only the required inputs
    "ups_name": "Test UPS",
    "on_battery_entity": ON,
    "notify_action": NOTIFY,
    "notification_tag_prefix": "test-ups",
}

# Hand-written equivalent of the blueprint (three automations), used for parity.
BASELINE = """
- id: test_ups_power_event
  alias: "Test UPS power out / restored"
  description: >-
    Notify when the Test UPS switches to battery power and replace the
    notification with outage duration and battery charge when line power
    returns. Only triggers on off/on transitions so restarts do not fire.
  mode: queued
  triggers:
    - trigger: state
      id: outage
      entity_id: binary_sensor.test_ups_on_battery
      from: "off"
      to: "on"
    - trigger: state
      id: restored
      entity_id: binary_sensor.test_ups_on_battery
      from: "on"
      to: "off"
  actions:
    - choose:
        - conditions:
            - condition: trigger
              id: outage
          sequence:
            - action: notify.test_phone
              data:
                title: "Power out (Test UPS)"
                message: >-
                  {% set watts = (states('sensor.test_ups_load') | float(0) | round(0) | int) ~ ' W'
                     if has_value('sensor.test_ups_load') else 'unknown' %}
                  {% set runtime_min = ((states('sensor.test_ups_battery_runtime') | float(0) / 60) | round(0) | int) ~ ' min'
                     if has_value('sensor.test_ups_battery_runtime') else 'unknown' %}
                  Test UPS switched to battery (binary_sensor.test_ups_on_battery).
                  Load: {{ watts }}, runtime left: {{ runtime_min }}.
                data:
                  tag: test-ups-power
        - conditions:
            - condition: trigger
              id: restored
          sequence:
            - action: notify.test_phone
              data:
                title: "Power restored (Test UPS)"
                message: >-
                  {% if trigger is defined and trigger.from_state is defined
                        and trigger.from_state is not none
                        and trigger.from_state.last_changed is not none %}
                    {% set secs = [(now() - trigger.from_state.last_changed).total_seconds() | round(0) | int, 0] | max %}
                    {% if secs >= 3600 %}
                      {% set duration = (secs // 3600) ~ 'h ' ~ ((secs % 3600) // 60) ~ 'm' %}
                    {% elif secs >= 60 %}
                      {% set duration = (secs // 60) ~ 'm ' ~ (secs % 60) ~ 's' %}
                    {% else %}
                      {% set duration = secs ~ 's' %}
                    {% endif %}
                  {% else %}
                    {% set duration = 'unknown' %}
                  {% endif %}
                  {% set charge = (states('sensor.test_ups_battery_charge') | float(0) | round(0) | int) ~ '%'
                     if has_value('sensor.test_ups_battery_charge') else 'unknown' %}
                  Test UPS power restored after {{ duration }} (binary_sensor.test_ups_on_battery).
                  Battery charge: {{ charge }}.
                data:
                  tag: test-ups-power

- id: test_ups_low_battery
  alias: "Test UPS low battery"
  description: >-
    Send a high-priority notification when the Test UPS enters a low
    battery state.
  mode: single
  triggers:
    - trigger: state
      entity_id: binary_sensor.test_ups_low_battery
      from: "off"
      to: "on"
  actions:
    - action: notify.test_phone
      data:
        title: "Test UPS battery low"
        message: >-
          {% set charge = (states('sensor.test_ups_battery_charge') | float(0) | round(0) | int) ~ '%'
             if has_value('sensor.test_ups_battery_charge') else 'unknown' %}
          {% set runtime_min = ((states('sensor.test_ups_battery_runtime') | float(0) / 60) | round(0) | int) ~ ' min'
             if has_value('sensor.test_ups_battery_runtime') else 'unknown' %}
          Test UPS battery is low (binary_sensor.test_ups_low_battery).
          Charge: {{ charge }}, runtime left: {{ runtime_min }}.
        data:
          priority: high
          ttl: 0
          tag: test-ups-low-battery

- id: test_ups_replace_battery
  alias: "Test UPS replace battery"
  description: >-
    Notify when the Test UPS flags its battery for replacement.
  mode: single
  triggers:
    - trigger: state
      entity_id: binary_sensor.test_ups_replace_battery
      from: "off"
      to: "on"
  actions:
    - action: notify.test_phone
      data:
        title: "Test UPS replace battery"
        message: >-
          Test UPS flagged its battery for replacement
          (binary_sensor.test_ups_replace_battery).
        data:
          tag: test-ups-replace-battery
"""

READINGS = {LOAD: "189", CHARGE: "100", RUNTIME: "1980"}
BROKEN = {LOAD: "unavailable", CHARGE: "unavailable", RUNTIME: "unknown"}


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_ups_alerts",
        "alias": "Test UPS alerts",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return [PLATFORM_SCHEMA(bound.async_substitute())]


def baseline_automations():
    return [PLATFORM_SCHEMA(item) for item in parse_yaml(BASELINE)]


def bp(text, bp_inputs):
    return lambda: expand(text, bp_inputs)


async def run(automations, initial, steps, *, manual=False):
    """Attach the triggers, apply `steps`, return the captured notifications.

    automations: callable returning the validated automation configs (called once `hass` exists).
    steps: (entity_id, state, attributes, age_seconds); age_seconds back-dates last_changed.
    """
    with tempfile.TemporaryDirectory(prefix="ups-alerts-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)

        calls = []

        @core.callback
        def notify(call):
            calls.append(dict(call.data))

        hass.services.async_register("notify", "test_phone", notify)
        for entity_id, state in initial.items():
            hass.states.async_set(entity_id, state)

        pending = []
        unsubs = []
        scripts = []
        run_actions_list = []
        # Schema validation builds Template objects, which need `hass` to exist already.
        for index, valid in enumerate(automations()):
            name = f"test_ups_alerts_{index}"
            await async_validate_actions_config(hass, valid["actions"])
            triggers = await async_validate_trigger_config(hass, valid["triggers"])
            conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
            trigger_vars = (
                valid["trigger_variables"].async_render(hass, {}, limited=True) if "trigger_variables" in valid else {}
            )
            cond_fn = await condition_helper.async_conditions_from_config(
                hass, conditions, logging.getLogger(__name__), name
            )
            script_kwargs = {"script_mode": valid["mode"]}
            if "max" in valid:
                script_kwargs["max_runs"] = valid["max"]
            script = Script(hass, valid["actions"], name, "automation", **script_kwargs)
            scripts.append(script)

            async def run_actions(run_variables, valid=valid, trigger_vars=trigger_vars, cond_fn=cond_fn, script=script):
                variables = valid["variables"].async_render(hass, {**trigger_vars, **run_variables}) if "variables" in valid else {**trigger_vars, **run_variables}
                if cond_fn(variables):
                    await script.async_run(variables, core.Context())

            run_actions_list.append(run_actions)

            @core.callback
            def action(run_variables, context=None, run_actions=run_actions):
                pending.append(hass.async_create_task(run_actions(run_variables)))

            unsub = await async_initialize_triggers(
                hass, triggers, action, "automation", name, lambda level, msg, **kw: None, variables=trigger_vars,
            )
            if unsub:
                unsubs.append(unsub)
        try:
            if manual:
                for run_actions in run_actions_list:
                    await run_actions({})
                await hass.async_block_till_done()
            for entity_id, state, attrs, age in steps:
                stamp = time.time() - age if age else None
                hass.states.async_set(entity_id, state, attrs or {}, timestamp=stamp)
                await hass.async_block_till_done()
                if pending:
                    await asyncio.gather(*pending)  # raises if an action errored
                    pending.clear()
                await hass.async_block_till_done()
            return calls
        finally:
            for unsub in unsubs:
                unsub()
            for script in scripts:
                await script.async_stop()
            await hass.async_stop()


def initial(readings, **extra):
    return {ON: "off", LOW: "off", REPLACE: "off", **readings, **extra}


def outage(readings):
    return initial(readings), [(ON, "on", None, 0)]


def restored(readings, seconds):
    return initial(readings), [(ON, "on", None, seconds), (ON, "off", None, 0)]


def low(readings):
    return initial(readings), [(LOW, "on", None, 0)]


def replace(readings):
    return initial(readings), [(REPLACE, "on", None, 0)]


async def main():
    text = (ROOT / SOURCE).read_text()
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    blueprint = bp(text, FULL)
    minimal = bp(text, MINIMAL)
    baseline = baseline_automations

    # 1. Outage: one call with title, message and tag.
    init, steps = outage(READINGS)
    calls = await run(blueprint, init, steps)
    assert len(calls) == 1, calls
    assert calls[0]["title"] == "Power out (Test UPS)", calls
    assert "Load: 189 W, runtime left: 33 min." in calls[0]["message"], calls
    assert f"Test UPS switched to battery ({ON})." in calls[0]["message"], calls
    assert calls[0]["data"] == {"tag": "test-ups-power"}, calls
    ok("outage: title, message (189 W, 33 min), data tag")

    # 2. Outage with broken readings, and with the reading inputs empty / sensors absent.
    for label, auts, init_states in (
        ("unavailable/unknown readings", blueprint, initial(BROKEN)),
        ("reading inputs empty", minimal, initial({})),
    ):
        calls = await run(auts, init_states, [(ON, "on", None, 0)])
        assert len(calls) == 1 and "Load: unknown, runtime left: unknown." in calls[0]["message"], (label, calls)
    ok("outage: unavailable, unknown and empty readings render 'unknown'")

    # 3. Restored durations and charge.
    for seconds, text_duration in ((45, "45s"), (307, "5m 7s"), (7380, "2h 3m")):
        init, steps = restored(READINGS, seconds)
        calls = await run(blueprint, init, steps)
        assert len(calls) == 2 and calls[1]["title"] == "Power restored (Test UPS)", calls
        assert f"power restored after {text_duration} ({ON})." in calls[1]["message"], (seconds, calls)
        assert "Battery charge: 100%." in calls[1]["message"], calls
        assert calls[1]["data"] == {"tag": "test-ups-power"}, calls
    init, steps = restored(BROKEN, 45)
    calls = await run(blueprint, init, steps)
    assert "Battery charge: unknown." in calls[1]["message"], calls
    init, steps = restored({}, 45)
    calls = await run(minimal, init, steps)
    assert "Battery charge: unknown." in calls[1]["message"], calls
    ok("restored: 45s, 5m 7s, 2h 3m; charge 100% / unknown / empty input")

    # 4. Low battery.
    init, steps = low(READINGS)
    calls = await run(blueprint, init, steps)
    assert len(calls) == 1 and calls[0]["title"] == "Test UPS battery low", calls
    assert calls[0]["data"] == {"priority": "high", "ttl": 0, "tag": "test-ups-low-battery"}, calls
    assert "Charge: 100%, runtime left: 33 min." in calls[0]["message"], calls
    assert f"Test UPS battery is low ({LOW})." in calls[0]["message"], calls
    calls = await run(blueprint, *low(BROKEN))
    assert "Charge: unknown, runtime left: unknown." in calls[0]["message"], calls
    ok("low battery: title, high priority data, text, unknown readings")

    # 5. Replace battery.
    calls = await run(blueprint, *replace(READINGS))
    assert len(calls) == 1 and calls[0]["title"] == "Test UPS replace battery", calls
    assert calls[0]["data"] == {"tag": "test-ups-replace-battery"}, calls
    assert f"Test UPS flagged its battery for replacement ({REPLACE})." in calls[0]["message"], calls
    ok("replace battery: title, message, data tag")

    # 6. Transitions that must not notify.
    # Startup restore: sensors begin unavailable, so the first real value is not an edge.
    start = {ON: "unavailable", LOW: "unavailable", REPLACE: "unavailable", **READINGS}
    calls = await run(blueprint, start, [
        (ON, "on", None, 0), (ON, "unknown", None, 0), (ON, "unavailable", None, 0), (ON, "off", None, 0),
        (ON, "off", {"note": "x"}, 0),
        (LOW, "on", None, 0), (LOW, "unknown", None, 0), (LOW, "off", None, 0),
        (REPLACE, "unknown", None, 0), (REPLACE, "on", None, 0), (REPLACE, "unavailable", None, 0),
    ])
    assert calls == [], calls
    # Hops through unavailable/unknown from a normal state: the way back is not an edge either.
    calls = await run(blueprint, initial(READINGS), [
        (ON, "unavailable", None, 0), (ON, "on", None, 0), (ON, "unknown", None, 0), (ON, "off", None, 0),
        (LOW, "unavailable", None, 0), (LOW, "on", None, 0),
        (REPLACE, "unknown", None, 0), (REPLACE, "on", None, 0),
    ])
    assert calls == [], calls
    ok("unavailable/unknown hops and attribute-only changes send nothing")

    # 7. Optional triggers disabled: the blueprint validates, outage still works, low/replace do nothing.
    calls = await run(minimal, initial({}), [(LOW, "on", None, 0), (REPLACE, "on", None, 0)])
    assert calls == [], calls
    calls = await run(minimal, initial({}), [(ON, "on", None, 0)])
    assert len(calls) == 1 and calls[0]["title"] == "Power out (Test UPS)", calls
    ok("empty low/replace inputs: validates, triggers disabled, outage works")

    # 8. Manual run (no trigger): no call, no error.
    calls = await run(blueprint, initial(READINGS), [], manual=True)
    assert calls == [], calls
    ok("manual run sends nothing and does not error")

    # 9. Parity with the hand-written automations for cases 1-5.
    cases = {
        "outage": [outage(READINGS), outage(BROKEN), outage({})],
        "restored 45s": [restored(READINGS, 45), restored(BROKEN, 45), restored({}, 45)],
        "restored 5m 7s": [restored(READINGS, 307)],
        "restored 2h 3m": [restored(READINGS, 7380)],
        "low battery": [low(READINGS), low(BROKEN), low({})],
        "replace battery": [replace(READINGS), replace(BROKEN)],
    }
    for name, variants in cases.items():
        for init, steps in variants:
            new = await run(blueprint, init, steps)
            old = await run(baseline, init, steps)
            assert new == old, (name, init, old, new)
            assert new, name
    ok("blueprint and hand-written automations send identical title/message/data")

    # 10. extra_conditions false -> no call; true -> call.
    gate = f"{OTHER}"
    blocked = bp(
        text,
        {**FULL, "extra_conditions": [{"condition": "state", "entity_id": gate, "state": "on"}]},
    )
    calls = await run(blocked, initial(READINGS, **{gate: "off"}), [(ON, "on", None, 0), (LOW, "on", None, 0)])
    assert calls == [], calls
    calls = await run(blocked, initial(READINGS, **{gate: "on"}), [(ON, "on", None, 0)])
    assert len(calls) == 1, calls
    ok("extra_conditions gate every notification")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
