"""Offline HA Script-runtime checks for group_set_state; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/group_set_state_runtime.py
Fixtures use generic placeholder entities.
"""

import asyncio
from pathlib import Path
import tempfile

from homeassistant import core, loader
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.homeassistant.services import _async_handle_turn_service
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/script/group_set_state/v1/group_set_state.yaml"


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    blueprint.validate()
    instance = {"use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    substituted = bound.async_substitute()
    substituted.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(substituted)


async def run(text, inputs, *, states=None, forward_domains=False):
    with tempfile.TemporaryDirectory(prefix="group-set-state-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)

        ha_calls = []
        domain_calls = []

        @core.callback
        def record_ha(call):
            ha_calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        @core.callback
        def record_domain(call):
            domain_calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        if forward_domains:
            hass.services.async_register("homeassistant", "turn_on", _async_handle_turn_service)
            hass.services.async_register("homeassistant", "turn_off", _async_handle_turn_service)
            for dom in ("light", "fan", "switch", "input_boolean"):
                hass.services.async_register(dom, "turn_on", record_domain)
                hass.services.async_register(dom, "turn_off", record_domain)
        else:
            hass.services.async_register("homeassistant", "turn_on", record_ha)
            hass.services.async_register("homeassistant", "turn_off", record_ha)

        for entity_id, state in (states or {}).items():
            hass.states.async_set(entity_id, state)

        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(
            hass,
            valid["sequence"],
            "test_group_set_state",
            "script",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )
        try:
            await asyncio.wait_for(script.async_run({}, core.Context()), timeout=15)
            return ha_calls, domain_calls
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

    lights_16 = [f"light.room_{i}" for i in range(1, 17)]
    mixed_states = {
        **{f"light.room_{i}": "on" for i in range(1, 7)},
        **{f"light.room_{i}": "off" for i in range(7, 13)},
        "light.room_13": "unavailable",
        "light.room_14": "unknown",
        "light.room_15": "off",
        "light.room_16": "on",
    }

    # 1. only_opposite=false targets exact input list (all 16 even if off/unavailable/unknown).
    ha_calls, _ = await run(
        text,
        {"entities": lights_16, "target_state": "off", "only_opposite": False},
        states=mixed_states,
    )
    assert ha_calls == [("homeassistant.turn_off", {"entity_id": lights_16})], ha_calls

    ha_calls, _ = await run(
        text,
        {"entities": lights_16, "target_state": "on"},  # default only_opposite=false
        states=mixed_states,
    )
    assert ha_calls == [("homeassistant.turn_on", {"entity_id": lights_16})], ha_calls
    ok("only_opposite=false (explicit and default) targets exact input list")

    # 1b. Verify real HA homeassistant.turn_off forwarding delivers all 16 to light.turn_off.
    _, domain_calls = await run(
        text,
        {"entities": lights_16, "target_state": "off", "only_opposite": False},
        states=mixed_states,
        forward_domains=True,
    )
    assert len(domain_calls) == 1 and domain_calls[0][0] == "light.turn_off", domain_calls
    assert set(domain_calls[0][1]["entity_id"]) == set(lights_16), domain_calls
    ok("homeassistant.turn_off forwards all 16 entities to light.turn_off")

    # 2. only_opposite=true targets only entities in opposite state (skips already-at-target, unavailable, unknown).
    fans = ["fan.room_1", "fan.room_2", "fan.room_3", "fan.room_4"]
    fan_states = {
        "fan.room_1": "on",
        "fan.room_2": "off",
        "fan.room_3": "unavailable",
        "fan.room_4": "unknown",
    }
    ha_calls, _ = await run(
        text,
        {"entities": fans, "target_state": "off", "only_opposite": True},
        states=fan_states,
    )
    assert ha_calls == [("homeassistant.turn_off", {"entity_id": ["fan.room_1"]})], ha_calls

    ha_calls, _ = await run(
        text,
        {"entities": fans, "target_state": "on", "only_opposite": True},
        states=fan_states,
    )
    assert ha_calls == [("homeassistant.turn_on", {"entity_id": ["fan.room_2"]})], ha_calls
    ok("only_opposite=true selects only opposite state and skips unavailable/unknown")

    # 3. only_opposite=true with no opposite entities -> no service call.
    no_op_states = {
        "fan.room_1": "off",
        "fan.room_2": "off",
        "fan.room_3": "unavailable",
        "fan.room_4": "unknown",
    }
    ha_calls, _ = await run(
        text,
        {"entities": fans, "target_state": "off", "only_opposite": True},
        states=no_op_states,
    )
    assert ha_calls == [], ha_calls
    ok("only_opposite=true with none matching makes no service call")

    # 4. Mixed domains (light, fan, switch, input_boolean) forward per domain.
    mixed_entities = [
        "light.hallway",
        "fan.office_ceiling_fan",
        "switch.porch",
        "input_boolean.guest_mode",
    ]
    mixed_dom_states = {
        "light.hallway": "on",
        "fan.office_ceiling_fan": "off",
        "switch.porch": "on",
        "input_boolean.guest_mode": "unknown",
    }
    ha_calls, _ = await run(
        text,
        {"entities": mixed_entities, "target_state": "off", "only_opposite": True},
        states=mixed_dom_states,
    )
    assert ha_calls == [
        ("homeassistant.turn_off", {"entity_id": ["light.hallway", "switch.porch"]})
    ], ha_calls

    _, domain_calls = await run(
        text,
        {"entities": mixed_entities, "target_state": "off", "only_opposite": False},
        states=mixed_dom_states,
        forward_domains=True,
    )
    assert sorted(svc for svc, _ in domain_calls) == [
        "fan.turn_off",
        "input_boolean.turn_off",
        "light.turn_off",
        "switch.turn_off",
    ], domain_calls
    ok("mixed domains work with and without only_opposite")

    # 5. Empty entities list -> clean no-op.
    ha_calls, _ = await run(
        text,
        {"entities": [], "target_state": "off", "only_opposite": False},
    )
    assert ha_calls == [], ha_calls
    ok("empty entities list makes no service call")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
