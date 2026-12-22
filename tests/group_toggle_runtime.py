"""Offline HA Script-runtime checks for group_toggle; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/group_toggle_runtime.py
Fixtures use generic placeholder entities.
"""

import asyncio
from pathlib import Path
import tempfile

from homeassistant import core, loader
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/script/group_toggle/v1/group_toggle.yaml"


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    blueprint.validate()
    instance = {"use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    substituted = bound.async_substitute()
    substituted.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(substituted)


async def run(text, inputs, *, states=None):
    with tempfile.TemporaryDirectory(prefix="group-toggle-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)

        calls = []

        @core.callback
        def record(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        hass.services.async_register("light", "turn_on", record)
        hass.services.async_register("light", "turn_off", record)

        for entity_id, state in (states or {}).items():
            hass.states.async_set(entity_id, state)

        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(
            hass,
            valid["sequence"],
            "test_group_toggle",
            "script",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )
        try:
            await asyncio.wait_for(script.async_run({}, core.Context()), timeout=15)
            return calls
        finally:
            await script.async_stop()
            await hass.async_stop()


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    lights = ["light.zone_1", "light.zone_2", "light.zone_3"]

    # 1. All off with brightness_pct and color_temp_kelvin -> turn_on all with both fields.
    calls = await run(
        text,
        {"lights": lights, "brightness_pct": 30, "color_temp_kelvin": 2200},
        states={e: "off" for e in lights},
    )
    assert calls == [
        ("light.turn_on", {"entity_id": lights, "brightness_pct": 30, "color_temp_kelvin": 2200})
    ], calls
    ok("all off -> turn_on with brightness_pct and color_temp_kelvin")

    # 2. All off with (0, 0) / defaults -> turn_on all with NO extra data keys.
    for extra in ({}, {"brightness_pct": 0, "color_temp_kelvin": 0}):
        calls = await run(
            text,
            {"lights": lights, **extra},
            states={e: "off" for e in lights},
        )
        assert calls == [("light.turn_on", {"entity_id": lights})], (extra, calls)
    ok("all off with (0, 0) / defaults -> turn_on without brightness/kelvin")

    # 3. Only one non-zero option -> only that key is sent.
    calls = await run(
        text,
        {"lights": lights, "brightness_pct": 50, "color_temp_kelvin": 0},
        states={e: "off" for e in lights},
    )
    assert calls == [("light.turn_on", {"entity_id": lights, "brightness_pct": 50})], calls

    calls = await run(
        text,
        {"lights": lights, "brightness_pct": 0, "color_temp_kelvin": 2700},
        states={e: "off" for e in lights},
    )
    assert calls == [("light.turn_on", {"entity_id": lights, "color_temp_kelvin": 2700})], calls
    ok("single non-zero option sends only that field")

    # 4. Any light on (including mixed off / unavailable / unknown) -> turn_off ALL lights.
    calls = await run(
        text,
        {"lights": lights, "brightness_pct": 30, "color_temp_kelvin": 2200},
        states={"light.zone_1": "off", "light.zone_2": "on", "light.zone_3": "unavailable"},
    )
    assert calls == [("light.turn_off", {"entity_id": lights})], calls

    calls = await run(
        text,
        {"lights": lights},
        states={e: "on" for e in lights},
    )
    assert calls == [("light.turn_off", {"entity_id": lights})], calls
    ok("any on or all on -> turn_off all lights")

    # 5. None on with off/unavailable/unknown mix -> turn_on all lights.
    calls = await run(
        text,
        {"lights": lights},
        states={"light.zone_1": "off", "light.zone_2": "unavailable", "light.zone_3": "unknown"},
    )
    assert calls == [("light.turn_on", {"entity_id": lights})], calls
    ok("none on (off/unavailable/unknown mix) -> turn_on all lights")

    # 6. Empty lights list -> clean no-op.
    calls = await run(text, {"lights": []})
    assert calls == [], calls
    ok("empty lights list makes no service call")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
