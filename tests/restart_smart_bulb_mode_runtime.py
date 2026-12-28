"""Offline HA Script-runtime checks for restart_smart_bulb_mode; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/restart_smart_bulb_mode_runtime.py
Fixtures use generic placeholder labels; no real entity IDs appear.
"""

import asyncio
from pathlib import Path
import re
import tempfile
import time

from homeassistant import config_entries as ce, core, loader
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/script/restart_smart_bulb_mode/v1/restart_smart_bulb_mode.yaml"

VZW31_OPTS = ["Disable", "Enable"]
ZEN71_OPTS = [
    "Local control disabled",
    "Local and Z-Wave control enabled",
    "Local and Z-Wave control disabled",
]
ZEN71_SBM = "Local and Z-Wave control disabled"
ZEN71_OUT = "Local and Z-Wave control enabled"


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    blueprint.validate()
    instance = {"use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    substituted = bound.async_substitute()
    substituted.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(substituted)


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


class World:
    """Fake devices: service mocks apply state changes unless the entity is dead."""

    def __init__(self, hass):
        self.hass = hass
        self.calls = []
        self.dead = set()

    def set(self, entity_id, state, attrs=None):
        old = self.hass.states.get(entity_id)
        self.hass.states.async_set(entity_id, state, attrs or (dict(old.attributes) if old else {}))

    def register(self):
        @core.callback
        def record(call):
            self.calls.append((f"{call.domain}.{call.service}", dict(call.data)))
            self._apply(call)

        for domain, service in [
            ("homeassistant", "turn_on"),
            ("homeassistant", "turn_off"),
            ("light", "turn_off"),
            ("select", "select_option"),
            ("input_text", "set_value"),
        ]:
            self.hass.services.async_register(domain, service, record)

    def _apply(self, call):
        data = call.data
        if call.domain == "homeassistant" and call.service in ("turn_on", "turn_off"):
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead:
                    self.set(eid, "on" if call.service == "turn_on" else "off")
        elif call.domain == "light" and call.service == "turn_off":
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead:
                    self.set(eid, "off")
        elif call.domain == "select" and call.service == "select_option":
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead:
                    self.set(eid, data.get("option"))
        elif call.domain == "input_text" and call.service == "set_value":
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead:
                    self.set(eid, data.get("value"))


async def run(text, inputs, setup, timeout=30):
    with tempfile.TemporaryDirectory(prefix="restart-sbm-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        # Bare test hass has no config entries; the device registry needs one.
        hass.config_entries = ce.ConfigEntries(hass, {})
        hass.config_entries._entries["test_entry"] = ce.ConfigEntry(
            data={},
            discovery_keys={},
            domain="test",
            entry_id="test_entry",
            minor_version=1,
            options={},
            source="test",
            subentries_data=None,
            title="Test",
            unique_id=None,
            version=1,
        )
        # Bare test hass never starts, so load the registries by hand.
        await dr.async_get(hass).async_load()
        await er.async_get(hass).async_load()
        world = World(hass)
        world.register()
        await setup(hass, world)
        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(
            hass,
            valid["sequence"],
            "test_restart_smart_bulb_mode",
            "script",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )
        try:
            result = await asyncio.wait_for(
                script.async_run({}, core.Context()), timeout=timeout
            )
            return world, result.service_response if result is not None else None
        finally:
            await script.async_stop()
            await hass.async_stop()


def register_vzw31(hass, tag, with_dimmer=True, dimmer_state="On/Off mode"):
    """Wire a fake VZW31 device (mode select + dimmer select) into the registries."""
    dev_reg = dr.async_get(hass)
    device = dev_reg.async_get_or_create(
        config_entry_id="test_entry",
        connections={(dr.CONNECTION_NETWORK_MAC, f"12:34:56:AB:CD:{tag}")},
    )
    ent_reg = er.async_get(hass)
    ent_reg.async_get_or_create(
        "select", "test", f"{tag}_mode",
        suggested_object_id=f"{tag}_smart_bulb_mode", device_id=device.id,
    )
    ent_reg.async_get_or_create(
        "select", "test", f"{tag}_dimmer",
        suggested_object_id=f"{tag}_dimmer_mode", device_id=device.id,
    )
    mode_id = f"select.{tag}_smart_bulb_mode"
    dimmer_id = f"select.{tag}_dimmer_mode"
    hass.states.async_set(mode_id, "Enable", {"options": VZW31_OPTS})
    if with_dimmer:
        hass.states.async_set(dimmer_id, dimmer_state, {"options": ["Dimmer mode", "On/Off mode"]})
    return mode_id, dimmer_id


def switches_input(entries):
    return [
        {"switch": sw, "mode_select": ms, "bulbs": bulbs}
        for sw, ms, bulbs in entries
    ]


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 1. Pre happy path: VZW31 (bulbs on+off, switch off) + ZEN71 (bulbs off).
    async def setup1(hass, world):
        register_vzw31(hass, "aa00bb")
        hass.states.async_set("select.aa00bb_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa00bb_dimmer", "off")
        hass.states.async_set("light.aa00bb_bulb_1", "on")
        hass.states.async_set("light.aa00bb_bulb_2", "off")
        hass.states.async_set(
            "select.cc00dd_smart_switch_mode", ZEN71_SBM, {"options": ZEN71_OPTS}
        )
        hass.states.async_set("switch.cc00dd_relay", "on")
        hass.states.async_set("light.cc00dd_bulb_1", "off")
        hass.states.async_set("input_text.test_mask", "")

    inputs1 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.aa00bb_dimmer", "select.aa00bb_smart_bulb_mode",
             ["light.aa00bb_bulb_1", "light.aa00bb_bulb_2"]),
            ("switch.cc00dd_relay", "select.cc00dd_smart_switch_mode",
             ["light.cc00dd_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    started = time.monotonic()
    world, response = await run(text, inputs1, setup1)
    elapsed = time.monotonic() - started
    assert response is not None, "no response"
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    mask = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;10,0", mask), mask
    assert len(mask) <= 255, mask
    assert world.hass.states.get("select.aa00bb_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.aa00bb_dimmer").state == "on"
    assert world.hass.states.get("select.cc00dd_smart_switch_mode").state == ZEN71_OUT
    assert world.hass.states.get("switch.cc00dd_relay").state == "off"
    # No dimmer_mode write and no config-parameter write anywhere.
    for name, data in world.calls:
        assert name != "zwave_js.set_config_parameter", world.calls
        if name == "select.select_option":
            assert "dimmer" not in str(as_list(data.get("entity_id"))), data
    print(f"   pre happy path took {elapsed:.1f}s", flush=True)
    ok("pre happy path parks switches, writes mask, ok:true")

    # 2. Pre with a VZW31 whose dimmer is not On/Off mode: untouched, failed.
    async def setup2(hass, world):
        register_vzw31(hass, "ee00ff", dimmer_state="Dimmer mode")
        hass.states.async_set("light.ee00ff_dimmer", "on")
        hass.states.async_set("light.ee00ff_bulb_1", "on")
        hass.states.async_set("input_text.test_mask", "")

    inputs2 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.ee00ff_dimmer", "select.ee00ff_smart_bulb_mode", ["light.ee00ff_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs2, setup2)
    assert response["ok"] is False, response
    assert response["ok"] is False and isinstance(response["ok"], bool), response
    assert response["failed"] == ["light.ee00ff_dimmer"], response
    assert world.hass.states.get("select.ee00ff_smart_bulb_mode").state == "Enable"
    ok("pre dimmer check fails the switch and leaves it in SBM")

    # 3. Pre with an unknown model select: untouched, failed.
    async def setup3(hass, world):
        hass.states.async_set("select.gg00hh_mode", "On", {"options": ["On", "Off"]})
        hass.states.async_set("light.gg00hh_dimmer", "off")
        hass.states.async_set("input_text.test_mask", "")

    inputs3 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.gg00hh_dimmer", "select.gg00hh_mode", []),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs3, setup3)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.gg00hh_dimmer"], response
    assert world.hass.states.get("select.gg00hh_mode").state == "On"
    assert world.hass.states.get("light.gg00hh_dimmer").state == "off"
    ok("pre unknown model fails the switch and touches nothing")

    # 4. Post happy path: switches out of SBM go back, bit-0 bulbs turn off.
    async def setup4(hass, world):
        register_vzw31(hass, "ii00jj")
        hass.states.async_set("select.ii00jj_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ii00jj_dimmer", "on")
        hass.states.async_set("light.ii00jj_bulb_1", "on")
        hass.states.async_set("light.ii00jj_bulb_2", "on")
        hass.states.async_set(
            "select.kk00ll_smart_switch_mode", ZEN71_OUT, {"options": ZEN71_OPTS}
        )
        hass.states.async_set("switch.kk00ll_relay", "off")
        hass.states.async_set("light.kk00ll_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};01,0")

    inputs4 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ii00jj_dimmer", "select.ii00jj_smart_bulb_mode",
             ["light.ii00jj_bulb_1", "light.ii00jj_bulb_2"]),
            ("switch.kk00ll_relay", "select.kk00ll_smart_switch_mode",
             ["light.kk00ll_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs4, setup4)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.ii00jj_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("select.kk00ll_smart_switch_mode").state == ZEN71_SBM
    # Bit-0 bulbs off (ii bulb_1 was on -> off; kk bulb_1 was on -> off),
    # bit-1 bulb (ii bulb_2) stays on.
    assert world.hass.states.get("light.ii00jj_bulb_1").state == "off"
    assert world.hass.states.get("light.kk00ll_bulb_1").state == "off"
    assert world.hass.states.get("light.ii00jj_bulb_2").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post happy path restores SBM, parks bit-0 bulbs, clears helper")

    # 5. Post no-op: everything already in SBM, helper untouched, no calls.
    async def setup5(hass, world):
        register_vzw31(hass, "mm00nn")
        hass.states.async_set("light.mm00nn_bulb_1", "on")
        hass.states.async_set("input_text.test_mask", "stale-but-ignored")

    inputs5 = {
        "phase": "post",
        "switches": switches_input([
            ("light.mm00nn_dimmer", "select.mm00nn_smart_bulb_mode", ["light.mm00nn_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs5, setup5)
    assert response == {"ok": True, "failed": []}, response
    assert response["ok"] is True, response
    assert world.calls == [], world.calls
    assert world.hass.states.get("input_text.test_mask").state == "stale-but-ignored"
    ok("post no-op changes nothing and reports ok")

    # 6. Post with an invalid mask and work to do: switches restored,
    # bulbs untouched, helper cleared, ok:false with mask_invalid.
    async def setup6(hass, world):
        register_vzw31(hass, "oo00pp")
        hass.states.async_set("select.oo00pp_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.oo00pp_dimmer", "off")
        hass.states.async_set("light.oo00pp_bulb_1", "on")
        hass.states.async_set("input_text.test_mask", "garbage")

    inputs6 = {
        "phase": "post",
        "switches": switches_input([
            ("light.oo00pp_dimmer", "select.oo00pp_smart_bulb_mode", ["light.oo00pp_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs6, setup6)
    assert response["ok"] is False, response
    assert response["failed"] == ["mask_invalid"], response
    assert world.hass.states.get("select.oo00pp_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.oo00pp_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post invalid mask restores switches, leaves bulbs, flags mask_invalid")

    # 7. Post with a stale mask (>24 h): same as invalid.
    async def setup7(hass, world):
        register_vzw31(hass, "qq00rr")
        hass.states.async_set("select.qq00rr_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.qq00rr_dimmer", "on")
        hass.states.async_set("light.qq00rr_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) - 90000};0")

    inputs7 = {
        "phase": "post",
        "switches": switches_input([
            ("light.qq00rr_dimmer", "select.qq00rr_smart_bulb_mode", ["light.qq00rr_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs7, setup7)
    assert response["ok"] is False, response
    assert response["failed"] == ["mask_invalid"], response
    assert world.hass.states.get("select.qq00rr_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.qq00rr_bulb_1").state == "on"
    ok("post stale mask is rejected like an invalid one")

    # 8. Pre with a mask that would not fit 255 chars: fail clearly, touch nothing.
    bulk_entries = []
    for i in range(25):
        bulk_bulbs = [f"light.bulk{i:02d}_bulb{j}" for j in range(10)]
        bulk_entries.append(
            (f"light.bulk{i:02d}_dimmer", f"select.bulk{i:02d}_mode", bulk_bulbs)
        )

    async def setup8(hass, world):
        for i, (_sw, ms, bulbs) in enumerate(bulk_entries):
            for j, bulb in enumerate(bulbs):
                hass.states.async_set(bulb, "on" if (i + j) % 2 else "off")
            hass.states.async_set(ms, ZEN71_SBM, {"options": ZEN71_OPTS})
        hass.states.async_set("input_text.test_mask", "")

    inputs8 = {
        "phase": "pre",
        "switches": switches_input(bulk_entries),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs8, setup8)
    assert response["ok"] is False, response
    assert response["failed"] == ["mask_too_long"], response
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(n == "select.select_option" for n, _ in world.calls), world.calls
    ok("pre oversized mask fails clearly without touching switches")

    # 9. Post with a dead bit-0 bulb: switch still restored, bulb failed.
    async def setup9(hass, world):
        register_vzw31(hass, "ss00tt")
        hass.states.async_set("select.ss00tt_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ss00tt_dimmer", "off")
        hass.states.async_set("light.ss00tt_bulb_1", "on")
        world.dead.add("light.ss00tt_bulb_1")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs9 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ss00tt_dimmer", "select.ss00tt_smart_bulb_mode", ["light.ss00tt_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 0,
    }
    world, response = await run(text, inputs9, setup9)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.ss00tt_bulb_1"], response
    assert world.hass.states.get("select.ss00tt_smart_bulb_mode").state == "Enable"
    ok("post dead bulb fails the bulb but still restores the switch")

    print(f"DONE {count} checks", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
