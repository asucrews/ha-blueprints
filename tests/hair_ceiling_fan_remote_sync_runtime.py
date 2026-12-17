"""Offline HA automation-runtime checks for hair_ceiling_fan_remote_sync; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. Real state
triggers are attached to a bare Home Assistant core, so trigger wiring, the condition and
the actions are all exercised. Usage: python tests/hair_ceiling_fan_remote_sync_runtime.py
Fixtures use generic entities. The 1.0.1 baseline is read from Git, never downloaded.
"""

import asyncio
import logging
from pathlib import Path
import subprocess
import tempfile

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.helpers import condition as condition_helper, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/hair_ceiling_fan_remote_sync/v1/hair_ceiling_fan_remote_sync.yaml"
BASELINE = "bdf8444"  # 1.0.1

STATE = "input_boolean.test_fan_state"
PERCENT = "input_number.test_fan_speed_percentage"
PRESET = "input_select.test_fan_speed_preset"
DIRECTION = "input_select.test_fan_direction"
LIGHT_HELPER = "input_number.test_fan_light_brightness"
LIGHT_EVENT = "event.test_fan_light_on"
UNLISTED = "event.test_fan_unlisted"


def power_events():
    return [f"event.test_fan_power_{n}" for n in range(1, 7)]


def direction_events():
    return [f"event.test_fan_direction_{n}" for n in range(1, 7)]


def speed_event(n):
    return f"event.test_fan_speed_{n}"


def inputs(power, direction, *, light=True):
    out = {
        "fan_power_event": power,
        "fan_direction_event": direction,
        "fan_state_helper": STATE,
        "fan_speed_percentage_helper": PERCENT,
        "fan_speed_preset_helper": PRESET,
        "fan_direction_helper": DIRECTION,
    }
    for n in range(1, 7):
        out[f"fan_speed_{n}_event"] = speed_event(n)
    if light:
        out["light_power_event"] = LIGHT_EVENT
        out["light_brightness_helper"] = LIGHT_HELPER
    return out


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_hair_sync",
        "alias": "Test hair sync",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


async def run(text, bp_inputs, presses):
    """Attach the triggers, fire `presses` [(entity, event_type)], return the service calls and final states."""
    with tempfile.TemporaryDirectory(prefix="hair-sync-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)

        calls = []

        def make_service(domain, service, apply):
            @core.callback
            def handler(call):
                ids = call.data["entity_id"]
                ids = [ids] if isinstance(ids, str) else list(ids)
                for entity_id in ids:
                    calls.append((f"{domain}.{service}", entity_id, {k: v for k, v in call.data.items() if k != "entity_id"}))
                    apply(entity_id, call.data)

            hass.services.async_register(domain, service, handler)

        def toggle(entity_id, data):
            hass.states.async_set(entity_id, "off" if hass.states.get(entity_id).state == "on" else "on")

        make_service("input_boolean", "toggle", toggle)
        make_service("input_boolean", "turn_on", lambda e, d: hass.states.async_set(e, "on"))
        make_service("input_number", "set_value", lambda e, d: hass.states.async_set(e, str(d["value"])))
        make_service("input_select", "select_option", lambda e, d: hass.states.async_set(e, d["option"]))

        hass.states.async_set(STATE, "off")
        hass.states.async_set(PERCENT, "50")
        hass.states.async_set(PRESET, "3")
        hass.states.async_set(DIRECTION, "forward")
        hass.states.async_set(LIGHT_HELPER, "0")
        event_entities = power_events() + direction_events() + [speed_event(n) for n in range(1, 7)]
        for entity_id in event_entities + [LIGHT_EVENT, UNLISTED]:
            hass.states.async_set(entity_id, "2026-01-01T00:00:00.000+00:00", {"event_type": "single_press"})

        valid = expand(text, bp_inputs)
        await async_validate_actions_config(hass, valid["actions"])
        triggers = await async_validate_trigger_config(hass, valid["triggers"])
        conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
        trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True) if "trigger_variables" in valid else {}
        cond_fn = await condition_helper.async_conditions_from_config(
            hass, conditions, logging.getLogger(__name__), "test_hair_sync"
        )
        script = Script(
            hass, valid["actions"], "test_hair_sync", "automation",
            script_mode=valid["mode"], max_exceeded=valid["max_exceeded"],
        )
        pending = []

        async def run_actions(run_variables, context=None):
            variables = valid["variables"].async_render(hass, {**trigger_vars, **run_variables})
            if cond_fn(variables):
                await script.async_run(variables, core.Context())

        @core.callback
        def action(run_variables, context=None):
            pending.append(hass.async_create_task(run_actions(run_variables, context)))

        unsub = await async_initialize_triggers(
            hass, triggers, action, "automation", "test_hair_sync",
            lambda level, msg, **kw: None, variables=trigger_vars,
        )
        try:
            for i, (entity_id, event_type) in enumerate(presses, start=1):
                hass.states.async_set(
                    entity_id, f"2026-01-01T00:00:0{i}.000+00:00", {"event_type": event_type}
                )
                await hass.async_block_till_done()
                if pending:
                    await asyncio.gather(*pending)
                    pending.clear()
                await hass.async_block_till_done()
            final = {e: hass.states.get(e).state for e in (STATE, PERCENT, PRESET, DIRECTION, LIGHT_HELPER)}
            return calls, final
        finally:
            if unsub:
                unsub()
            await script.async_stop()
            await hass.async_stop()


