"""Offline HA Script-runtime checks; run with Home Assistant 2026.12.1 installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/smart_night_light_runtime.py
Fixtures use generic entities. The baseline is read from Git, never downloaded.
"""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

from homeassistant import core, loader
from homeassistant.components.automation.config import PLATFORM_SCHEMA, AUTOMATION_BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.helpers import trigger as trigger_helper
from homeassistant.helpers import event as event_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_validate_trigger_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/smart_night_light/v1/smart_night_light.yaml"
BASELINE = "529f822"
LIGHT = "light.test_night_light"
MOTION = "binary_sensor.test_motion"
LUX = "sensor.test_illuminance"
COORDINATOR = "automation.test_flash"
TARGET = {"supported_color_modes": ["color_temp", "xy"],
          "min_color_temp_kelvin": 2000, "max_color_temp_kelvin": 6500,
          "color_mode": "color_temp", "brightness": 51, "color_temp_kelvin": 2200}


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {"id": "test_night_light", "alias": "Test night light",
                "use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


async def scenario(text, *, coordinated=True, trigger="motion", kind="motion", flash="running",
                   age=10, initial="off", mixed=True, change=None, finish=True,
                   safety=60, concurrent=False, dark=False, delay_on=0, on_time=1,
                   finish_delay=0.05):
    # Actual HA scheduling is used, including timeout callbacks. Clock offsets place
    # short tests near window boundaries without shortening the production constants.
    real_now = datetime.now(timezone.utc)
    anchor = real_now.replace(hour=10, minute=0, second=0, microsecond=0)
    if kind in ("handover", "ao_end"):
        anchor = anchor.replace(hour=11 if kind == "handover" else 12,
                                minute=59, second=59, microsecond=400000)
    elif kind == "always_on":
        anchor = anchor.replace(hour=12)
    offset = anchor - real_now

    def utcnow():
        return datetime.now(timezone.utc) + offset

    def now(time_zone=None):
        return utcnow().astimezone(time_zone or timezone.utc)

    with tempfile.TemporaryDirectory(prefix="night-light-runtime-") as config, \
            patch.object(dt_util, "utcnow", utcnow), patch.object(dt_util, "now", now), \
            patch("time.time", lambda: utcnow().timestamp()), \
            patch.object(event_helper, "time_tracker_timestamp", lambda: utcnow().timestamp()), \
            patch.object(event_helper, "time_tracker_utcnow", utcnow):
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)
        calls = []
        delayed_tasks = []

        @core.callback
        def service(call):
            calls.append((call.service, dict(call.data)))
            if call.service == "turn_off":
                hass.states.async_set(LIGHT, "off", TARGET)
            else:
                attributes = {**TARGET, "brightness": round(float(call.data["brightness_pct"]) * 2.55),
                              "color_temp_kelvin": int(call.data["color_temp_kelvin"])}
                if mixed and len(calls) == 1:
                    attributes["brightness"] = 254
                if delay_on and len(calls) == 1:
                    async def delayed_on(attrs=attributes):
                        await asyncio.sleep(delay_on)
                        hass.states.async_set(LIGHT, "on", attrs)
                    delayed_tasks.append(asyncio.create_task(delayed_on()))
                else:
                    hass.states.async_set(LIGHT, "on", attributes)

        for name in ("turn_on", "turn_off"):
            hass.services.async_register("light", name, service)
        initial_attributes = {**TARGET, "brightness": 76} if trigger == "window_end" else TARGET
        hass.states.async_set(LIGHT, initial, initial_attributes)
        hass.states.async_set(MOTION, "on" if dark else "off")
        hass.states.async_set(LUX, "0")
        if flash != "missing":
            stamp = "invalid" if flash == "malformed" else utcnow() - timedelta(seconds=age)
            hass.states.async_set(COORDINATOR, "unavailable" if flash == "unavailable" else "on",
                                  {"current": 1 if flash in ("running", "unavailable") else 0,
                                   "last_triggered": stamp})
        inputs = {"light_entity": LIGHT, "motion_sensor": MOTION, "illuminance_sensor": LUX,
                  "brightness_pct": 20, "color_temp_kelvin": 2200,
                  "on_time": {"seconds": on_time}, "cooldown": {"seconds": 0},
                  "safety_timeout": {"seconds": safety}}
        if coordinated:
            inputs["coordinate_with_automation"] = COORDINATOR
        if kind != "motion":
            inputs.update(always_on_enabled=True, always_on_start="12:00:00",
                          always_on_end="13:00:00", always_on_brightness_pct=30)
        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["actions"])
        await async_validate_trigger_config(hass, valid["triggers"])
        variables = valid["trigger_variables"].async_render(hass, {"trigger": {"id": trigger}}, limited=True)
        variables = valid["variables"].async_render(hass, variables)
        if dark:
            # Test branch behavior after the separately validated dark trigger and
            # existing 30-second guard, without waiting 30 seconds per baseline run.
            variables["light_off_30s"] = True
        script = Script(hass, valid["actions"], "test_night_light", "automation",
                        script_mode=valid["mode"], max_exceeded=valid["max_exceeded"])

        async def mutate():
            first_step = delay_on + 0.05 if (delay_on and delay_on < 5 and change in ("off", "manual")) else 0.05
            await asyncio.sleep(first_step)
            if change == "off":
                hass.states.async_set(LIGHT, "off", TARGET)
            elif change == "manual":
                hass.states.async_set(LIGHT, "on", {**TARGET, "brightness": 26, "color_temp_kelvin": 3521},
                                      context=core.Context(user_id="test-user"))
            elif change == "unavailable":
                hass.states.async_set(COORDINATOR, "unavailable", {"current": 0, "last_triggered": utcnow()})
            elif change == "remove":
                hass.states.async_remove(COORDINATOR)
            if dark:
                hass.states.async_set(MOTION, "off")
            if concurrent:
                await script.async_run(variables, core.Context())
            if finish and flash == "running":
                extra_wait = delay_on + 0.05 if (delay_on and delay_on < 5 and change not in ("off", "manual")) else 0
                await asyncio.sleep(max(finish_delay, extra_wait))
                hass.states.async_set(COORDINATOR, "on", {"current": 0, "last_triggered": utcnow()})

        mutation = asyncio.create_task(mutate())
        started = hass.loop.time()
        try:
            await asyncio.wait_for(script.async_run(variables, core.Context()), timeout=35)
            elapsed = hass.loop.time() - started
            if coordinated and not finish and change is None:
                if kind in ("handover", "ao_end"):
                    assert elapsed < 1.5, ("window boundary was delayed", elapsed)
                elif safety == 10:
                    assert 9.5 < elapsed < 11, ("safety deadline was delayed", elapsed)
                elif kind == "always_on" and delay_on >= 5:
                    assert 4.5 < elapsed < 6.5, ("startup wait timeout", elapsed)
                else:
                    assert 29.5 < elapsed < 31.5, ("coordination timeout", elapsed)
            await mutation
            return calls, hass.states.get(LIGHT).state, elapsed
        finally:
            if not mutation.done():
                mutation.cancel()
            for task in delayed_tasks:
                if not task.done():
                    task.cancel()
            if delayed_tasks:
                await asyncio.gather(*delayed_tasks, return_exceptions=True)
            await script.async_stop()
            await hass.async_stop()


