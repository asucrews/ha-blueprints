"""Offline HA automation-runtime checks for door_open_light; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. Real state
triggers are attached to a bare Home Assistant core, so trigger wiring, conditions and actions
are all exercised, and a fake `light` service captures every `light.turn_on` call.
Usage: python tests/door_open_light_runtime.py
Fixtures use generic entities. The parity baseline is a hand-written equivalent kept in this
file (one two-branch automation, the pattern the blueprint replaces); nothing is downloaded.
"""

import asyncio
import logging
from pathlib import Path
import tempfile

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.helpers import condition as condition_helper, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/door_open_light/v1/door_open_light.yaml"

DOOR_A = "binary_sensor.example_front_door"
DOOR_B = "binary_sensor.example_back_door"
DOOR_C = "binary_sensor.example_side_door"
LIGHT_A = "light.example_hall"
LIGHT_B = "light.example_kitchen"
LIGHT_C = "light.example_porch"
NIGHT = "binary_sensor.example_night"
OVERRIDE = "input_boolean.example_override"
BLOCK_1 = "input_boolean.example_block"
BLOCK_2 = "binary_sensor.example_block_sensor"
OTHER = "binary_sensor.example_other"

# Instance for door A / lights A (and for door B / light C in the parity run).
INST_A = {"door_sensors": [DOOR_A], "lights": [LIGHT_A], "night_entity": NIGHT}
INST_B = {"door_sensors": [DOOR_B], "lights": [LIGHT_C], "night_entity": NIGHT}

# Hand-written equivalent of today's pattern: one automation, two doors, choose by trigger id.
BASELINE = """
- id: example_door_light_baseline
  alias: "Example door light baseline"
  description: ''
  mode: single
  triggers:
    - trigger: state
      entity_id:
        - binary_sensor.example_front_door
      id: Front
      from: 'off'
      to: 'on'
    - trigger: state
      entity_id:
        - binary_sensor.example_back_door
      id: Back
      from: 'off'
      to: 'on'
  conditions:
    - condition: state
      entity_id: binary_sensor.example_night
      state: 'on'
  actions:
    - choose:
        - conditions:
            - condition: trigger
              id:
                - Front
          sequence:
            - if:
                - condition: state
                  entity_id: light.example_hall
                  state:
                    - 'off'
              then:
                - action: light.turn_on
                  metadata: {}
                  data: {}
                  target:
                    entity_id:
                      - light.example_hall
        - conditions:
            - condition: trigger
              id:
                - Back
          sequence:
            - if:
                - condition: state
                  entity_id: light.example_porch
                  state: 'off'
              then:
                - action: light.turn_on
                  metadata: {}
                  data: {}
                  target:
                    entity_id:
                      - light.example_porch
"""


def expand(text, bp_inputs, index=0):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": f"test_door_open_light_{index}",
        "alias": f"Test door open light {index}",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def bp(text, *inputs):
    return lambda: [expand(text, item, index) for index, item in enumerate(inputs)]


def baseline():
    return [PLATFORM_SCHEMA(item) for item in parse_yaml(BASELINE)]


