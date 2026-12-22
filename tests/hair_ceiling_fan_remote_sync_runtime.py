"""Offline HA automation-runtime checks for hair_ceiling_fan_remote_sync; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. Real state
triggers are attached to a bare Home Assistant core, so trigger wiring, the condition and
the actions are all exercised. Usage: python tests/hair_ceiling_fan_remote_sync_runtime.py
Fixtures use generic entities. The 1.0.1 and 1.1.0 baselines are read from Git, never downloaded.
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
BASELINE_101 = "bdf8444"  # 1.0.1
BASELINE_110 = "origin/main"  # 1.1.0

STATE = "input_boolean.test_fan_state"
PERCENT = "input_number.test_fan_speed_percentage"
PRESET = "input_select.test_fan_speed_preset"
DIRECTION = "input_select.test_fan_direction"
LIGHT_HELPER = "input_number.test_fan_light_brightness"
LEVEL_HELPER = "input_number.test_fan_light_level"
COLOR_HELPER = "input_number.test_fan_light_color"
LIGHT_EVENT = "event.test_fan_light_on"
UNLISTED = "event.test_fan_unlisted"


def power_events():
    return [f"event.test_fan_power_{n}" for n in range(1, 7)]


def direction_events():
    return [f"event.test_fan_direction_{n}" for n in range(1, 7)]


def light_events(kind):
    return [f"event.test_fan_light_{kind}_{n}" for n in range(1, 7)]


def speed_event(n):
    return f"event.test_fan_speed_{n}"


def inputs(power, direction, *, light=True, light_variants=False):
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
    if light_variants:
        out["light_power_event"] = light_events("on")
        out["light_up_event"] = light_events("up")
        out["light_down_event"] = light_events("down")
        out["light_color_event"] = light_events("color")
        out["light_brightness_helper"] = LIGHT_HELPER
        out["light_level_helper"] = LEVEL_HELPER
        out["light_color_helper"] = COLOR_HELPER
    elif light:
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


async def run(text, bp_inputs, presses, *, initial_states=None):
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

        defaults = {
            STATE: "off",
            PERCENT: "50",
            PRESET: "3",
            DIRECTION: "forward",
            LIGHT_HELPER: "0",
            LEVEL_HELPER: "5",
            COLOR_HELPER: "1",
        }
        defaults.update(initial_states or {})
        for entity_id, state in defaults.items():
            if state is not None:
                hass.states.async_set(entity_id, state)

        event_entities = (
            power_events()
            + direction_events()
            + [speed_event(n) for n in range(1, 7)]
            + light_events("on")
            + light_events("up")
            + light_events("down")
            + light_events("color")
            + [LIGHT_EVENT, UNLISTED]
        )
        for entity_id in event_entities:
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
            final = {
                e: hass.states.get(e).state
                for e in (STATE, PERCENT, PRESET, DIRECTION, LIGHT_HELPER, LEVEL_HELPER, COLOR_HELPER)
                if hass.states.get(e) is not None
            }
            return calls, final
        finally:
            if unsub:
                unsub()
            await script.async_stop()
            await hass.async_stop()


UNTOUCHED = {
    STATE: "off",
    PERCENT: "50",
    PRESET: "3",
    DIRECTION: "forward",
    LIGHT_HELPER: "0",
    LEVEL_HELPER: "5",
    COLOR_HELPER: "1",
}


async def main():
    candidate = (ROOT / SOURCE).read_text()
    baseline_101 = subprocess.check_output(["git", "show", f"{BASELINE_101}:{SOURCE}"], cwd=ROOT, text=True)
    baseline_110 = subprocess.check_output(["git", "show", f"{BASELINE_110}:{SOURCE}"], cwd=ROOT, text=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 0. Power, direction, and light events accept several entities; speed stays single; trigger_variables don't clash.
    parsed = parse_yaml(candidate)
    bp_inputs = parsed["blueprint"]["input"]
    fan_inputs = bp_inputs["fan_events"]["input"]
    light_inputs = bp_inputs["light_sync"]["input"]
    for key in ("fan_power_event", "fan_direction_event"):
        assert fan_inputs[key]["selector"]["entity"]["multiple"] is True, key
        assert "default" not in fan_inputs[key], key  # still required
    for n in range(1, 7):
        assert fan_inputs[f"fan_speed_{n}_event"]["selector"]["entity"]["multiple"] is False
    for key in ("light_power_event", "light_up_event", "light_down_event", "light_color_event"):
        assert light_inputs[key]["selector"]["entity"]["multiple"] is True, key
        assert light_inputs[key]["default"] == [], key
    tv_keys = set(parsed.get("trigger_variables", {}))
    var_keys = set(parsed.get("variables", {}))
    assert not (tv_keys & var_keys), (tv_keys, var_keys)
    ok("inputs schema and non-overlapping trigger_variables / variables")

    multi = inputs(power_events(), direction_events())
    full_light = inputs(power_events(), direction_events(), light_variants=True)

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

    # 3. Speed N and single-string light_power match 1.0.1 and 1.1.0 baselines.
    single = inputs(power_events()[0], direction_events()[0])
    for n in range(1, 7):
        new_calls, new_final = await run(candidate, multi, [(speed_event(n), "single_press")])
        old_calls, old_final = await run(baseline_101, single, [(speed_event(n), "single_press")])
        assert new_calls == old_calls and new_final == old_final, (n, old_calls, new_calls)
        assert new_final[PRESET] == str(n) and new_final[STATE] == "on", new_final
    for baseline in (baseline_101, baseline_110):
        old_calls, old_final = await run(baseline, single, [(LIGHT_EVENT, "single_press")])
        new_calls, new_final = await run(candidate, multi, [(LIGHT_EVENT, "single_press")])
        assert new_calls == old_calls and new_final == old_final and new_final[LIGHT_HELPER] == "100"
    ok("speed N and single-string light_power match 1.0.1 and 1.1.0")

    # 4. Single-string fan_power_event / fan_direction_event still fire (1.0.1-style instance).
    for name, text in (("candidate", candidate), ("baseline_101", baseline_101), ("baseline_110", baseline_110)):
        calls, final = await run(text, single, [(power_events()[0], "single_press"), (direction_events()[0], "single_press")])
        assert final == {**UNTOUCHED, STATE: "on", DIRECTION: "reverse"}, (name, final)
    ok("single-string power/direction inputs still fire")

    # 5. List light_power_event: any of 6 per-speed events toggles brightness 0 <-> 100, never touches fan.
    for ev in light_events("on"):
        calls, final = await run(candidate, full_light, [(ev, "single_press")])
        assert calls == [("input_number.set_value", LIGHT_HELPER, {"value": 100})], (ev, calls)
        assert final == {**UNTOUCHED, LIGHT_HELPER: "100"}, (ev, final)
    calls, final = await run(
        candidate,
        full_light,
        [(light_events("on")[0], "single_press"), (light_events("on")[4], "single_press")],
    )
    assert final == UNTOUCHED and len(calls) == 2, (calls, final)
    ok("multi-event light_power_event toggles brightness without touching fan helpers")

    # 6. light_up / light_down clamp 1..light_levels (tracked both when light is off and on).
    for bright in ("0", "100"):
        calls, final = await run(
            candidate,
            full_light,
            [(light_events("up")[2], "single_press"), (light_events("up")[5], "single_press")],
            initial_states={LIGHT_HELPER: bright, LEVEL_HELPER: "14"},
        )
        assert [c[2]["value"] for c in calls] == [15, 15], calls
        assert final[LEVEL_HELPER] == "15"
        assert final[STATE] == "off" and final[PRESET] == "3" and final[DIRECTION] == "forward"

    calls, final = await run(
        candidate,
        full_light,
        [(light_events("down")[0], "single_press"), (light_events("down")[3], "single_press")],
        initial_states={LEVEL_HELPER: "2"},
    )
    assert [c[2]["value"] for c in calls] == [1, 1], calls
    assert final[LEVEL_HELPER] == "1"

    # Custom light_levels bound.
    calls, final = await run(
        candidate,
        {**full_light, "light_levels": 5},
        [(light_events("up")[1], "single_press")],
        initial_states={LEVEL_HELPER: "5"},
    )
    assert final[LEVEL_HELPER] == "5"
    ok("light_up / light_down clamp to 1..light_levels (light on or off, fan untouched)")

    # 7. light_color cycles 1 -> ... -> light_colors -> 1 (light on or off, fan untouched).
    for bright in ("0", "100"):
        calls, final = await run(
            candidate,
            full_light,
            [
                (light_events("color")[0], "single_press"),
                (light_events("color")[2], "single_press"),
                (light_events("color")[5], "single_press"),
            ],
            initial_states={LIGHT_HELPER: bright, COLOR_HELPER: "1"},
        )
        assert [c[2]["value"] for c in calls] == [2, 3, 1], calls
        assert final[COLOR_HELPER] == "1"
        assert final[STATE] == "off" and final[PERCENT] == "50"

    calls, final = await run(
        candidate,
        {**full_light, "light_colors": 4},
        [(light_events("color")[1], "single_press"), (light_events("color")[1], "single_press")],
        initial_states={COLOR_HELPER: "3"},
    )
    assert [c[2]["value"] for c in calls] == [4, 1], calls
    ok("light_color wraps 1..light_colors (light on or off, fan untouched)")

    # 8. Empty light inputs disable their triggers; unavailable/missing helpers are safe no-ops.
    no_light = inputs(power_events(), direction_events(), light=False)
    calls, final = await run(
        candidate,
        no_light,
        [
            (UNLISTED, "single_press"),
            (LIGHT_EVENT, "single_press"),
            (light_events("up")[0], "single_press"),
            (light_events("down")[0], "single_press"),
            (light_events("color")[0], "single_press"),
        ],
    )
    assert calls == [] and final == UNTOUCHED, (calls, final)
    calls, final = await run(candidate, no_light, [(power_events()[1], "single_press")])
    assert final[STATE] == "on"
    empty_lists = {
        **no_light,
        "light_power_event": [],
        "light_up_event": [],
        "light_down_event": [],
        "light_color_event": [],
        "light_brightness_helper": LIGHT_HELPER,
        "light_level_helper": LEVEL_HELPER,
        "light_color_helper": COLOR_HELPER,
    }
    calls, final = await run(
        candidate,
        empty_lists,
        [
            (LIGHT_EVENT, "single_press"),
            (light_events("up")[0], "single_press"),
            (light_events("down")[0], "single_press"),
            (light_events("color")[0], "single_press"),
        ],
    )
    assert calls == [] and final == UNTOUCHED, (calls, final)

    calls, final = await run(
        candidate,
        full_light,
        [(light_events("up")[0], "single_press"), (light_events("color")[0], "single_press")],
        initial_states={LEVEL_HELPER: "unavailable", COLOR_HELPER: "unknown"},
    )
    assert calls == [], calls
    ok("empty light inputs disabled; unavailable helpers safely ignored")

    # 9. Non-single_press events are ignored.
    calls, final = await run(
        candidate,
        full_light,
        [
            (power_events()[3], "double_press"),
            (direction_events()[3], "long_press"),
            (light_events("up")[0], "double_press"),
            (light_events("color")[0], "long_press"),
        ],
    )
    assert calls == [] and final == UNTOUCHED, (calls, final)
    ok("non-single_press events ignored")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