def services(result):
    return [name for name, _ in result[0]]


async def main():
    candidate = (ROOT / SOURCE).read_text()
    baseline = subprocess.check_output(["git", "show", f"{BASELINE}:{SOURCE}"], cwd=ROOT, text=True)
    count = 0

    async def check(name, expected, **kwargs):
        nonlocal count
        result = await scenario(candidate, **kwargs)
        assert services(result) == expected, (name, result)
        count += 1
        print("PASS", name, services(result), flush=True)
        return result

    for name, kw in [
        ("motion", {}), ("dark", {"trigger": "dark", "dark": True}),
        ("recovery", {"trigger": "reloaded", "initial": "on"}),
        ("always_on", {"kind": "always_on", "trigger": "window_start"}),
        ("window_end", {"kind": "handover", "trigger": "window_end", "initial": "on"}),
        ("handover", {"kind": "handover"}),
    ]:
        kw.update(coordinated=False, mixed=False)
        old = await scenario(baseline, **kw)
        new = await scenario(candidate, **kw)
        assert old[:2] == new[:2], (name, old, new)
        count += 1
        print("PASS empty-input equivalence", name, services(new), flush=True)

    await check("overlap correction", ["turn_on", "turn_on", "turn_off"])
    await check("recent 10s", ["turn_on", "turn_on", "turn_off"], flash="recent")
    for name, kw in [("old 20s", {"flash": "recent", "age": 20}),
                     ("future", {"flash": "recent", "age": -10}),
                     ("malformed", {"flash": "malformed"}),
                     ("missing", {"flash": "missing"}),
                     ("unavailable stale attrs", {"flash": "unavailable"})]:
        await check(name, ["turn_on"], **kw)
    await check("manual without flash", ["turn_on"], flash="missing", mixed=False, change="manual")
    await check("off during wait", ["turn_on"], change="off")
    result = await check("availability lost", ["turn_on"], change="unavailable", finish=False)
    assert result[2] < 2.5, ("availability lost waited too long", result[2])
    result = await check("entity removed", ["turn_on"], change="remove", finish=False)
    assert result[2] < 2.5, ("entity removed waited too long", result[2])
    await check("already at target", ["turn_on", "turn_off"], mixed=False)
    result = await check("always-on target", ["turn_on", "turn_on"], kind="always_on")
    assert result[0][-1][1]["brightness_pct"] == 30
    result = await check("always-on delayed on correction", ["turn_on", "turn_on"], kind="always_on", delay_on=0.1)
    assert result[0][-1][1]["brightness_pct"] == 30 and result[1] == "on" and result[2] < 2.0, result
    result = await check("always-on delayed on off-during-wait", ["turn_on"], kind="always_on", delay_on=0.1, change="off")
    assert result[1] == "off" and result[2] < 2.0, result
    result = await check("always-on startup wait timeout", ["turn_on"], kind="always_on", delay_on=10.0, finish=False)
    assert result[1] == "off" and 4.5 < result[2] < 6.5, result
    result = await check("always-on availability lost during startup", ["turn_on"], kind="always_on", delay_on=10.0, change="unavailable", finish=False)
    assert result[2] < 1.0, ("always-on availability lost waited too long", result[2])
    result = await check("always-on entity removed during startup", ["turn_on"], kind="always_on", delay_on=10.0, change="remove", finish=False)
    assert result[2] < 1.0, ("always-on entity removed waited too long", result[2])
    await check("always-on delayed on window end preserves mixed", ["turn_on"], kind="ao_end", delay_on=0.1, finish=False)
    await check("always-on delayed on window end cleanup", ["turn_on", "turn_off"], kind="ao_end", delay_on=0.1, mixed=False, finish=False)
    await check("always-on window end caps startup wait", ["turn_on"], kind="ao_end", delay_on=2.0, mixed=False, finish=False)
    result = await check("short on_time turns off after coordination", ["turn_on", "turn_on", "turn_off"], on_time=0.2, finish_delay=0.5)
    assert 0.45 <= result[2] < 2.0, ("short on_time timing unexpected", result[2])
    await check("accepted manual overwrite", ["turn_on", "turn_on", "turn_off"], change="manual")
    await check("single mode drops second trigger", ["turn_on", "turn_on", "turn_off"], concurrent=True)
    await check("window start deadline", ["turn_on", "turn_on"], kind="handover", mixed=False, finish=False)
    await check("window start skips stale correction", ["turn_on"], kind="handover", finish=False)
    await check("window end cleanup", ["turn_on", "turn_off"], kind="ao_end", mixed=False, finish=False)
    await check("window end preserves mixed level", ["turn_on"], kind="ao_end", finish=False)
    await check("safety deadline", ["turn_on", "turn_off"], safety=10, mixed=False, finish=False)
    await check("30s timeout no correction", ["turn_on"], finish=False)
    print(f"PASS {count} scenarios on HA runtime", flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    asyncio.run(main())