async def run(automations, initial, steps, *, manual=False):
    """Attach the triggers, apply `steps`, return the captured `light.turn_on` calls.

    automations: callable returning the validated automation configs (called once `hass` exists).
    steps: (entity_id, state, attributes).
    manual: run every automation once with no trigger and conditions skipped (UI "Run").
    """
    with tempfile.TemporaryDirectory(prefix="door-open-light-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)

        calls = []

        @core.callback
        def turn_on(call):
            data = dict(call.data)
            entities = data.pop("entity_id")
            entities = [entities] if isinstance(entities, str) else list(entities)
            calls.append({"entities": sorted(entities), "data": data})

        hass.services.async_register("light", "turn_on", turn_on)
        for entity_id, state in initial.items():
            hass.states.async_set(entity_id, state)

        pending = []
        unsubs = []
        scripts = []
        run_actions_list = []
        # Schema validation builds Template objects, which need `hass` to exist already.
        for index, valid in enumerate(automations()):
            name = f"test_door_open_light_{index}"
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

            async def run_actions(run_variables, skip_conditions=False, valid=valid, trigger_vars=trigger_vars, cond_fn=cond_fn, script=script):
                variables = valid["variables"].async_render(hass, {**trigger_vars, **run_variables}) if "variables" in valid else {**trigger_vars, **run_variables}
                if skip_conditions or cond_fn(variables):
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
                    await run_actions({}, skip_conditions=True)
                await hass.async_block_till_done()
            for entity_id, state, attrs in steps:
                hass.states.async_set(entity_id, state, attrs or {})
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


def base(**extra):
    """Doors closed, night on, lights off, plus extras."""
    return {
        DOOR_A: "off", DOOR_B: "off", DOOR_C: "off",
        LIGHT_A: "off", LIGHT_B: "off", LIGHT_C: "off",
        NIGHT: "on", **extra,
    }


def open_a():
    return [(DOOR_A, "on", None)]


async def main():
    text = (ROOT / SOURCE).read_text()
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    one = bp(text, INST_A)

    # 1. Door off -> on, night on, all lights off: one turn_on, the lights as target, no data keys.
    calls = await run(one, base(), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    two_lights = bp(text, {**INST_A, "lights": [LIGHT_A, LIGHT_B]})
    calls = await run(two_lights, base(), open_a())
    assert calls == [{"entities": [LIGHT_A, LIGHT_B], "data": {}}], calls
    ok("door opens at night, lights off: one light.turn_on on the lights, no data")

    # 2. brightness_pct 40 -> data brightness_pct; 0 / unset -> no data.
    calls = await run(bp(text, {**INST_A, "brightness_pct": 40}), base(), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {"brightness_pct": 40}}], calls
    calls = await run(bp(text, {**INST_A, "brightness_pct": 0}), base(), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    ok("brightness_pct 40 sends brightness_pct 40; 0 sends nothing")

    # 3. Night off / unavailable / unknown -> no call; night_entity empty -> call.
    for night_state in ("off", "unavailable", "unknown"):
        calls = await run(one, base(**{NIGHT: night_state}), open_a())
        assert calls == [], (night_state, calls)
    no_night = bp(text, {"door_sensors": [DOOR_A], "lights": [LIGHT_A]})
    calls = await run(no_night, base(**{NIGHT: "off"}), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    ok("night off/unavailable/unknown: no call; night_entity empty: call")

    # 4. Any light on / unavailable / unknown -> no call (also with two lights, one on).
    for light_state in ("on", "unavailable", "unknown"):
        calls = await run(one, base(**{LIGHT_A: light_state}), open_a())
        assert calls == [], (light_state, calls)
        calls = await run(two_lights, base(**{LIGHT_B: light_state}), open_a())
        assert calls == [], (light_state, calls)
    ok("any light on/unavailable/unknown: no call, including one on in a two-light list")

    # 5. Door edges that must not turn a light on.
    for start in ("unavailable", "unknown"):
        calls = await run(one, base(**{DOOR_A: start}), open_a())
        assert calls == [], (start, calls)
    calls = await run(one, base(**{DOOR_A: "on"}), [(DOOR_A, "off", None)])
    assert calls == [], calls
    calls = await run(one, base(), [(DOOR_A, "off", {"battery": "ok"})])
    assert calls == [], calls
    calls = await run(one, base(), [(DOOR_A, "unavailable", None), (DOOR_A, "on", None)])
    assert calls == [], calls
    ok("unavailable/unknown -> on, on -> off, off -> off attribute change: no call")

    # 6. Override, blocking entities, extra conditions.
    controlled = bp(text, {
        **INST_A,
        "automation_override": OVERRIDE,
        "blocking_entities": [BLOCK_1, BLOCK_2],
        "extra_conditions": [{"condition": "state", "entity_id": OTHER, "state": "on"}],
    })
    clear = base(**{OVERRIDE: "off", BLOCK_1: "off", BLOCK_2: "off", OTHER: "on"})
    calls = await run(controlled, clear, open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    for key, value in ((OVERRIDE, "on"), (BLOCK_1, "on"), (BLOCK_2, "on"), (OTHER, "off")):
        calls = await run(controlled, {**clear, key: value}, open_a())
        assert calls == [], (key, value, calls)
    # Unset overrides and blockers validate and do not block.
    calls = await run(one, base(), open_a())
    assert len(calls) == 1, calls
    ok("override on, blocker on (either), extra condition false: no call; all clear: call")

    # 7. Two door sensors in one instance: each off -> on triggers.
    doors = bp(text, {**INST_A, "door_sensors": [DOOR_A, DOOR_B]})
    calls = await run(doors, base(), [(DOOR_A, "on", None)])
    assert len(calls) == 1, calls
    calls = await run(doors, base(), [(DOOR_B, "on", None)])
    assert len(calls) == 1, calls
    calls = await run(doors, base(), [(DOOR_C, "on", None)])
    assert calls == [], calls
    ok("two door sensors: each triggers, an unlisted door does not")

    # 8. Manual run (no trigger, conditions skipped): call if all lights off, none if any on; no error.
    calls = await run(one, base(), [], manual=True)
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    calls = await run(one, base(**{NIGHT: "off"}), [], manual=True)
    assert len(calls) == 1, calls  # conditions are skipped by Run
    calls = await run(two_lights, base(**{LIGHT_B: "on"}), [], manual=True)
    assert calls == [], calls
    ok("manual run: turns the lights on if all off, nothing if any is on, no error")

    # 9. Parity with the hand-written two-branch automation (two instances vs one automation).
    both = bp(text, INST_A, INST_B)
    cases = {
        "front door at night": (base(), [(DOOR_A, "on", None)]),
        "back door at night": (base(), [(DOOR_B, "on", None)]),
        "both doors at night": (base(), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "day": (base(**{NIGHT: "off"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "night unavailable": (base(**{NIGHT: "unavailable"}), [(DOOR_A, "on", None)]),
        "night unknown": (base(**{NIGHT: "unknown"}), [(DOOR_B, "on", None)]),
        "front light on": (base(**{LIGHT_A: "on"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "back light on": (base(**{LIGHT_C: "on"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "light unavailable": (base(**{LIGHT_A: "unavailable", LIGHT_C: "unknown"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "door unavailable -> on": (base(**{DOOR_A: "unavailable", DOOR_B: "unknown"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "door closes": (base(**{DOOR_A: "on", DOOR_B: "on"}), [(DOOR_A, "off", None), (DOOR_B, "off", None)]),
        "attribute change": (base(), [(DOOR_A, "off", {"x": 1}), (DOOR_B, "off", {"x": 1})]),
    }
    for name, (init, steps) in cases.items():
        new = sorted(map(str, await run(both, init, steps)))
        old = sorted(map(str, await run(baseline, init, steps)))
        assert new == old, (name, old, new)
    ok("two blueprint instances and the hand-written automation make identical calls (12 cases)")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