UNTOUCHED = {STATE: "off", PERCENT: "50", PRESET: "3", DIRECTION: "forward", LIGHT_HELPER: "0"}


async def main():
    candidate = (ROOT / SOURCE).read_text()
    baseline = subprocess.check_output(["git", "show", f"{BASELINE}:{SOURCE}"], cwd=ROOT, text=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 0. Power and direction accept several event entities; the others stay single-entity.
    blueprint = parse_yaml(candidate)["blueprint"]["input"]
    fan_inputs = blueprint["fan_events"]["input"]
    light_inputs = blueprint["light_sync"]["input"]
    for key in ("fan_power_event", "fan_direction_event"):
        assert fan_inputs[key]["selector"]["entity"]["multiple"] is True, key
        assert "default" not in fan_inputs[key], key  # still required
    for n in range(1, 7):
        assert fan_inputs[f"fan_speed_{n}_event"]["selector"]["entity"]["multiple"] is False
    assert light_inputs["light_power_event"]["selector"]["entity"]["multiple"] is False
    ok("power/direction inputs are multiple and required; speed and light stay single")

    multi = inputs(power_events(), direction_events())

    # 1. Any of the 6 Power events toggles state only (preset and percentage untouched).
    for event in power_events():
        calls, final = await run(candidate, multi, [(event, "single_press")])
        assert calls == [("input_boolean.toggle", STATE, {})], (event, calls)
        assert final == {**UNTOUCHED, STATE: "on"}, (event, final)
    ok("each of 6 power events toggles state only")

    # 1b. Pressing a power event twice toggles back.
    calls, final = await run(candidate, multi, [(power_events()[2], "single_press"), (power_events()[5], "single_press")])
    assert final == UNTOUCHED and len(calls) == 2, (calls, final)
    ok("power events toggle on and off across variants")

    # 2. Any of the 6 Direction events flips direction only.
    for event in direction_events():
        calls, final = await run(candidate, multi, [(event, "single_press")])
        assert calls == [("input_select.select_option", DIRECTION, {"option": "reverse"})], (event, calls)
        assert final == {**UNTOUCHED, DIRECTION: "reverse"}, (event, final)
    ok("each of 6 direction events flips direction only")

    # 3. Speed N and light behave as in 1.0.1.
    single = inputs(power_events()[0], direction_events()[0])
    for n in range(1, 7):
        new_calls, new_final = await run(candidate, multi, [(speed_event(n), "single_press")])
        old_calls, old_final = await run(baseline, single, [(speed_event(n), "single_press")])
        assert new_calls == old_calls and new_final == old_final, (n, old_calls, new_calls)
        assert new_final[PRESET] == str(n) and new_final[STATE] == "on", new_final
    old_calls, old_final = await run(baseline, single, [(LIGHT_EVENT, "single_press")])
    new_calls, new_final = await run(candidate, multi, [(LIGHT_EVENT, "single_press")])
    assert new_calls == old_calls and new_final == old_final and new_final[LIGHT_HELPER] == "100"
    ok("speed N and light match 1.0.1")

    # 4. Single-string fan_power_event / fan_direction_event still fire (1.0.1-style instance).
    for name, text in (("candidate", candidate), ("baseline", baseline)):
        calls, final = await run(text, single, [(power_events()[0], "single_press"), (direction_events()[0], "single_press")])
        assert final == {**UNTOUCHED, STATE: "on", DIRECTION: "reverse"}, (name, final)
    ok("single-string power/direction inputs still fire")

    # 5. Empty light_power_event: no light trigger; an unlisted event does nothing; others still work.
    no_light = inputs(power_events(), direction_events(), light=False)
    calls, final = await run(candidate, no_light, [(UNLISTED, "single_press"), (LIGHT_EVENT, "single_press")])
    assert calls == [] and final == UNTOUCHED, (calls, final)
    calls, final = await run(candidate, no_light, [(power_events()[1], "single_press")])
    assert final[STATE] == "on"
    empty_light = {**no_light, "light_power_event": [], "light_brightness_helper": LIGHT_HELPER}
    calls, final = await run(candidate, empty_light, [(LIGHT_EVENT, "single_press")])
    assert calls == [] and final == UNTOUCHED, (calls, final)
    ok("empty light_power_event does not trigger")

    # 6. Non-single_press events are ignored.
    calls, final = await run(candidate, multi, [(power_events()[3], "double_press"), (direction_events()[3], "long_press")])
    assert calls == [] and final == UNTOUCHED, (calls, final)
    ok("non-single_press events ignored")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
