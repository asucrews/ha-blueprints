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
from homeassistant.exceptions import HomeAssistantError
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er, label_registry as lr
from homeassistant.helpers import template as tpl
from homeassistant.helpers import trigger as trigger_helper
from homeassistant.helpers import script as script_helper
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
    """Fake devices: service mocks apply state changes.

    Entities in `dead` never change (stuck device). Commands to an
    `unavailable` entity do nothing, like a real unreachable device.
    """

    def __init__(self, hass):
        self.hass = hass
        self.calls = []
        self.call_times = []
        self.dead = set()
        self.slow = {}
        self.raising = set()
        self.scheduled = []
        self.script_steps = 0

    def set(self, entity_id, state, attrs=None, context=None):
        old = self.hass.states.get(entity_id)
        self.hass.states.async_set(
            entity_id, state, attrs or (dict(old.attributes) if old else {}),
            context=context,
        )

    def after(self, delay, entity_id, state, attrs=None, context=None):
        """Flip an entity to a state after a delay (late boot, stale restore)."""

        async def _flip():
            await asyncio.sleep(delay)
            self.set(entity_id, state, attrs, context=context)

        self.scheduled.append(asyncio.ensure_future(_flip()))

    def available(self, entity_id):
        st = self.hass.states.get(entity_id)
        return st is not None and st.state != "unavailable"

    def register(self):
        async def record(call):
            self.calls.append((f"{call.domain}.{call.service}", dict(call.data)))
            self.call_times.append((time.monotonic(), f"{call.domain}.{call.service}"))
            for eid in as_list(call.data.get("entity_id")):
                if eid in self.slow:
                    await asyncio.sleep(self.slow[eid])
            # Like HA's gather(return_exceptions=True): every entity gets its
            # command, then the first failure is raised to the caller.
            self._apply(call, skip=self.raising)
            if any(e in self.raising for e in as_list(call.data.get("entity_id"))):
                raise HomeAssistantError("Failed to send request: device did not respond")

        async def record_noop(call):
            # light.turn_on is record-only: the command goes out (and fires
            # call_service for the event capture), while the members' state
            # updates arrive as separate ZHA reports.
            self.calls.append((f"{call.domain}.{call.service}", dict(call.data)))
            self.call_times.append((time.monotonic(), f"{call.domain}.{call.service}"))
            if any(e in self.raising for e in as_list(call.data.get("entity_id"))):
                raise HomeAssistantError("Failed to send request: device did not respond")

        for domain, service in [
            ("homeassistant", "turn_on"),
            ("homeassistant", "turn_off"),
            ("light", "turn_off"),
            ("select", "select_option"),
            ("input_text", "set_value"),
        ]:
            self.hass.services.async_register(domain, service, record)
        self.hass.services.async_register("light", "turn_on", record_noop)
        self.hass.services.async_register("light", "toggle", record_noop)
        self.hass.services.async_register("homeassistant", "toggle", record_noop)

    def _apply(self, call, skip=frozenset()):
        # Stamp applied states with the call context, like real service
        # calls do, so the deliberate-context guard can tell post's own
        # commands apart from anyone else's.
        data = call.data
        if call.domain == "homeassistant" and call.service in ("turn_on", "turn_off"):
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead and eid not in skip and self.available(eid):
                    self.set(eid, "on" if call.service == "turn_on" else "off", context=call.context)
        elif call.domain == "light" and call.service == "turn_off":
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead and eid not in skip and self.available(eid):
                    self.set(eid, "off", context=call.context)
        elif call.domain == "select" and call.service == "select_option":
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead and eid not in skip and self.available(eid):
                    self.set(eid, data.get("option"), context=call.context)
        elif call.domain == "input_text" and call.service == "set_value":
            for eid in as_list(data.get("entity_id")):
                if eid not in self.dead and eid not in skip:
                    self.set(eid, data.get("value"), context=call.context)


async def run(text, inputs, setup, timeout=30, run_context=None):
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
        # Bare test hass never finishes startup: pretend config entries are
        # initialized so the entity registry load does not wait on it.
        hass.config_entries._initialized.set()
        # Bare test hass never starts, so set up and load the registries by hand.
        if hasattr(dr, "async_setup"):
            dr.async_setup(hass)  # HA 2026.12+: explicit setup before load
        await dr.async_load(hass)
        await er.async_load(hass)
        await ar.async_load(hass)
        await lr.async_load(hass)
        # wait_for_trigger needs the trigger integration initialized.
        await trigger_helper.async_setup(hass)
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
        # Count executed script steps by wrapping _ScriptRun._step_log, so
        # a spinning wait loop shows up as thousands of steps. (Counting
        # the "Executing step" log line does not work on HA 2026.12.1:
        # the records never reach handlers attached during a run.)
        steps = {"n": 0}
        orig_step_log = script_helper._ScriptRun._step_log

        def _counting_step_log(self, *args, **kwargs):
            steps["n"] += 1
            return orig_step_log(self, *args, **kwargs)

        script_helper._ScriptRun._step_log = _counting_step_log
        try:
            result = await asyncio.wait_for(
                script.async_run({}, run_context or core.Context()), timeout=timeout
            )
            world.script_steps = steps["n"]
            return world, result.service_response if result is not None else None
        finally:
            script_helper._ScriptRun._step_log = orig_step_log
            for task in world.scheduled:
                task.cancel()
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


def register_node_and_ping(hass, tag, node_state="alive"):
    """Wire a fake Z-Wave node sensor + ping button onto a VZW31 device."""
    ent_reg = er.async_get(hass)
    mode_entry = ent_reg.async_get(f"select.{tag}_smart_bulb_mode")
    assert mode_entry is not None and mode_entry.device_id
    ent_reg.async_get_or_create(
        "sensor", "test", f"{tag}_node",
        suggested_object_id=f"{tag}_node_status", device_id=mode_entry.device_id)
    ent_reg.async_get_or_create(
        "button", "test", f"{tag}_ping",
        suggested_object_id=f"{tag}_ping", device_id=mode_entry.device_id)
    hass.states.async_set(f"sensor.{tag}_node_status", node_state)
    hass.states.async_set(f"button.{tag}_ping", "2026-12-29T00:00:00+00:00")
    return f"sensor.{tag}_node_status", f"button.{tag}_ping"


def arm_ping_button(hass, world, select_id=None, node_id=None, revive_delay=1.0):
    """Fake button.press: records the call, drops the select from raising
    (so the wave's no-ack clears), and revives a dead node after a delay."""

    async def _press(call):
        world.calls.append(("button.press", dict(call.data)))
        world.call_times.append((time.monotonic(), "button.press"))
        if select_id is not None:
            world.raising.discard(select_id)

        async def _revive():
            await asyncio.sleep(revive_delay)
            if node_id is not None:
                world.set(node_id, "alive")

        world.scheduled.append(asyncio.ensure_future(_revive()))

    hass.services.async_register("button", "press", _press)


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
    # One entity per call, lit switch done fully first: helper write,
    # aa turn_on, aa select, cc select, cc turn_off (aa's park is skipped
    # by D7 since it already reads on).
    assert len(world.calls) == 5, world.calls
    device_calls = [n for n, _ in world.calls if n != "input_text.set_value"]
    assert len(device_calls) == 4, world.calls
    assert [(n, as_list(d.get("entity_id"))) for n, d in world.calls] == [
        ("input_text.set_value", ["input_text.test_mask"]),
        ("homeassistant.turn_on", ["light.aa00bb_dimmer"]),
        ("select.select_option", ["select.aa00bb_smart_bulb_mode"]),
        ("select.select_option", ["select.cc00dd_smart_switch_mode"]),
        ("homeassistant.turn_off", ["switch.cc00dd_relay"]),
    ], world.calls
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
    # Only the helper write ran; no switch was touched.
    assert len(world.calls) == 1 and world.calls[0][0] == "input_text.set_value", world.calls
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
    assert len(world.calls) == 1 and world.calls[0][0] == "input_text.set_value", world.calls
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
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 15,
    }
    started4 = time.monotonic()
    world, response = await run(text, inputs4, setup4)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.ii00jj_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("select.kk00ll_smart_switch_mode").state == ZEN71_SBM
    # Per-switch restore: one turn_on each, in list order, then one select each.
    on_calls = [d for n, d in world.calls if n == "homeassistant.turn_on"]
    assert [as_list(d.get("entity_id")) for d in on_calls] == [
        ["light.ii00jj_dimmer"], ["switch.kk00ll_relay"],
    ], world.calls
    select_calls = [n for n, _ in world.calls if n == "select.select_option"]
    assert len(select_calls) == 2, world.calls
    # Skip rule: both bulbs go off in round one, but the minimum window
    # (10 s) has not passed, so round two still sends; round three is
    # skipped and the window ends there.
    off_times = [t for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times) == 2, world.call_times
    assert time.monotonic() - started4 < 20, "bulb window overruns"
    # Bit-0 bulbs off (ii bulb_1 was on -> off; kk bulb_1 was on -> off),
    # bit-1 bulb (ii bulb_2) stays on.
    assert world.hass.states.get("light.ii00jj_bulb_1").state == "off"
    assert world.hass.states.get("light.kk00ll_bulb_1").state == "off"
    assert world.hass.states.get("light.ii00jj_bulb_2").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post happy path restores SBM, parks bit-0 bulbs, clears helper")

    # 5. Post no-op: everything already in SBM. Clears the helper, no
    # device calls, reports ok.
    async def setup5(hass, world):
        register_vzw31(hass, "mm00nn")
        hass.states.async_set("light.mm00nn_dimmer", "on")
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
    assert len(world.calls) == 1 and world.calls[0][0] == "input_text.set_value", world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post no-op clears the helper and reports ok")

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
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs9, setup9)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.ss00tt_bulb_1"], response
    assert world.hass.states.get("select.ss00tt_smart_bulb_mode").state == "Enable"
    ok("post dead bulb fails the bulb but still restores the switch")

    # 10a. Post: unavailable bulb that boots after 3 s still gets turned off.
    async def setup10a(hass, world):
        register_vzw31(hass, "uu00vv")
        hass.states.async_set("select.uu00vv_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.uu00vv_dimmer", "off")
        hass.states.async_set("light.uu00vv_bulb_1", "unavailable")
        world.after(3, "light.uu00vv_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs10a = {
        "phase": "post",
        "switches": switches_input([
            ("light.uu00vv_dimmer", "select.uu00vv_smart_bulb_mode", ["light.uu00vv_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 5,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs10a, setup10a, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.uu00vv_bulb_1").state == "off"
    ok("post late-booting bulb still gets turned off")

    # 10b. Post: stale-off bulb that boots at full brightness is caught.
    async def setup10b(hass, world):
        register_vzw31(hass, "ww00xx")
        hass.states.async_set("select.ww00xx_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ww00xx_dimmer", "off")
        hass.states.async_set("light.ww00xx_bulb_1", "off")
        world.after(3, "light.ww00xx_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs10b = {
        "phase": "post",
        "switches": switches_input([
            ("light.ww00xx_dimmer", "select.ww00xx_smart_bulb_mode", ["light.ww00xx_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 5,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs10b, setup10b, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.ww00xx_bulb_1").state == "off"
    ok("post catches a stale-off bulb that boots at full brightness")

    # 11. N2: unavailable bulb records a 1 bit and never counts as on.
    async def setup11(hass, world):
        register_vzw31(hass, "yy00zz")
        hass.states.async_set("light.yy00zz_dimmer", "on")
        hass.states.async_set("light.yy00zz_bulb_1", "unavailable")
        hass.states.async_set("input_text.test_mask", "")

    inputs11 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.yy00zz_dimmer", "select.yy00zz_smart_bulb_mode", ["light.yy00zz_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs11, setup11)
    assert response["ok"] is True, response
    assert re.fullmatch(r"\d+;1", world.hass.states.get("input_text.test_mask").state)
    # Not on, so the switch parks off — but post must leave the bulb alone.
    assert world.hass.states.get("light.yy00zz_dimmer").state == "off"

    async def setup11b(hass, world):
        register_vzw31(hass, "yy01zz")
        hass.states.async_set("select.yy01zz_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.yy01zz_dimmer", "off")
        hass.states.async_set("light.yy01zz_bulb_1", "unavailable")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs11b = {
        "phase": "post",
        "switches": switches_input([
            ("light.yy01zz_dimmer", "select.yy01zz_smart_bulb_mode", ["light.yy01zz_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
    }
    world, response = await run(text, inputs11b, setup11b)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.yy01zz_bulb_1").state == "unavailable"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    ok("pre records unavailable bulbs as 1, post leaves them alone")

    # 12. N3: helper that does not read back the mask stops pre cold.
    async def setup12(hass, world):
        register_vzw31(hass, "ab01cd")
        hass.states.async_set("light.ab01cd_dimmer", "off")
        hass.states.async_set("light.ab01cd_bulb_1", "on")
        hass.states.async_set("input_text.test_mask", "")
        world.dead.add("input_text.test_mask")

    inputs12 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.ab01cd_dimmer", "select.ab01cd_smart_bulb_mode", ["light.ab01cd_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
    }
    world, response = await run(text, inputs12, setup12)
    assert response["ok"] is False, response
    assert response["failed"] == ["mask_write_failed"], response
    assert len(world.calls) == 1 and world.calls[0][0] == "input_text.set_value", world.calls
    assert world.hass.states.get("select.ab01cd_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.ab01cd_dimmer").state == "off"
    ok("pre mask write failure touches no switch")

    # 13. B2: the dimmer check does not gate post.
    async def setup13(hass, world):
        register_vzw31(hass, "ef01gh", dimmer_state="Dimmer mode")
        hass.states.async_set("select.ef01gh_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ef01gh_dimmer", "off")
        hass.states.async_set("light.ef01gh_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs13 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ef01gh_dimmer", "select.ef01gh_smart_bulb_mode", ["light.ef01gh_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs13, setup13)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.ef01gh_smart_bulb_mode").state == "Enable"
    ok("post restores a dimmer-flagged switch the pre run would skip")

    # 14. S1: bulb stuck on with a slow call. The active rounds send
    # (round cadence ~5 s apart), then the level watch sends at most once
    # more: a bulb at 2 sends that stays on is stuck, so no more sends
    # follow. ok false, mask kept, run ends by about post_deadline_seconds.
    async def setup14(hass, world):
        register_vzw31(hass, "mn01op")
        hass.states.async_set("select.mn01op_smart_bulb_mode", "unavailable")
        hass.states.async_set("light.mn01op_dimmer", "unavailable")
        hass.states.async_set("light.mn01op_bulb_1", "on")
        world.dead.add("light.mn01op_bulb_1")
        world.slow["light.mn01op_bulb_1"] = 2
        world.after(2, "select.mn01op_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        world.after(2, "light.mn01op_dimmer", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs14 = {
        "phase": "post",
        "switches": switches_input([
            ("light.mn01op_dimmer", "select.mn01op_smart_bulb_mode", ["light.mn01op_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    started14 = time.monotonic()
    world, response = await run(text, inputs14, setup14, timeout=60)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.mn01op_bulb_1"], response
    assert world.hass.states.get("select.mn01op_smart_bulb_mode").state == "Enable"
    # D9: the active rounds keep their cadence, then the level watch
    # sends at most once more (2-send cap) and stays quiet to the
    # deadline. No burst, no overrun.
    off_times = [t for t, n in world.call_times if n == "light.turn_off"]
    # Two sends total: the first active round, then one level-check send
    # at least 5 s later. After that the bulb is stuck: no more sends.
    assert len(off_times) == 2, world.call_times
    assert off_times[1] - off_times[0] >= 4.5, off_times
    assert max(off_times) - started14 < 21, off_times
    assert time.monotonic() - started14 < 25, "run overruns post_deadline_seconds"
    ok("post slow stuck-on bulb ends by about post_deadline_seconds")

    # 15. B1: a bulb failure keeps the mask; the manual re-run restores it.
    async def setup15(hass, world):
        register_vzw31(hass, "qr01st")
        hass.states.async_set("select.qr01st_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.qr01st_dimmer", "off")
        hass.states.async_set("light.qr01st_bulb_1", "on")
        world.dead.add("light.qr01st_bulb_1")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs15 = {
        "phase": "post",
        "switches": switches_input([
            ("light.qr01st_dimmer", "select.qr01st_smart_bulb_mode", ["light.qr01st_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs15, setup15)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.qr01st_bulb_1"], response
    assert world.hass.states.get("select.qr01st_smart_bulb_mode").state == "Enable"
    kept = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0", kept), kept
    ok("post bulb failure keeps the mask")

    # Run 2: switches already in SBM, bulb still on. The re-run restores it
    # (grace skipped: no power was restored) and reports ok.
    async def setup15b(hass, world):
        register_vzw31(hass, "qr01st")
        hass.states.async_set("light.qr01st_dimmer", "on")
        hass.states.async_set("light.qr01st_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs15b = {
        "phase": "post",
        "switches": switches_input([
            ("light.qr01st_dimmer", "select.qr01st_smart_bulb_mode", ["light.qr01st_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 8,
        "bulb_min_window_seconds": 5,
        "post_deadline_seconds": 12,
    }
    started15b = time.monotonic()
    world, response = await run(text, inputs15b, setup15b)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.qr01st_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times15b = [t - started15b for t, n in world.call_times if n == "light.turn_off"]
    assert off_times15b and off_times15b[0] < 8, world.call_times
    assert time.monotonic() - started15b < 15, "watch should end at the deadline"
    ok("post re-run restores the bulb and reports ok")

    # 16. N1: full 30 s entity wait plus a slow bulb ends well under 120 s,
    # and the switch failure keeps the mask.
    async def setup16(hass, world):
        register_vzw31(hass, "uv01wx")
        hass.states.async_set("select.uv01wx_smart_bulb_mode", "unavailable")
        hass.states.async_set("light.uv01wx_dimmer", "unavailable")
        hass.states.async_set("light.uv01wx_bulb_1", "on")
        world.slow["light.uv01wx_bulb_1"] = 2
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs16 = {
        "phase": "post",
        "switches": switches_input([
            ("light.uv01wx_dimmer", "select.uv01wx_smart_bulb_mode", ["light.uv01wx_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 60,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 50,
    }
    started16 = time.monotonic()
    world, response = await run(text, inputs16, setup16, timeout=90)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.uv01wx_dimmer"], response
    kept16 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0", kept16), kept16
    assert time.monotonic() - started16 < 60, "run overruns the post budget"
    ok("post full entity wait plus slow bulb ends well under 120 s")

    # 17. N5: a mask timestamp from the future is invalid. With two
    # switches out of SBM the invalid mask still restores every switch,
    # packed by bulb count (1 + 4 bulbs over the cap of 4: two waves).
    async def setup17(hass, world):
        register_vzw31(hass, "yz01ab")
        hass.states.async_set("select.yz01ab_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.yz01ab_dimmer", "on")
        hass.states.async_set("light.yz01ab_bulb_1", "on")
        register_vzw31(hass, "bb22cc")
        hass.states.async_set("select.bb22cc_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.bb22cc_dimmer", "on")
        for i in range(1, 5):
            hass.states.async_set(f"light.bb22cc_bulb_{i}", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) + 3600};0,0000")

    inputs17 = {
        "phase": "post",
        "switches": switches_input([
            ("light.yz01ab_dimmer", "select.yz01ab_smart_bulb_mode", ["light.yz01ab_bulb_1"]),
            ("light.bb22cc_dimmer", "select.bb22cc_smart_bulb_mode",
             [f"light.bb22cc_bulb_{i}" for i in range(1, 5)]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
    }
    world, response = await run(text, inputs17, setup17)
    assert response["ok"] is False, response
    assert response["failed"] == ["mask_invalid"], response
    assert world.hass.states.get("select.yz01ab_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("select.bb22cc_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.yz01ab_bulb_1").state == "on"
    on_calls17 = [(t, d) for (t, _n1), (n2, d) in zip(world.call_times, world.calls) if n2 == "homeassistant.turn_on"]
    assert len(on_calls17) == 2, world.calls
    assert as_list(on_calls17[0][1].get("entity_id")) == ["light.yz01ab_dimmer"], on_calls17
    assert as_list(on_calls17[1][1].get("entity_id")) == ["light.bb22cc_dimmer"], on_calls17
    assert on_calls17[1][0] - on_calls17[0][0] >= 2.5, on_calls17
    ok("post future mask is rejected like an invalid one")

    # 18. SB1a: fresh mask (2 min old) on the no-switch path restores.
    async def setup18(hass, world):
        register_vzw31(hass, "cd01ef")
        hass.states.async_set("light.cd01ef_dimmer", "on")
        hass.states.async_set("light.cd01ef_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) - 120};0")

    inputs18 = {
        "phase": "post",
        "switches": switches_input([
            ("light.cd01ef_dimmer", "select.cd01ef_smart_bulb_mode", ["light.cd01ef_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 8,
        "bulb_min_window_seconds": 5,
        "rerun_window_minutes": 15,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs18, setup18)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.cd01ef_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post fresh mask on the no-switch path restores and clears")

    # 19. SB1b: stale mask (3 h old) on the no-switch path: 0 device calls,
    # helper cleared, ok — the bulb someone switched on is left alone.
    async def setup19(hass, world):
        register_vzw31(hass, "gh01ij")
        hass.states.async_set("light.gh01ij_dimmer", "on")
        hass.states.async_set("light.gh01ij_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) - 3 * 3600};0")

    inputs19 = {
        "phase": "post",
        "switches": switches_input([
            ("light.gh01ij_dimmer", "select.gh01ij_smart_bulb_mode", ["light.gh01ij_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 8,
        "bulb_min_window_seconds": 5,
        "rerun_window_minutes": 15,
    }
    world, response = await run(text, inputs19, setup19)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.gh01ij_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert [n for n, _ in world.calls if n != "input_text.set_value"] == [], world.calls
    ok("post stale mask on the no-switch path touches nothing")

    # 20. SB1c: the switch-restored path with a 3 h mask still restores
    # the bulbs (24 h rule, not the re-run window).
    async def setup20(hass, world):
        register_vzw31(hass, "kl01mn")
        hass.states.async_set("select.kl01mn_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.kl01mn_dimmer", "off")
        hass.states.async_set("light.kl01mn_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) - 3 * 3600};0")

    inputs20 = {
        "phase": "post",
        "switches": switches_input([
            ("light.kl01mn_dimmer", "select.kl01mn_smart_bulb_mode", ["light.kl01mn_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "rerun_window_minutes": 15,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs20, setup20)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.kl01mn_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.kl01mn_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post switch-restored path restores bulbs on a 3 h mask")

    # 21. Stale mask (23 h) on the switch-restored path: only the bulbs of
    # the switch this run actually restored may get turn_off.
    async def setup21(hass, world):
        register_vzw31(hass, "op01qr")
        hass.states.async_set("select.op01qr_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.op01qr_dimmer", "off")
        hass.states.async_set("light.op01qr_bulb_1", "on")
        register_vzw31(hass, "st01uv")
        hass.states.async_set("light.st01uv_dimmer", "on")
        hass.states.async_set("light.st01uv_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) - 23 * 3600};0,0")

    inputs21 = {
        "phase": "post",
        "switches": switches_input([
            ("light.op01qr_dimmer", "select.op01qr_smart_bulb_mode", ["light.op01qr_bulb_1"]),
            ("light.st01uv_dimmer", "select.st01uv_smart_bulb_mode", ["light.st01uv_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "rerun_window_minutes": 15,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs21, setup21)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.op01qr_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.op01qr_bulb_1").state == "off"
    assert world.hass.states.get("light.st01uv_bulb_1").state == "on"
    off_targets = [e for n, d in world.calls if n == "light.turn_off" for e in as_list(d.get("entity_id"))]
    assert off_targets == ["light.op01qr_bulb_1"], off_targets
    ok("post stale mask only touches restored switches' bulbs")

    # 22. Window 0 with a future mask: clamped age 0 is not under a zero
    # window, so the no-switch path sends no turn_off.
    async def setup22(hass, world):
        register_vzw31(hass, "wx01yz")
        hass.states.async_set("light.wx01yz_dimmer", "on")
        hass.states.async_set("light.wx01yz_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time()) + 120};0")

    inputs22 = {
        "phase": "post",
        "switches": switches_input([
            ("light.wx01yz_dimmer", "select.wx01yz_smart_bulb_mode", ["light.wx01yz_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 8,
        "bulb_min_window_seconds": 5,
        "rerun_window_minutes": 0,
    }
    world, response = await run(text, inputs22, setup22)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.wx01yz_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    ok("post zero window disables the no-switch bulb window")

    # 23. B2: live-like list — 10 switches with 2,1,1,3,3,2,2,4,2,4 bulbs,
    # all parked off. Waves pack by bulb count (cap 4): no wave exceeds 4,
    # and the two 4-bulb switches each restore alone.
    bulb_counts23 = [2, 1, 1, 3, 3, 2, 2, 4, 2, 4]
    tags23 = [f"t{i:02d}11xy" for i in range(1, 11)]

    async def setup23(hass, world):
        for tag, n in zip(tags23, bulb_counts23):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
            hass.states.async_set(f"light.{tag}_dimmer", "off")
            for i in range(1, n + 1):
                hass.states.async_set(f"light.{tag}_bulb_{i}", "off")
        import time as _t
        groups23 = ",".join("0" * n for n in bulb_counts23)
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};{groups23}")

    inputs23 = {
        "phase": "post",
        "switches": switches_input([
            (f"light.{tag}_dimmer", f"select.{tag}_smart_bulb_mode",
             [f"light.{tag}_bulb_{i}" for i in range(1, n + 1)])
            for tag, n in zip(tags23, bulb_counts23)
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "restore_stagger_seconds": 3,
        "post_deadline_seconds": 30,
    }
    world, response = await run(text, inputs23, setup23, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    for tag, n in zip(tags23, bulb_counts23):
        assert world.hass.states.get(f"select.{tag}_smart_bulb_mode").state == "Enable", tag
        for i in range(1, n + 1):
            assert world.hass.states.get(f"light.{tag}_bulb_{i}").state == "off", tag
    assert world.hass.states.get("input_text.test_mask").state == ""
    # Greedy packing in switch order: [2,1,1], [3], [3], [2,2], [4], [2], [4].
    plan23 = [[0, 1, 2], [3], [4], [5, 6], [7], [8], [9]]
    assert [sum(bulb_counts23[i] for i in wave) for wave in plan23] == [4, 3, 3, 4, 4, 2, 4]
    # One turn_on per switch, in list order: 10 calls for the 10 switches.
    on_calls = [(t, d) for (t, _n1), (n2, d) in zip(world.call_times, world.calls) if n2 == "homeassistant.turn_on"]
    assert [as_list(d.get("entity_id")) for _, d in on_calls] == [
        [f"light.{tag}_dimmer"] for tag in tags23
    ], world.calls
    # Wave-boundary gaps carry the 3 s stagger; within-wave gaps are fast.
    for a, b in [(2, 3), (3, 4), (4, 5), (6, 7), (7, 8), (8, 9)]:
        assert on_calls[b][0] - on_calls[a][0] >= 2.5, on_calls
    for a, b in [(0, 1), (1, 2), (5, 6)]:
        assert on_calls[b][0] - on_calls[a][0] < 2.0, on_calls
    assert 17 <= on_calls[-1][0] - on_calls[0][0] <= 22, on_calls
    ok("post packs restore waves by bulb count with stagger gaps")

    # 24. One bulb raising "did not respond" does not stop the others from
    # going off in the first round, and the loop still ends on schedule.
    async def setup24(hass, world):
        register_vzw31(hass, "gg11hh")
        hass.states.async_set("select.gg11hh_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.gg11hh_dimmer", "off")
        hass.states.async_set("light.gg11hh_bulb_1", "on")
        hass.states.async_set("light.gg11hh_bulb_2", "on")
        hass.states.async_set("light.gg11hh_bulb_3", "on")
        world.raising.add("light.gg11hh_bulb_1")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};000")

    inputs24 = {
        "phase": "post",
        "switches": switches_input([
            ("light.gg11hh_dimmer", "select.gg11hh_smart_bulb_mode",
             ["light.gg11hh_bulb_1", "light.gg11hh_bulb_2", "light.gg11hh_bulb_3"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 15,
    }
    started24 = time.monotonic()
    world, response = await run(text, inputs24, setup24)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.gg11hh_bulb_1"], response
    assert world.hass.states.get("light.gg11hh_bulb_2").state == "off"
    assert world.hass.states.get("light.gg11hh_bulb_3").state == "off"
    # The healthy bulbs went off in round one (first turn_off covers all
    # three), not held up by the raising one.
    first_off = next(d for n, d in world.calls if n == "light.turn_off")
    assert sorted(as_list(first_off.get("entity_id"))) == [
        "light.gg11hh_bulb_1", "light.gg11hh_bulb_2", "light.gg11hh_bulb_3",
    ], first_off
    assert time.monotonic() - started24 < 20, "raising bulb holds up the loop"
    ok("post raising bulb does not hold up the others")

    # 25. Skip rule: sends keep going through the minimum window even when
    # the bulb reads off from the start; only then is the repeat spared.
    async def setup25(hass, world):
        register_vzw31(hass, "ii11jj")
        hass.states.async_set("select.ii11jj_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ii11jj_dimmer", "off")
        hass.states.async_set("light.ii11jj_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs25 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ii11jj_dimmer", "select.ii11jj_smart_bulb_mode", ["light.ii11jj_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 15,
    }
    started25 = time.monotonic()
    world, response = await run(text, inputs25, setup25)
    assert response["ok"] is True, response
    off_times = [t for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times) == 2, world.call_times
    assert 4 <= off_times[1] - off_times[0] <= 7, off_times
    assert time.monotonic() - started25 >= 9, "minimum window was not honored"
    ok("post sends through the minimum window before skipping off bulbs")

    # 26. Deadline with the late entity join, stagger, and a dead bulb:
    # ends under 120 s with the mask kept. The fast chunk goes first, the
    # slow chunk follows after the stagger gap.
    async def setup26(hass, world):
        register_vzw31(hass, "kk11ll")
        hass.states.async_set("select.kk11ll_smart_bulb_mode", "unavailable")
        hass.states.async_set("light.kk11ll_dimmer", "unavailable")
        hass.states.async_set("light.kk11ll_bulb_1", "on")
        for tag, bulb in (("oo11pp", 2), ("mm11nn", 1), ("qq11rr", 1)):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "unavailable")
            hass.states.async_set(f"light.{tag}_dimmer", "unavailable")
            for i in range(1, bulb + 1):
                hass.states.async_set(f"light.{tag}_bulb_{i}", "on")
        world.dead.add("light.mm11nn_bulb_1")
        for tag in ("kk11ll", "oo11pp", "mm11nn", "qq11rr"):
            world.after(25, f"select.{tag}_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
            # kk's bulb was off at pre (wall paddle turned the switch on
            # while HA was down, so post leaves its bulb alone); the rest
            # parked off.
            world.after(25, f"light.{tag}_dimmer", "on" if tag == "kk11ll" else "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0,00,0,0")

    inputs26 = {
        "phase": "post",
        "switches": switches_input([
            ("light.kk11ll_dimmer", "select.kk11ll_smart_bulb_mode", ["light.kk11ll_bulb_1"]),
            ("light.oo11pp_dimmer", "select.oo11pp_smart_bulb_mode",
             ["light.oo11pp_bulb_1", "light.oo11pp_bulb_2"]),
            ("light.mm11nn_dimmer", "select.mm11nn_smart_bulb_mode", ["light.mm11nn_bulb_1"]),
            ("light.qq11rr_dimmer", "select.qq11rr_smart_bulb_mode", ["light.qq11rr_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 80,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 60,
        "restore_stagger_seconds": 3,
    }
    started26 = time.monotonic()
    world, response = await run(text, inputs26, setup26, timeout=120)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.mm11nn_bulb_1"], response
    for tag in ("kk11ll", "oo11pp", "mm11nn", "qq11rr"):
        assert world.hass.states.get(f"select.{tag}_smart_bulb_mode").state == "Enable", tag
    assert world.hass.states.get("light.kk11ll_bulb_1").state == "on"
    assert world.hass.states.get("light.oo11pp_bulb_1").state == "off"
    assert world.hass.states.get("light.oo11pp_bulb_2").state == "off"
    assert world.hass.states.get("light.qq11rr_bulb_1").state == "off"
    # Bulb-count waves (cap 4): [kk,oo,mm] (1+2+1) then [qq], with the
    # stagger gap between them. kk rides along (wall_on, no targets) but
    # counts all its bulbs like every restored switch. One turn_on per
    # switch, in list order.
    on_calls26 = [(t, d) for (t, _n1), (n2, d) in zip(world.call_times, world.calls) if n2 == "homeassistant.turn_on"]
    assert [as_list(d.get("entity_id")) for _, d in on_calls26] == [
        ["light.kk11ll_dimmer"], ["light.oo11pp_dimmer"],
        ["light.mm11nn_dimmer"], ["light.qq11rr_dimmer"],
    ], on_calls26
    assert on_calls26[3][0] - on_calls26[2][0] >= 2.5, on_calls26
    kept26 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0,00,0,0", kept26), kept26
    assert time.monotonic() - started26 < 115, "run overruns the hook timeout"
    ok("post deadline holds with late join, stagger and dead bulb")

    # 27. U6 wall_on: all-0 group but the switch reads on — someone turned
    # the lights on at the wall. Its bulbs are left alone, ok, mask cleared.
    async def setup27(hass, world):
        register_vzw31(hass, "ab11cd")
        hass.states.async_set("select.ab11cd_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ab11cd_dimmer", "on")
        hass.states.async_set("light.ab11cd_bulb_1", "on")
        hass.states.async_set("light.ab11cd_bulb_2", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs27 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ab11cd_dimmer", "select.ab11cd_smart_bulb_mode",
             ["light.ab11cd_bulb_1", "light.ab11cd_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
    }
    world, response = await run(text, inputs27, setup27)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.ab11cd_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.ab11cd_bulb_1").state == "on"
    assert world.hass.states.get("light.ab11cd_bulb_2").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post leaves wall-turned-on bulbs alone and reports ok")

    # 28. U6 wall_off: bit-1 group but the switch reads off — someone turned
    # them off at the wall. Every bulb of the switch ends up off.
    async def setup28(hass, world):
        register_vzw31(hass, "ef11gh")
        hass.states.async_set("select.ef11gh_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ef11gh_dimmer", "off")
        hass.states.async_set("light.ef11gh_bulb_1", "on")
        hass.states.async_set("light.ef11gh_bulb_2", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};10")

    inputs28 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ef11gh_dimmer", "select.ef11gh_smart_bulb_mode",
             ["light.ef11gh_bulb_1", "light.ef11gh_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs28, setup28)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.ef11gh_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.ef11gh_bulb_1").state == "off"
    assert world.hass.states.get("light.ef11gh_bulb_2").state == "off"
    first_off28 = next(d for n, d in world.calls if n == "light.turn_off")
    assert sorted(as_list(first_off28.get("entity_id"))) == [
        "light.ef11gh_bulb_1", "light.ef11gh_bulb_2",
    ], first_off28
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post turns off every bulb of a wall-turned-off switch")

    # 29. U6 fallback: switch still unavailable after the 30 s entity wait —
    # post falls back to the mask and restores the bit-0 bulb.
    async def setup29(hass, world):
        register_vzw31(hass, "ij11kl")
        hass.states.async_set("select.ij11kl_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ij11kl_dimmer", "unavailable")
        hass.states.async_set("light.ij11kl_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs29 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ij11kl_dimmer", "select.ij11kl_smart_bulb_mode", ["light.ij11kl_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 45,
    }
    world, response = await run(text, inputs29, setup29, timeout=90)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.ij11kl_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.ij11kl_bulb_1").state == "off"
    assert any(
        n == "light.turn_off" and "light.ij11kl_bulb_1" in as_list(d.get("entity_id"))
        for n, d in world.calls
    ), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post falls back to the mask for an unavailable switch")

    # 30. B1: the first command is lost but the bulb reads off throughout:
    # sends still keep going through the minimum window.
    async def setup30(hass, world):
        register_vzw31(hass, "jj11kk")
        hass.states.async_set("select.jj11kk_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.jj11kk_dimmer", "off")
        hass.states.async_set("light.jj11kk_bulb_1", "off")
        world.raising.add("light.jj11kk_bulb_1")

        async def unraise():
            await asyncio.sleep(2)
            world.raising.discard("light.jj11kk_bulb_1")

        world.scheduled.append(asyncio.ensure_future(unraise()))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs30 = {
        "phase": "post",
        "switches": switches_input([
            ("light.jj11kk_dimmer", "select.jj11kk_smart_bulb_mode", ["light.jj11kk_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 15,
    }
    world, response = await run(text, inputs30, setup30)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.jj11kk_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times30 = [t for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times30) == 2, world.call_times
    assert 4 <= off_times30[1] - off_times30[0] <= 7, off_times30
    ok("post keeps sending through the minimum window after a lost command")

    # 31. B1: the bulb boots at full brightness twice mid-window (12 s and
    # 20 s): it is sent to until it stays off, past the minimum window.
    async def setup31(hass, world):
        register_vzw31(hass, "ll11mm")
        hass.states.async_set("select.ll11mm_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ll11mm_dimmer", "off")
        hass.states.async_set("light.ll11mm_bulb_1", "off")
        world.after(12, "light.ll11mm_bulb_1", "on")
        world.after(20, "light.ll11mm_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs31 = {
        "phase": "post",
        "switches": switches_input([
            ("light.ll11mm_dimmer", "select.ll11mm_smart_bulb_mode", ["light.ll11mm_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 40,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 22,
        "post_deadline_seconds": 30,
    }
    world, response = await run(text, inputs31, setup31, timeout=90)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.ll11mm_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times31 = [t for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times31) == 5, world.call_times
    assert off_times31[-1] - off_times31[0] >= 18, off_times31
    assert not any(24 <= t - off_times31[0] <= 28 for t in off_times31), off_times31
    ok("post sends a twice-booting bulb until it stays off")

    # 36. F5: pre restores one switch at a time in list order — lit sw1
    # done fully first, then sw2, then the all-off sw3 parks off.
    async def setup36(hass, world):
        register_vzw31(hass, "aa36bb")
        hass.states.async_set("select.aa36bb_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa36bb_dimmer", "off")
        hass.states.async_set("light.aa36bb_bulb_1", "on")
        hass.states.async_set("light.aa36bb_bulb_2", "off")
        register_vzw31(hass, "cc36dd")
        hass.states.async_set("select.cc36dd_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.cc36dd_dimmer", "on")
        hass.states.async_set("light.cc36dd_bulb_1", "on")
        register_vzw31(hass, "ee36ff")
        hass.states.async_set("select.ee36ff_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ee36ff_dimmer", "on")
        hass.states.async_set("light.ee36ff_bulb_1", "off")
        hass.states.async_set("light.ee36ff_bulb_2", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", "")

    inputs36 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.aa36bb_dimmer", "select.aa36bb_smart_bulb_mode",
             ["light.aa36bb_bulb_1", "light.aa36bb_bulb_2"]),
            ("light.cc36dd_dimmer", "select.cc36dd_smart_bulb_mode", ["light.cc36dd_bulb_1"]),
            ("light.ee36ff_dimmer", "select.ee36ff_smart_bulb_mode",
             ["light.ee36ff_bulb_1", "light.ee36ff_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
    }
    world, response = await run(text, inputs36, setup36)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.aa36bb_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.aa36bb_dimmer").state == "on"
    assert world.hass.states.get("select.cc36dd_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.cc36dd_dimmer").state == "on"
    assert world.hass.states.get("select.ee36ff_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.ee36ff_dimmer").state == "off"
    assert [(n, as_list(d.get("entity_id"))) for n, d in world.calls] == [
        ("input_text.set_value", ["input_text.test_mask"]),
        ("homeassistant.turn_on", ["light.aa36bb_dimmer"]),
        ("select.select_option", ["select.aa36bb_smart_bulb_mode"]),
        ("select.select_option", ["select.cc36dd_smart_bulb_mode"]),
        ("select.select_option", ["select.ee36ff_smart_bulb_mode"]),
        ("homeassistant.turn_off", ["light.ee36ff_dimmer"]),
    ], world.calls
    ok("pre restores one switch at a time in list order")

    # 37. F5: a 5 s slow switch with a clean budget cut — the lit switches
    # done before the budget runs out stay done, the rest stays in SBM.
    async def setup37(hass, world):
        for i, tag in enumerate(("aa37bb", "cc37dd", "ee37ff")):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
            hass.states.async_set(f"light.{tag}_dimmer", "on" if i == 0 else "off")
            hass.states.async_set(f"light.{tag}_bulb_1", "on")
        world.slow["light.cc37dd_dimmer"] = 5
        import time as _t
        hass.states.async_set("input_text.test_mask", "")

    inputs37 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.aa37bb_dimmer", "select.aa37bb_smart_bulb_mode", ["light.aa37bb_bulb_1"]),
            ("light.cc37dd_dimmer", "select.cc37dd_smart_bulb_mode", ["light.cc37dd_bulb_1"]),
            ("light.ee37ff_dimmer", "select.ee37ff_smart_bulb_mode", ["light.ee37ff_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "pre_budget_seconds": 6,
    }
    world, response = await run(text, inputs37, setup37, timeout=60)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.ee37ff_dimmer"], response
    assert world.hass.states.get("select.aa37bb_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.aa37bb_dimmer").state == "on"
    assert world.hass.states.get("select.cc37dd_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.cc37dd_dimmer").state == "on"
    assert world.hass.states.get("select.ee37ff_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.ee37ff_dimmer").state == "off"
    assert [(n, as_list(d.get("entity_id"))) for n, d in world.calls] == [
        ("input_text.set_value", ["input_text.test_mask"]),
        ("select.select_option", ["select.aa37bb_smart_bulb_mode"]),
        ("homeassistant.turn_on", ["light.cc37dd_dimmer"]),
        ("select.select_option", ["select.cc37dd_smart_bulb_mode"]),
    ], world.calls
    ok("pre slow switch cuts cleanly, done switches stay done")

    # 38. R2-3: three lit rooms with 0.2 s calls all finish within 8 s.
    async def setup38(hass, world):
        for tag in ("aa38bb", "cc38dd", "ee38ff"):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
            hass.states.async_set(f"light.{tag}_dimmer", "on")
            hass.states.async_set(f"light.{tag}_bulb_1", "on")
            world.slow[f"select.{tag}_smart_bulb_mode"] = 0.2
        import time as _t
        hass.states.async_set("input_text.test_mask", "")

    inputs38 = {
        "phase": "pre",
        "switches": switches_input([
            (f"light.{tag}_dimmer", f"select.{tag}_smart_bulb_mode", [f"light.{tag}_bulb_1"])
            for tag in ("aa38bb", "cc38dd", "ee38ff")
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
    }
    started38 = time.monotonic()
    world, response = await run(text, inputs38, setup38)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    for tag in ("aa38bb", "cc38dd", "ee38ff"):
        assert world.hass.states.get(f"select.{tag}_smart_bulb_mode").state == "Disable", tag
        assert world.hass.states.get(f"light.{tag}_dimmer").state == "on", tag
    assert time.monotonic() - started38 < 8, "three lit rooms did not finish in budget"
    ok("pre finishes three lit rooms within budget")

    # 39. F3: a started lit switch is always parked on — the park is sent
    # even with the budget spent (turn_on raises here, so it still fails
    # honestly instead of silently skipping the park).
    async def setup39(hass, world):
        register_vzw31(hass, "aa39bb")
        hass.states.async_set("select.aa39bb_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa39bb_dimmer", "off")
        hass.states.async_set("light.aa39bb_bulb_1", "on")
        world.raising.add("light.aa39bb_dimmer")
        world.slow["select.aa39bb_smart_bulb_mode"] = 3
        import time as _t
        hass.states.async_set("input_text.test_mask", "")

    inputs39 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.aa39bb_dimmer", "select.aa39bb_smart_bulb_mode", ["light.aa39bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "pre_budget_seconds": 3,
    }
    world, response = await run(text, inputs39, setup39, timeout=60)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.aa39bb_dimmer"], response
    assert [n for n, _ in world.calls].count("homeassistant.turn_on") == 2, world.calls
    kept39 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;1", kept39), kept39
    ok("pre started lit switch is always parked on")

    # 40. R2-5: a skipped park-off is not a failure — the select still
    # leaves SBM, the switch keeps its power, and the run reports ok.
    async def setup40(hass, world):
        register_vzw31(hass, "aa40bb")
        hass.states.async_set("select.aa40bb_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa40bb_dimmer", "on")
        hass.states.async_set("light.aa40bb_bulb_1", "off")
        world.slow["select.aa40bb_smart_bulb_mode"] = 5
        import time as _t
        hass.states.async_set("input_text.test_mask", "")

    inputs40 = {
        "phase": "pre",
        "switches": switches_input([
            ("light.aa40bb_dimmer", "select.aa40bb_smart_bulb_mode", ["light.aa40bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "pre_budget_seconds": 4,
    }
    world, response = await run(text, inputs40, setup40, timeout=30)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.aa40bb_smart_bulb_mode").state == "Disable"
    assert world.hass.states.get("light.aa40bb_dimmer").state == "on"
    assert world.hass.states.get("light.aa40bb_bulb_1").state == "off"
    assert not any(n == "homeassistant.turn_off" for n, _ in world.calls), world.calls
    assert re.fullmatch(r"\d+;0", world.hass.states.get("input_text.test_mask").state)
    ok("pre skipped park-off is not a failure")

    # 41. R2: a bulb that reveals itself at 70 s is still turned off —
    # the watch runs to the deadline.
    async def setup41(hass, world):
        register_vzw31(hass, "aa41bb")
        hass.states.async_set("select.aa41bb_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa41bb_dimmer", "on")
        hass.states.async_set("light.aa41bb_bulb_1", "off")
        world.after(70, "light.aa41bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs41 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa41bb_dimmer", "select.aa41bb_smart_bulb_mode", ["light.aa41bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 80,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 25,
        "post_deadline_seconds": 80,
    }
    started41 = time.monotonic()
    world, response = await run(text, inputs41, setup41, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa41bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times41 = [t - started41 for t, n in world.call_times if n == "light.turn_off"]
    first41 = min(t for t in off_times41 if t >= 69)
    assert 70 <= first41 < 72, off_times41
    ok("post late reveal at 70 s is turned off")

    # 42. R2: an automation turn-on during the watch (parented context,
    # different user) is deliberate: the bulb is left on, ok, cleared.
    async def setup42(hass, world):
        register_vzw31(hass, "aa42bb")
        hass.states.async_set("select.aa42bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa42bb_dimmer", "off")
        hass.states.async_set("light.aa42bb_bulb_1", "off")
        world.after(40, "light.aa42bb_bulb_1", "on", context=core.Context(
            user_id="auto-user", parent_id="auto-run-1", id="auto-state-1"))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs42 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa42bb_dimmer", "select.aa42bb_smart_bulb_mode", ["light.aa42bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started42 = time.monotonic()
    world, response = await run(text, inputs42, setup42, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa42bb_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started42) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post leaves an automation-lit bulb on")

    # 43. B3: a deliberate light.turn_on is fired on an off group (a
    # call_service event with a foreign context, no group state change).
    # The members report on later with no context: the heard call puts
    # them in deliberate_seen, so they are never turned off.
    async def setup43(hass, world):
        register_vzw31(hass, "aa43bb")
        hass.states.async_set("select.aa43bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa43bb_dimmer", "off")
        hass.states.async_set("light.aa43bb_bulb_1", "off")
        hass.states.async_set("light.aa43bb_bulb_2", "off")
        hass.states.async_set(
            "light.test_grp_43", "off",
            {"group_entities": ["light.aa43bb_bulb_1", "light.aa43bb_bulb_2"]},
        )
        async def fire_group():
            await asyncio.sleep(40)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_43"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-43", id="auto-grp-43"))
        asyncio.ensure_future(fire_group())
        world.after(40.5, "light.aa43bb_bulb_1", "on")
        world.after(40.5, "light.aa43bb_bulb_2", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs43 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa43bb_dimmer", "select.aa43bb_smart_bulb_mode",
             ["light.aa43bb_bulb_1", "light.aa43bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started43 = time.monotonic()
    world, response = await run(text, inputs43, setup43, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa43bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa43bb_bulb_2").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started43) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post leaves group-automation bulbs on")

    # 44. R2: a manual re-run whose power-up report inside 5 s carries
    # post's own context is still turned off (own run is never deliberate).
    async def setup44(hass, world):
        register_vzw31(hass, "aa44bb")
        hass.states.async_set("select.aa44bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa44bb_dimmer", "off")
        hass.states.async_set("light.aa44bb_bulb_1", "off")
        world.after(3, "light.aa44bb_bulb_1", "on",
                    context=core.Context(parent_id="run-manual-1"))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs44 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa44bb_dimmer", "select.aa44bb_smart_bulb_mode", ["light.aa44bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 30,
    }
    world, response = await run(
        text, inputs44, setup44, timeout=60,
        run_context=core.Context(user_id="manual-user", parent_id=None, id="run-manual-1"),
    )
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa44bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert any(n == "light.turn_off" for n, _ in world.calls), world.calls
    ok("post still turns off a power-up report with its own context")

    # 45. The dead bulb is already on at entry: the two active rounds
    # send to it, then the level watch stays quiet (stuck at 2 sends).
    # ok false, failed lists the bulb, mask kept.
    async def setup45(hass, world):
        register_vzw31(hass, "aa45bb")
        hass.states.async_set("select.aa45bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa45bb_dimmer", "off")
        hass.states.async_set("light.aa45bb_bulb_1", "on")
        world.dead.add("light.aa45bb_bulb_1")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs45 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa45bb_dimmer", "select.aa45bb_smart_bulb_mode", ["light.aa45bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    started45 = time.monotonic()
    world, response = await run(text, inputs45, setup45, timeout=60)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.aa45bb_bulb_1"], response
    kept45 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0", kept45), kept45
    off_times45 = [t - started45 for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times45) == 2, world.call_times
    assert max(off_times45) < 20, off_times45
    ok("post dead bulb entered on fails honestly with 2 sends")

    # 46. The last send is capped by the deadline: a bulb that reveals
    # itself just before the deadline gets one send, and no send starts
    # after the deadline even though its 2-send budget is unspent.
    async def setup46(hass, world):
        register_vzw31(hass, "aa46bb")
        hass.states.async_set("select.aa46bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa46bb_dimmer", "off")
        hass.states.async_set("light.aa46bb_bulb_1", "off")
        world.dead.add("light.aa46bb_bulb_1")
        world.after(14, "light.aa46bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs46 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa46bb_dimmer", "select.aa46bb_smart_bulb_mode", ["light.aa46bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    started46 = time.monotonic()
    world, response = await run(text, inputs46, setup46, timeout=45)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.aa46bb_bulb_1"], response
    kept46 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0", kept46), kept46
    off_times46 = [t - started46 for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times46) == 1, world.call_times
    assert 14 <= off_times46[0] < 17.5, off_times46
    assert time.monotonic() - started46 < 25, "run overruns post_deadline_seconds"
    ok("post caps the last send at the deadline")

    # 47. bulb_round_seconds sets the active cadence: 3 s rounds here,
    # not the default 5 s.
    async def setup47(hass, world):
        register_vzw31(hass, "aa47bb")
        hass.states.async_set("select.aa47bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa47bb_dimmer", "off")
        hass.states.async_set("light.aa47bb_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs47 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa47bb_dimmer", "select.aa47bb_smart_bulb_mode", ["light.aa47bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 40,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 9,
        "bulb_round_seconds": 3,
        "post_deadline_seconds": 15,
    }
    world, response = await run(text, inputs47, setup47, timeout=30)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times47 = [t for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times47) == 3, world.call_times
    for t0, t1 in zip(off_times47, off_times47[1:]):
        assert 2.5 <= t1 - t0 <= 4.0, off_times47
    ok("post active rounds follow bulb_round_seconds")

    # 48. B1: deliberate is sticky. The bulb turns on with an automation
    # (parented) context at 40 s, then re-reports on with no context at
    # 45 s while still on: it stays in deliberate_seen and is never
    # turned off. Result ok, mask cleared.
    async def setup48(hass, world):
        register_vzw31(hass, "aa48bb")
        hass.states.async_set("select.aa48bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa48bb_dimmer", "off")
        hass.states.async_set("light.aa48bb_bulb_1", "off")
        world.after(40, "light.aa48bb_bulb_1", "on", context=core.Context(
            user_id="auto-user", parent_id="auto-run-48", id="auto-state-48"))
        world.after(45, "light.aa48bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs48 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa48bb_dimmer", "select.aa48bb_smart_bulb_mode", ["light.aa48bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started48 = time.monotonic()
    world, response = await run(text, inputs48, setup48, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa48bb_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started48) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post sticky deliberate survives a contextless re-report")

    # 49. B2: a manual post run by user U, and U turns the bulb on in the
    # UI (user_id U, no parent): any user id counts as deliberate now, so
    # the bulb is left on. Result ok, mask cleared.
    async def setup49(hass, world):
        register_vzw31(hass, "aa49bb")
        hass.states.async_set("select.aa49bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa49bb_dimmer", "off")
        hass.states.async_set("light.aa49bb_bulb_1", "off")
        world.after(40, "light.aa49bb_bulb_1", "on", context=core.Context(
            user_id="user-u", parent_id=None, id="ui-turn-on-49"))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs49 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa49bb_dimmer", "select.aa49bb_smart_bulb_mode", ["light.aa49bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started49 = time.monotonic()
    world, response = await run(
        text, inputs49, setup49, timeout=120,
        run_context=core.Context(user_id="user-u", parent_id=None, id="run-manual-49"),
    )
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa49bb_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started49) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post leaves a same-user UI turn-on alone")

    # 50. B3: a deliberate light.turn_on fired directly on the bulb (a
    # call_service event with a foreign context, no state change), with
    # the bulb reporting on later with no context: never turned off.
    async def setup50(hass, world):
        register_vzw31(hass, "aa50bb")
        hass.states.async_set("select.aa50bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa50bb_dimmer", "off")
        hass.states.async_set("light.aa50bb_bulb_1", "off")
        async def fire_direct():
            await asyncio.sleep(40)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa50bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-50", id="auto-direct-50"))
        asyncio.ensure_future(fire_direct())
        world.after(40.5, "light.aa50bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs50 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa50bb_dimmer", "select.aa50bb_smart_bulb_mode", ["light.aa50bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started50 = time.monotonic()
    world, response = await run(text, inputs50, setup50, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa50bb_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started50) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post hears a direct turn_on call")

    # 51. B3: an area target. Firing homeassistant.turn_on on the bulb's
    # area (foreign context) expands to the bulb via area_entities, so it
    # joins deliberate_seen and stays on.
    async def setup51(hass, world):
        register_vzw31(hass, "aa51bb")
        hass.states.async_set("select.aa51bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa51bb_dimmer", "off")
        area = ar.async_get(hass).async_create("Test Lab 51")
        entry = er.async_get(hass).async_get_or_create(
            "light", "test", "area-bulb-uid-51", suggested_object_id="area_bulb_51")
        er.async_get(hass).async_update_entity(entry.entity_id, area_id=area.id)
        hass.states.async_set("light.area_bulb_51", "off")
        async def fire_area():
            await asyncio.sleep(40)
            await hass.services.async_call(
                "homeassistant", "turn_on", {"area_id": area.id},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-51", id="auto-area-51"))
        asyncio.ensure_future(fire_area())
        world.after(40.5, "light.area_bulb_51", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs51 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa51bb_dimmer", "select.aa51bb_smart_bulb_mode", ["light.area_bulb_51"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started51 = time.monotonic()
    world, response = await run(text, inputs51, setup51, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.area_bulb_51").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started51) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post expands an area target")

    # 52. G2: a short post stays far under a step budget (no timeout-0
    # spin). Each absorb iteration executes a handful of logged steps: a
    # 6 s run with 2 s rounds needs a few dozen. 200 leaves wide headroom
    # while catching the old spin (11k+ steps in a 6 s run).
    async def setup52(hass, world):
        register_vzw31(hass, "aa52bb")
        hass.states.async_set("select.aa52bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa52bb_dimmer", "off")
        hass.states.async_set("light.aa52bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs52 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa52bb_dimmer", "select.aa52bb_smart_bulb_mode", ["light.aa52bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 6,
    }
    world, response = await run(text, inputs52, setup52, timeout=30)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa52bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert 0 < world.script_steps < 200, world.script_steps
    ok("post short run stays under the step budget")

    # 53. A turn_on with no target at all is heard without crashing, and
    # excuses nothing: the bulb that reports on afterwards is still
    # restored.
    async def setup53(hass, world):
        register_vzw31(hass, "aa53bb")
        hass.states.async_set("select.aa53bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa53bb_dimmer", "off")
        hass.states.async_set("light.aa53bb_bulb_1", "off")
        async def fire_empty():
            await asyncio.sleep(40)
            await hass.services.async_call(
                "light", "turn_on", {},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-53", id="auto-empty-53"))
        asyncio.ensure_future(fire_empty())
        world.after(40.5, "light.aa53bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs53 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa53bb_dimmer", "select.aa53bb_smart_bulb_mode", ["light.aa53bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started53 = time.monotonic()
    world, response = await run(text, inputs53, setup53, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa53bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert any(
        n == "light.turn_off" and (t - started53) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post ignores a targetless turn_on")

    # 54. entity_id all excuses every target bulb.
    async def setup54(hass, world):
        register_vzw31(hass, "aa54bb")
        hass.states.async_set("select.aa54bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa54bb_dimmer", "off")
        hass.states.async_set("light.aa54bb_bulb_1", "off")
        async def fire_all():
            await asyncio.sleep(40)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "all"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-54", id="auto-all-54"))
        asyncio.ensure_future(fire_all())
        world.after(40.5, "light.aa54bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs54 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa54bb_dimmer", "select.aa54bb_smart_bulb_mode", ["light.aa54bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 60,
    }
    started54 = time.monotonic()
    world, response = await run(text, inputs54, setup54, timeout=120)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa54bb_bulb_1").state == "on"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(
        n == "light.turn_off" and (t - started54) >= 39 for t, n in world.call_times
    ), world.call_times
    ok("post excuses entity_id all")

    # 55. W1: a bulb whose off-report lands after the drain is watched
    # again: rebooting later re-fires the wait and the bulb is turned off
    # within ~1 s, ok true, mask cleared.
    async def setup55(hass, world):
        register_vzw31(hass, "aa55bb")
        hass.states.async_set("select.aa55bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa55bb_dimmer", "off")
        hass.states.async_set("light.aa55bb_bulb_1", "on")
        world.dead.add("light.aa55bb_bulb_1")
        world.after(2.2, "light.aa55bb_bulb_1", "off")

        async def _reboot():
            await asyncio.sleep(10)
            world.dead.discard("light.aa55bb_bulb_1")
            world.set("light.aa55bb_bulb_1", "on")

        world.scheduled.append(asyncio.ensure_future(_reboot()))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs55 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa55bb_dimmer", "select.aa55bb_smart_bulb_mode", ["light.aa55bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    started55 = time.monotonic()
    world, response = await run(text, inputs55, setup55, timeout=40)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa55bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_after55 = [t - started55 for t, n in world.call_times if n == "light.turn_off" and (t - started55) >= 9]
    assert off_after55 and off_after55[0] < 11.5, world.call_times
    ok("post reboot after a late off-report is turned off again")

    # 56. W1, second variant: the first round send is lost (raises) and
    # the bulb only goes off on the second round; a later reboot is still
    # caught, ok true. The reboot waits out the absolute 5 s gap, so its
    # send lands at least 5 s after the previous one.
    async def setup56(hass, world):
        register_vzw31(hass, "aa56bb")
        hass.states.async_set("select.aa56bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa56bb_dimmer", "off")
        hass.states.async_set("light.aa56bb_bulb_1", "on")
        world.raising.add("light.aa56bb_bulb_1")

        async def _unblock():
            while not any(n == "light.turn_off" for _, n in world.call_times):
                await asyncio.sleep(0.05)
            world.raising.discard("light.aa56bb_bulb_1")

        world.scheduled.append(asyncio.ensure_future(_unblock()))

        async def _reboot():
            await asyncio.sleep(12)
            world.set("light.aa56bb_bulb_1", "on")

        world.scheduled.append(asyncio.ensure_future(_reboot()))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs56 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa56bb_dimmer", "select.aa56bb_smart_bulb_mode", ["light.aa56bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    started56 = time.monotonic()
    world, response = await run(text, inputs56, setup56, timeout=40)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa56bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times56 = [t - started56 for t, n in world.call_times if n == "light.turn_off"]
    assert any(5.5 <= t < 8 for t in off_times56), world.call_times
    off_after56 = [t for t in off_times56 if t >= 11]
    assert off_after56 and off_after56[0] < 14, world.call_times
    assert off_after56[0] - off_times56[1] >= 5, off_times56
    ok("post reboot after a lost first send is turned off again")

    # 57. D15: a bulb that reboots three times is turned off every time,
    # ok true, mask cleared. The reboots are spaced past the absolute 5 s
    # gap, so each send lands at least 5 s after the previous one.
    async def setup57(hass, world):
        register_vzw31(hass, "aa57bb")
        hass.states.async_set("select.aa57bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa57bb_dimmer", "off")
        hass.states.async_set("light.aa57bb_bulb_1", "on")
        world.dead.add("light.aa57bb_bulb_1")
        world.after(2.2, "light.aa57bb_bulb_1", "off")

        async def _reboots():
            await asyncio.sleep(8)
            world.dead.discard("light.aa57bb_bulb_1")
            world.set("light.aa57bb_bulb_1", "on")
            await asyncio.sleep(7)
            world.set("light.aa57bb_bulb_1", "on")
            await asyncio.sleep(7)
            world.set("light.aa57bb_bulb_1", "on")

        world.scheduled.append(asyncio.ensure_future(_reboots()))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs57 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa57bb_dimmer", "select.aa57bb_smart_bulb_mode", ["light.aa57bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 32,
    }
    started57 = time.monotonic()
    world, response = await run(text, inputs57, setup57, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa57bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times57 = [t - started57 for t, n in world.call_times if n == "light.turn_off"]
    for lo in (8, 15, 22):
        assert any(lo <= t < lo + 2.5 for t in off_times57), (lo, world.call_times)
    ok("post triple reboot is turned off every time")

    # 58. D15: a dead bulb that stays on gets exactly 2 sends (the two
    # active rounds), then stays quiet — no drain, no resend — with the
    # step count far under budget. Once it reads off and comes back on,
    # the count resets but the 5 s gap is absolute, so it gets 2 more
    # sends and the run still succeeds.
    async def setup58(hass, world):
        register_vzw31(hass, "aa58bb")
        hass.states.async_set("select.aa58bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa58bb_dimmer", "off")
        hass.states.async_set("light.aa58bb_bulb_1", "on")
        world.dead.add("light.aa58bb_bulb_1")

        async def _undie():
            await asyncio.sleep(12)
            world.dead.discard("light.aa58bb_bulb_1")
            world.set("light.aa58bb_bulb_1", "off")
            await asyncio.sleep(2)
            world.set("light.aa58bb_bulb_1", "on")

            async def _off_calls():
                return len([n for _, n in world.call_times if n == "light.turn_off"])

            # The third send turns it back off; on again only once a
            # fresh 5 s gap has passed, for the fourth.
            while await _off_calls() < 3:
                await asyncio.sleep(0.05)
            await asyncio.sleep(6)
            world.set("light.aa58bb_bulb_1", "on")

        world.scheduled.append(asyncio.ensure_future(_undie()))
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs58 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa58bb_dimmer", "select.aa58bb_smart_bulb_mode", ["light.aa58bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 30,
    }
    started58 = time.monotonic()
    world, response = await run(text, inputs58, setup58, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa58bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times58 = [t - started58 for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times58) == 4, world.call_times
    assert 4 <= off_times58[1] - off_times58[0] <= 7, off_times58
    assert off_times58[2] - off_times58[1] >= 5, off_times58
    assert 5 <= off_times58[3] - off_times58[2] <= 9, off_times58
    assert max(off_times58) - started58 < 28, off_times58
    assert 0 < world.script_steps < 300, world.script_steps
    ok("post dead bulb gets 2 sends, then 2 more after off and on")

    # 32. U7 all-bulbs wave-split test: four multi-bulb switches (4, 4, 3,
    # 3 bulbs, all read off with 1-bit groups) each restore alone: no wave
    # goes over the cap.
    bulb_counts32 = [4, 4, 3, 3]
    tags32 = [f"mm{i:02d}33xy" for i in range(1, 5)]
    groups32 = ["1000", "0001", "101", "010"]

    async def setup32(hass, world):
        for tag, n, group in zip(tags32, bulb_counts32, groups32):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
            hass.states.async_set(f"light.{tag}_dimmer", "off")
            for i in range(1, n + 1):
                hass.states.async_set(f"light.{tag}_bulb_{i}", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};{','.join(groups32)}")

    inputs32 = {
        "phase": "post",
        "switches": switches_input([
            (f"light.{tag}_dimmer", f"select.{tag}_smart_bulb_mode",
             [f"light.{tag}_bulb_{i}" for i in range(1, n + 1)])
            for tag, n in zip(tags32, bulb_counts32)
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "restore_stagger_seconds": 3,
        "post_deadline_seconds": 12,
    }
    world, response = await run(text, inputs32, setup32, timeout=90)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    for tag in tags32:
        assert world.hass.states.get(f"select.{tag}_smart_bulb_mode").state == "Enable", tag
    assert world.hass.states.get("input_text.test_mask").state == ""
    on_calls32 = [(t, d) for (t, _n1), (n2, d) in zip(world.call_times, world.calls) if n2 == "homeassistant.turn_on"]
    assert len(on_calls32) == 4, world.calls
    for (_, d), tag in zip(on_calls32, tags32):
        assert as_list(d.get("entity_id")) == [f"light.{tag}_dimmer"], (d, tag)
    for (t0, _), (t1, _) in zip(on_calls32, on_calls32[1:]):
        assert 2.5 <= t1 - t0 <= 5.5, on_calls32
    ok("post splits multi-bulb switches by the wave cap")

    # 33. N1: the deadline cuts the window short of the minimum with a
    # stale-off bulb: ok false, mask kept for a manual re-run.
    async def setup33(hass, world):
        register_vzw31(hass, "nn11oo")
        hass.states.async_set("select.nn11oo_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.nn11oo_dimmer", "off")
        hass.states.async_set("light.nn11oo_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs33 = {
        "phase": "post",
        "switches": switches_input([
            ("light.nn11oo_dimmer", "select.nn11oo_smart_bulb_mode", ["light.nn11oo_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 80,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 25,
        "post_deadline_seconds": 10,
    }
    world, response = await run(text, inputs33, setup33)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.nn11oo_bulb_1"], response
    assert world.hass.states.get("select.nn11oo_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("light.nn11oo_bulb_1").state == "off"
    kept33 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0", kept33), kept33
    ok("post deadline cut short of the minimum fails the unverified bulb")

    # 34. Kept-on switches (1-bit groups, still reading on) are split by
    # the cap too: 3 + 3 bulbs restore in two waves.
    async def setup34(hass, world):
        for tag in ("pp11qq", "rr11ss"):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
            hass.states.async_set(f"light.{tag}_dimmer", "on")
            for i in range(1, 4):
                hass.states.async_set(f"light.{tag}_bulb_{i}", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};111,111")

    inputs34 = {
        "phase": "post",
        "switches": switches_input([
            (f"light.{tag}_dimmer", f"select.{tag}_smart_bulb_mode",
             [f"light.{tag}_bulb_{i}" for i in range(1, 4)])
            for tag in ("pp11qq", "rr11ss")
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 0,
        "restore_stagger_seconds": 3,
    }
    world, response = await run(text, inputs34, setup34)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.pp11qq_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("select.rr11ss_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("input_text.test_mask").state == ""
    on_calls34 = [(t, d) for (t, _n1), (n2, d) in zip(world.call_times, world.calls) if n2 == "homeassistant.turn_on"]
    assert len(on_calls34) == 2, world.calls
    assert as_list(on_calls34[0][1].get("entity_id")) == ["light.pp11qq_dimmer"], on_calls34
    assert as_list(on_calls34[1][1].get("entity_id")) == ["light.rr11ss_dimmer"], on_calls34
    assert on_calls34[1][0] - on_calls34[0][0] >= 2.5, on_calls34
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    ok("post splits kept-on switches by the wave cap")

    # 35. Known limit, pinned not fixed: a bulb that reads stale off past
    # the boot grace plus the minimum window, and only reports on at 25 s
    # (after the run is done), is not caught: ok true, 2 sends, mask
    # cleared. Raise the minimum window for late-reporting bulbs.
    async def setup35(hass, world):
        register_vzw31(hass, "tt11uu")
        hass.states.async_set("select.tt11uu_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.tt11uu_dimmer", "off")
        hass.states.async_set("light.tt11uu_bulb_1", "off")
        world.after(25, "light.tt11uu_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs35 = {
        "phase": "post",
        "switches": switches_input([
            ("light.tt11uu_dimmer", "select.tt11uu_smart_bulb_mode", ["light.tt11uu_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 40,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 10,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs35, setup35, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("input_text.test_mask").state == ""
    off_times35 = [t for t, n in world.call_times if n == "light.turn_off"]
    assert len(off_times35) == 2, world.call_times
    assert 4 <= off_times35[1] - off_times35[0] <= 7, off_times35
    ok("post reports ok when a bulb flips on after the window (known limit)")

    # 60. D15 race 1: a bulb that turns on DURING a slow turn_off call for
    # another bulb is caught by the next level check, within 2.5 s.
    async def setup60(hass, world):
        register_vzw31(hass, "aa60bb")
        hass.states.async_set("select.aa60bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa60bb_dimmer", "off")
        hass.states.async_set("light.aa60bb_bulb_1", "off")
        hass.states.async_set("light.aa60bb_bulb_2", "off")
        world.slow["light.aa60bb_bulb_1"] = 0.3
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")
        world.flipped60 = {}

        async def _flip_a():
            await asyncio.sleep(8)
            world.set("light.aa60bb_bulb_1", "on")

        async def _flip_b():
            while len([n for _, n in world.call_times if n == "light.turn_off"]) < 1:
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.1)
            world.flipped60["t"] = time.monotonic() - started60
            world.set("light.aa60bb_bulb_2", "on")
            while world.hass.states.get("light.aa60bb_bulb_2").state != "off":
                await asyncio.sleep(0.05)
            world.flipped60["off"] = time.monotonic() - started60

        world.scheduled.append(asyncio.ensure_future(_flip_a()))
        world.scheduled.append(asyncio.ensure_future(_flip_b()))

    inputs60 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa60bb_dimmer", "select.aa60bb_smart_bulb_mode",
             ["light.aa60bb_bulb_1", "light.aa60bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 25,
    }
    started60 = time.monotonic()
    world, response = await run(text, inputs60, setup60, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa60bb_bulb_1").state == "off"
    assert world.hass.states.get("light.aa60bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert world.flipped60["off"] - world.flipped60["t"] <= 2.5, world.flipped60
    ok("post bulb turned on mid-send is off within 2.5 s")

    # 61. D15 race 2: a bulb that turns on just after an unrelated-event
    # wake (nothing new to send for) is caught by the next level check,
    # within 2.5 s.
    async def setup61(hass, world):
        register_vzw31(hass, "aa61bb")
        hass.states.async_set("select.aa61bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa61bb_dimmer", "off")
        hass.states.async_set("light.aa61bb_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")
        world.flipped61 = {}

        async def _event_then_flip():
            await asyncio.sleep(8)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.unrelated_xyz"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-61", id="auto-evt-61"))
            await asyncio.sleep(0.3)
            world.flipped61["t"] = time.monotonic() - started61
            world.set("light.aa61bb_bulb_1", "on")
            while world.hass.states.get("light.aa61bb_bulb_1").state != "off":
                await asyncio.sleep(0.05)
            world.flipped61["off"] = time.monotonic() - started61

        world.scheduled.append(asyncio.ensure_future(_event_then_flip()))

    inputs61 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa61bb_dimmer", "select.aa61bb_smart_bulb_mode", ["light.aa61bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 25,
    }
    started61 = time.monotonic()
    world, response = await run(text, inputs61, setup61, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa61bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert world.flipped61["off"] - world.flipped61["t"] <= 2.5, world.flipped61
    ok("post bulb on after an unrelated wake is off within 2.5 s")

    # 62. D15 race 3: a foreign turn_on for a non-target light at the same
    # moment the target reports on does not excuse the target: it is sent
    # in the same pass.
    async def setup62(hass, world):
        register_vzw31(hass, "aa62bb")
        hass.states.async_set("select.aa62bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa62bb_dimmer", "off")
        hass.states.async_set("light.aa62bb_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")
        world.flipped62 = {}

        async def _both():
            await asyncio.sleep(8)
            world.flipped62["t"] = time.monotonic() - started62
            world.set("light.aa62bb_bulb_1", "on")
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.unrelated_xyz"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-62", id="auto-evt-62"))
            while world.hass.states.get("light.aa62bb_bulb_1").state != "off":
                await asyncio.sleep(0.05)
            world.flipped62["off"] = time.monotonic() - started62

        world.scheduled.append(asyncio.ensure_future(_both()))

    inputs62 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa62bb_dimmer", "select.aa62bb_smart_bulb_mode", ["light.aa62bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 25,
    }
    started62 = time.monotonic()
    world, response = await run(text, inputs62, setup62, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa62bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert world.flipped62["off"] - world.flipped62["t"] <= 2.5, world.flipped62
    ok("post simultaneous foreign turn_on does not excuse the target")

    # 63. D15 race 4: a bulb that flips on mid-iteration (after the check
    # ran, while the script is between observable actions) is caught by
    # the next check, within 2.5 s.
    async def setup63(hass, world):
        register_vzw31(hass, "aa63bb")
        hass.states.async_set("select.aa63bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa63bb_dimmer", "off")
        hass.states.async_set("light.aa63bb_bulb_1", "off")
        hass.states.async_set("light.aa63bb_bulb_2", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")
        world.flipped63 = {}

        async def _flips():
            await asyncio.sleep(8)
            world.set("light.aa63bb_bulb_1", "on")
            while len([n for _, n in world.call_times if n == "light.turn_off"]) < 1:
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.5)
            world.flipped63["t"] = time.monotonic() - started63
            world.set("light.aa63bb_bulb_2", "on")
            while world.hass.states.get("light.aa63bb_bulb_2").state != "off":
                await asyncio.sleep(0.05)
            world.flipped63["off"] = time.monotonic() - started63

        world.scheduled.append(asyncio.ensure_future(_flips()))

    inputs63 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa63bb_dimmer", "select.aa63bb_smart_bulb_mode",
             ["light.aa63bb_bulb_1", "light.aa63bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 25,
    }
    started63 = time.monotonic()
    world, response = await run(text, inputs63, setup63, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa63bb_bulb_1").state == "off"
    assert world.hass.states.get("light.aa63bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert world.flipped63["off"] - world.flipped63["t"] <= 2.5, world.flipped63
    ok("post bulb flipped mid-iteration is off within 2.5 s")

    # 64. D15 step budget: a quiet 20 s watch runs about ten 2 s passes,
    # far under the step budget — no timeout-0 spin, no burst of sends.
    async def setup64(hass, world):
        register_vzw31(hass, "aa64bb")
        hass.states.async_set("select.aa64bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa64bb_dimmer", "off")
        hass.states.async_set("light.aa64bb_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs64 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa64bb_dimmer", "select.aa64bb_smart_bulb_mode", ["light.aa64bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 1,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    started64 = time.monotonic()
    world, response = await run(text, inputs64, setup64, timeout=40)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert 15 <= time.monotonic() - started64 < 30, "watch did not run to the deadline"
    assert 0 < world.script_steps < 150, world.script_steps
    ok("post quiet 20 s watch stays under the step budget")

    # 65. D15: precautionary round sends to an off-reading bulb leave no
    # record, so with bulb_round_seconds 2 a bulb that turns on just after
    # the rounds go quiet is sent by the next watch pass, within 2.5 s —
    # not held until 5 s after the last blind send.
    async def setup65(hass, world):
        register_vzw31(hass, "aa65bb")
        hass.states.async_set("select.aa65bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa65bb_dimmer", "off")
        hass.states.async_set("light.aa65bb_bulb_1", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")
        world.flipped65 = {}

        async def _flip_when_quiet():
            while len([n for _, n in world.call_times if n == "light.turn_off"]) < 3:
                await asyncio.sleep(0.05)
            last = len([n for _, n in world.call_times if n == "light.turn_off"])
            quiet_for = 0.0
            while quiet_for < 2.5:
                await asyncio.sleep(0.05)
                now = len([n for _, n in world.call_times if n == "light.turn_off"])
                quiet_for = quiet_for + 0.05 if now == last else 0.0
                last = now
            world.flipped65["t"] = time.monotonic() - started65
            world.set("light.aa65bb_bulb_1", "on")
            while world.hass.states.get("light.aa65bb_bulb_1").state != "off":
                await asyncio.sleep(0.05)
            world.flipped65["off"] = time.monotonic() - started65

        world.scheduled.append(asyncio.ensure_future(_flip_when_quiet()))

    inputs65 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa65bb_dimmer", "select.aa65bb_smart_bulb_mode", ["light.aa65bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 10,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 30,
    }
    started65 = time.monotonic()
    world, response = await run(text, inputs65, setup65, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa65bb_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert world.flipped65["off"] - world.flipped65["t"] <= 2.5, world.flipped65
    ok("post blind round sends do not hold a freshly-on bulb")

    # 66. D16: the start delay holds the first switch command, is measured
    # from run_start (entity wait 2 s + delay 5 s -> ~5 s total, not 7 s),
    # and a paddle used during the hold counts as wall_on / wall_off.
    async def setup66(hass, world):
        register_vzw31(hass, "aa66bb")
        hass.states.async_set("select.aa66bb_smart_bulb_mode", "unavailable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa66bb_dimmer", "on")
        hass.states.async_set("light.aa66bb_bulb_1", "off")
        world.after(2.0, "select.aa66bb_smart_bulb_mode", "Disable")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs66 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa66bb_dimmer", "select.aa66bb_smart_bulb_mode", ["light.aa66bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 12,
        "switch_start_delay_seconds": 5,
    }
    started66 = time.monotonic()
    world, response = await run(text, inputs66, setup66, timeout=30)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.aa66bb_smart_bulb_mode").state == "Enable"
    first_device = min(
        t for t, n in world.call_times if n != "input_text.set_value")
    assert 4.5 <= first_device - started66 < 6.5, world.call_times
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post start delay holds from run_start after entity wait")

    # 66b. F6: a paddle used during the hold counts as wall_on (left on)
    # and wall_off (turned off).
    async def setup66_wall_on(hass, world):
        register_vzw31(hass, "aa66cb")
        hass.states.async_set("select.aa66cb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa66cb_dimmer", "off")
        hass.states.async_set("light.aa66cb_bulb_1", "off")
        world.after(1.0, "light.aa66cb_dimmer", "on")
        world.after(1.0, "light.aa66cb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs66_wall = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa66cb_dimmer", "select.aa66cb_smart_bulb_mode", ["light.aa66cb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 12,
        "switch_start_delay_seconds": 3,
    }
    world, response = await run(text, inputs66_wall, setup66_wall_on, timeout=30)
    assert response["ok"] is True, response
    assert world.hass.states.get("light.aa66cb_bulb_1").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls

    async def setup66_wall_off(hass, world):
        register_vzw31(hass, "aa66cb")
        hass.states.async_set("select.aa66cb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa66cb_dimmer", "on")
        hass.states.async_set("light.aa66cb_bulb_1", "on")
        world.after(1.0, "light.aa66cb_dimmer", "off")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    world, response = await run(text, inputs66_wall, setup66_wall_off, timeout=30)
    assert response["ok"] is True, response
    assert world.hass.states.get("light.aa66cb_bulb_1").state == "off"
    assert any(n == "light.turn_off" for n, _ in world.calls), world.calls
    ok("post paddle used during start delay counts as wall_on and wall_off")

    # 67. D17 + F4: a dead-node switch is skipped in the wave, then
    # pinged and re-sent in retry and recovers.
    async def setup67(hass, world):
        register_vzw31(hass, "aa67bb")
        hass.states.async_set("select.aa67bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa67bb_dimmer", "on")
        # A 1-bit bulb keeps the bulb phase out of the way: the retry is
        # what this test times, and the deadline stays a pure budget.
        hass.states.async_set("light.aa67bb_bulb_1", "unavailable")
        node_id, _ = register_node_and_ping(hass, "aa67bb", node_state="dead")
        world.raising.add("select.aa67bb_smart_bulb_mode")
        arm_ping_button(hass, world, "select.aa67bb_smart_bulb_mode", node_id)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs67 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa67bb_dimmer", "select.aa67bb_smart_bulb_mode", ["light.aa67bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 120,
        "switch_retry_seconds": 20,
        "switch_retry_interval_seconds": 3,
    }
    world, response = await run(text, inputs67, setup67, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.aa67bb_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("sensor.aa67bb_node_status").state == "alive"
    assert any(n == "button.press" for n, _ in world.calls), world.calls
    select_sends = [d for n, d in world.calls
                    if n == "select.select_option"
                    and "select.aa67bb_smart_bulb_mode" in as_list(d.get("entity_id"))]
    # Wave skipped the dead node, so only the retry sent select_option.
    assert len(select_sends) == 1, world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post ping plus retry recovers a stuck switch (dead node skipped in wave)")

    # 68. D17 + F6: a switch that never recovers ends in failed and the
    # mask is kept. The node stays dead after ping, so both power and
    # select sends are skipped every pass.
    async def setup68(hass, world):
        register_vzw31(hass, "aa68bb")
        hass.states.async_set("select.aa68bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa68bb_dimmer", "off")
        hass.states.async_set("light.aa68bb_bulb_1", "unavailable")
        node_id, _ = register_node_and_ping(hass, "aa68bb", node_state="dead")
        world.dead.add("select.aa68bb_smart_bulb_mode")
        arm_ping_button(hass, world, None, None)

    async def _mask68(hass, world):
        await setup68(hass, world)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs68 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa68bb_dimmer", "select.aa68bb_smart_bulb_mode", ["light.aa68bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 145,
        "switch_retry_seconds": 12,
        "switch_retry_interval_seconds": 3,
    }
    started68 = time.monotonic()
    world, response = await run(text, inputs68, _mask68, timeout=90)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.aa68bb_dimmer"], response
    kept68 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;1", kept68), kept68
    presses68 = [t for t, n in world.call_times if n == "button.press"]
    assert len(presses68) >= 2, world.call_times
    assert not any(n in ("homeassistant.turn_on", "select.select_option")
                   for n, _ in world.calls), world.calls
    assert time.monotonic() - started68 < 40, "retry overruns its budget"
    ok("post still-dead node after ping skips power/select sends and fails")

    # 69. P3 + F6: (a) a switch that already reads SBM is never re-sent,
    # and a dead node whose select reads SBM is not stuck and not failed;
    # (b) a switch out of SBM near the deadline hits the budget guard so
    # its retry send is skipped and the switch is failed.
    async def setup69(hass, world):
        register_vzw31(hass, "aa69bb")
        hass.states.async_set("select.aa69bb_smart_bulb_mode", "Enable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa69bb_dimmer", "on")
        register_node_and_ping(hass, "aa69bb", node_state="dead")

    async def _mask69(hass, world):
        await setup69(hass, world)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs69 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa69bb_dimmer", "select.aa69bb_smart_bulb_mode", []),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs69, _mask69, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("input_text.test_mask").state == ""
    assert [n for n, _ in world.calls if n != "input_text.set_value"] == [], world.calls
    ok("post never re-sends a switch already in SBM")

    # 69b. F6: switch out of SBM near the deadline (inner rs_reserve guard
    # stops pass mid-way: switch 1 runs, switch 2's retry send is skipped
    # and switch 2 is failed).
    async def setup69b(hass, world):
        register_vzw31(hass, "aa69cb")
        hass.states.async_set("select.aa69cb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa69cb_dimmer", "on")
        register_vzw31(hass, "cc69dd")
        hass.states.async_set("select.cc69dd_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.cc69dd_dimmer", "on")
        n1, _ = register_node_and_ping(hass, "aa69cb", node_state="dead")
        register_node_and_ping(hass, "cc69dd", node_state="dead")
        # Switch 1 recovers slowly (~3 s), eating the remaining budget so
        # switch 2 hits the inner rs_reserve guard (retry_stop = 1).
        async def _press69b(call):
            world.calls.append(("button.press", dict(call.data)))
            world.call_times.append((time.monotonic(), "button.press"))
            world.after(2.5, n1, "alive")
        hass.services.async_register("button", "press", _press69b)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1,1")

    inputs69b = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa69cb_dimmer", "select.aa69cb_smart_bulb_mode", ["light.aa69cb_bulb_1"]),
            ("light.cc69dd_dimmer", "select.cc69dd_smart_bulb_mode", ["light.cc69dd_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 69,
        "switch_retry_seconds": 30,
        "switch_retry_interval_seconds": 3,
    }
    world, response = await run(text, inputs69b, setup69b, timeout=60)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.cc69dd_dimmer"], response
    assert world.hass.states.get("select.aa69cb_smart_bulb_mode").state == "Enable"
    assert world.hass.states.get("select.cc69dd_smart_bulb_mode").state == "Disable"
    # Switch 2 was never pinged or sent select_option because of the guard.
    assert not any(
        n == "button.press" and "button.cc69dd_ping" in as_list(d.get("entity_id"))
        for n, d in world.calls
    ), world.calls
    assert not any(
        n == "select.select_option" and "select.cc69dd_smart_bulb_mode" in as_list(d.get("entity_id"))
        for n, d in world.calls
    ), world.calls
    ok("post retry budget guard skips out-of-SBM switch near deadline and fails it")

    # 69c. Budget re-check in rs_send_ok after ping wait: a slow ping pushes
    # elapsed time past the post-ping reserve, so power and select sends are
    # skipped and the switch ends up failed.
    async def setup69c(hass, world):
        register_vzw31(hass, "aa69db")
        hass.states.async_set("select.aa69db_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa69db_dimmer", "off")
        hass.states.async_set("light.aa69db_bulb_1", "unavailable")
        n1, _ = register_node_and_ping(hass, "aa69db", node_state="dead")

        async def _press69c(call):
            world.calls.append(("button.press", dict(call.data)))
            world.call_times.append((time.monotonic(), "button.press"))
            await asyncio.sleep(8.5)
            world.set(n1, "alive")

        hass.services.async_register("button", "press", _press69c)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs69c = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa69db_dimmer", "select.aa69db_smart_bulb_mode", ["light.aa69db_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 130,
        "switch_retry_seconds": 30,
        "switch_retry_interval_seconds": 3,
    }
    world, response = await run(text, inputs69c, setup69c, timeout=60)
    assert response["ok"] is False, response
    assert response["failed"] == ["light.aa69db_dimmer"], response
    assert world.hass.states.get("select.aa69db_smart_bulb_mode").state == "Disable"
    assert not any(
        n in ("homeassistant.turn_on", "select.select_option")
        for n, _ in world.calls
    ), world.calls
    ok("post slow ping triggers rs_send_ok budget re-check and skips sends")

    # 70. P6(c): two slow stuck switches stop the retry early so the bulb
    # minimum window is never cut. The waves eat the budget, the reserve
    # fails on the first switch, and the bulbs still get their rounds.
    async def setup70(hass, world):
        register_vzw31(hass, "aa70bb")
        hass.states.async_set("select.aa70bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa70bb_dimmer", "off")
        hass.states.async_set("light.aa70bb_bulb_1", "on")
        register_vzw31(hass, "cc70dd")
        hass.states.async_set("select.cc70dd_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.cc70dd_dimmer", "off")
        hass.states.async_set("light.cc70dd_bulb_1", "on")
        world.dead.add("select.aa70bb_smart_bulb_mode")
        world.dead.add("select.cc70dd_smart_bulb_mode")
        world.slow["light.aa70bb_dimmer"] = 12
        world.slow["light.cc70dd_dimmer"] = 12
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0,0")

    inputs70 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa70bb_dimmer", "select.aa70bb_smart_bulb_mode", ["light.aa70bb_bulb_1"]),
            ("light.cc70dd_dimmer", "select.cc70dd_smart_bulb_mode", ["light.cc70dd_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 60,
        "switch_retry_seconds": 30,
        "switch_retry_interval_seconds": 3,
    }
    world, response = await run(text, inputs70, setup70, timeout=110)
    # Both switches honestly failed, but the bulbs got their rounds: no
    # N1 cut, so the bulbs are off and only the switches are failed.
    assert response["ok"] is False, response
    assert sorted(response["failed"]) == ["light.aa70bb_dimmer", "light.cc70dd_dimmer"], response
    assert world.hass.states.get("light.aa70bb_bulb_1").state == "off"
    assert world.hass.states.get("light.cc70dd_bulb_1").state == "off"
    kept70 = world.hass.states.get("input_text.test_mask").state
    assert re.fullmatch(r"\d+;0,0", kept70), kept70
    # One select send per switch (the wave's): the retry sent nothing.
    select_sends70 = [d for n, d in world.calls if n == "select.select_option"]
    assert len(select_sends70) == 2, world.calls
    ok("post slow stuck switches stop the retry early and keep the bulb window")

    # 71. Q1: the per-switch reserve counts 2 calls, or 1 when the switch
    # already reads on. Off-and-stuck stops the retry where on-and-stuck
    # would proceed, at the same deadline.
    async def setup71a(hass, world):
        register_vzw31(hass, "aa71bb")
        hass.states.async_set("select.aa71bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa71bb_dimmer", "off")
        world.dead.add("select.aa71bb_smart_bulb_mode")
        # The wave's power-on also no-acks, so the switch still reads off
        # at the retry: 2 calls to reserve.
        world.raising.add("light.aa71bb_dimmer")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    async def setup71b(hass, world):
        register_vzw31(hass, "aa71bb")
        hass.states.async_set("select.aa71bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa71bb_dimmer", "on")
        world.dead.add("select.aa71bb_smart_bulb_mode")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs71 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa71bb_dimmer", "select.aa71bb_smart_bulb_mode", ["light.aa71bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 10,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 80,
        "switch_retry_seconds": 9,
        "switch_retry_interval_seconds": 3,
    }
    hass_states = []
    # Off-and-stuck (2 calls to reserve) stops at the wave's send; the
    # twin on-and-stuck run (1 call) proceeds into the retry passes.
    for setup71, want in ((setup71a, "stop"), (setup71b, "go")):
        world, response = await run(text, inputs71, setup71, timeout=120)
        assert response["ok"] is False, response
        assert response["failed"] == ["light.aa71bb_dimmer"], response
        sends = [d for n, d in world.calls
                 if n == "select.select_option"
                 and "select.aa71bb_smart_bulb_mode" in as_list(d.get("entity_id"))]
        if want == "stop":
            assert len(sends) == 1, world.calls
        else:
            assert len(sends) > 1, world.calls
        hass_states.append(world.hass.states.get("input_text.test_mask").state)
    assert all(re.fullmatch(r"\d+;1", m) for m in hass_states), hass_states
    ok("post retry reserve counts one call for an on switch, two otherwise")

    # 72. P6(d) + F4: the ping wait also waits for the select to leave
    # unavailable. The wave skips the dead node, and the first select send
    # only goes out once the select reads a real option again.
    async def setup72(hass, world):
        register_vzw31(hass, "aa72bb")
        hass.states.async_set("select.aa72bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa72bb_dimmer", "on")
        # A 1-bit bulb keeps the bulb phase out of the way, as in test 67.
        hass.states.async_set("light.aa72bb_bulb_1", "unavailable")
        node_id, _ = register_node_and_ping(hass, "aa72bb", node_state="dead")

        async def _press72(call):
            world.calls.append(("button.press", dict(call.data)))
            world.call_times.append((time.monotonic(), "button.press"))
            world.set("select.aa72bb_smart_bulb_mode", "unavailable")
            world.after(0.3, node_id, "alive")
            world.after(2.2, "select.aa72bb_smart_bulb_mode", "Disable")

        hass.services.async_register("button", "press", _press72)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs72 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa72bb_dimmer", "select.aa72bb_smart_bulb_mode", ["light.aa72bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 120,
        "switch_retry_seconds": 20,
        "switch_retry_interval_seconds": 3,
    }
    started72 = time.monotonic()
    world, response = await run(text, inputs72, setup72, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("select.aa72bb_smart_bulb_mode").state == "Enable"
    retry_selects = [t - started72 for t, n in world.call_times
                     if n == "select.select_option"]
    # Wave skipped the dead node; retry's send only goes out once the
    # select is readable again.
    assert len(retry_selects) == 1, world.call_times
    assert retry_selects[0] >= 2.2, world.call_times
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post ping wait holds the re-send until the select is readable")

    # 72b. F6 + F2 + F4 + F5: (a) select turns SBM during the ping wait ->
    # no send; (b) call_service during ping wait is captured into early_calls;
    # (c) select turns SBM during settle A -> select send skipped;
    # (d) alive + dead wave sends only to the alive switch in the wave.
    async def setup72b(hass, world):
        register_vzw31(hass, "aa72cb")
        hass.states.async_set("select.aa72cb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa72cb_dimmer", "on")
        hass.states.async_set("light.aa72cb_bulb_1", "off")
        register_vzw31(hass, "cc72dd")
        hass.states.async_set("select.cc72dd_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.cc72dd_dimmer", "on")
        hass.states.async_set("light.cc72dd_bulb_1", "unavailable")
        register_node_and_ping(hass, "aa72cb", node_state="alive")
        node_dead, _ = register_node_and_ping(hass, "cc72dd", node_state="dead")

        async def _press72b(call):
            world.calls.append(("button.press", dict(call.data)))
            world.call_times.append((time.monotonic(), "button.press"))
            # Deliberate turn_on during the ping wait (F2).
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa72cb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-72b", id="auto-72b"))
            world.set("light.aa72cb_bulb_1", "on")
            world.after(0.4, node_dead, "alive")
            world.after(0.4, "select.cc72dd_smart_bulb_mode", "Enable")

        hass.services.async_register("button", "press", _press72b)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0,1")

    inputs72b = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa72cb_dimmer", "select.aa72cb_smart_bulb_mode", ["light.aa72cb_bulb_1"]),
            ("light.cc72dd_dimmer", "select.cc72dd_smart_bulb_mode", ["light.cc72dd_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 5,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 3,
        "bulb_round_seconds": 2,
        "post_deadline_seconds": 120,
        "switch_retry_seconds": 20,
        "switch_retry_interval_seconds": 3,
    }
    world, response = await run(text, inputs72b, setup72b, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    # Only the alive switch got wave sends; the dead switch turned SBM
    # during the ping wait, so it got zero select_option sends.
    assert [
        as_list(d["entity_id"]) for n, d in world.calls if n == "select.select_option"
    ] == [["select.aa72cb_smart_bulb_mode"]], world.calls
    assert world.hass.states.get("light.aa72cb_bulb_1").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    ok("post ping wait listens, wave skips dead node, and SBM-on-ping skips send")

    # 72c. F5: select turns SBM during settle A -> retry skips select_option.
    async def setup72c(hass, world):
        register_vzw31(hass, "aa72eb")
        hass.states.async_set("select.aa72eb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa72eb_dimmer", "off")
        hass.states.async_set("light.aa72eb_bulb_1", "unavailable")
        register_node_and_ping(hass, "aa72eb", node_state="alive")
        # Wave power-on fails to turn switch on and select fails in wave;
        # in retry, power-on succeeds and select flips to SBM during settle A.
        world.raising.add("select.aa72eb_smart_bulb_mode")
        orig_calls_seen = {"retry_on": False}

        async def _rec_select(call):
            world.calls.append(("select.select_option", dict(call.data)))
            world.call_times.append((time.monotonic(), "select.select_option"))
            if "select.aa72eb_smart_bulb_mode" in world.raising:
                world.raising.discard("select.aa72eb_smart_bulb_mode")
                raise HomeAssistantError("Failed to send request: timeout")
            world.set("select.aa72eb_smart_bulb_mode", call.data.get("option"))

        async def _rec_on(call):
            world.calls.append(("homeassistant.turn_on", dict(call.data)))
            world.call_times.append((time.monotonic(), "homeassistant.turn_on"))
            if not orig_calls_seen["retry_on"]:
                orig_calls_seen["retry_on"] = True
                # Wave power-on leaves switch off so retry runs turn_on + settle A.
                return
            world.set("light.aa72eb_dimmer", "on")
            world.after(0.15, "select.aa72eb_smart_bulb_mode", "Enable")

        hass.services.async_register("select", "select_option", _rec_select)
        hass.services.async_register("homeassistant", "turn_on", _rec_on)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1")

    inputs72c = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa72eb_dimmer", "select.aa72eb_smart_bulb_mode", ["light.aa72eb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 500,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 200,
        "switch_retry_seconds": 20,
        "switch_retry_interval_seconds": 3,
    }
    world, response = await run(text, inputs72c, setup72c, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    # Only the wave's select_option ran; retry skipped select_option after settle A.
    select_calls72c = [d for n, d in world.calls if n == "select.select_option"]
    assert len(select_calls72c) == 1, world.calls
    ok("post retry re-reads select after settle A and skips send if already SBM")

    # 72d. Wave select list built from wave_live_switches + wave SBM re-read:
    # - Switch A turns SBM during start delay -> wave_live_switches skips it.
    # - Switch B is dead at wave power time and turns alive during wave settle
    #   -> excluded from wave_live_switches so it gets no wave select without
    #   power; handled in retry (power + settle + select).
    # - Switch C is alive at wave power time, gets power, and turns SBM
    #   during wave settle -> wave_live_vzw31 re-reads SBM and skips select.
    async def setup72d(hass, world):
        register_vzw31(hass, "aa72fb")
        hass.states.async_set("select.aa72fb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa72fb_dimmer", "off")
        hass.states.async_set("light.aa72fb_bulb_1", "unavailable")
        register_node_and_ping(hass, "aa72fb", node_state="alive")

        register_vzw31(hass, "cc72gg")
        hass.states.async_set("select.cc72gg_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.cc72gg_dimmer", "off")
        hass.states.async_set("light.cc72gg_bulb_1", "unavailable")
        node_b, _ = register_node_and_ping(hass, "cc72gg", node_state="dead")

        register_vzw31(hass, "ee72hh")
        hass.states.async_set("select.ee72hh_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.ee72hh_dimmer", "off")
        hass.states.async_set("light.ee72hh_bulb_1", "unavailable")
        register_node_and_ping(hass, "ee72hh", node_state="alive")

        # Switch A becomes SBM during switch_start_delay_seconds (1 s).
        world.after(0.4, "select.aa72fb_smart_bulb_mode", "Enable")

        async def _turn_on_72d(call):
            world.calls.append(("homeassistant.turn_on", dict(call.data)))
            world.call_times.append((time.monotonic(), "homeassistant.turn_on"))
            for eid in as_list(call.data.get("entity_id")):
                world.set(eid, "on", context=call.context)
                if eid == "light.ee72hh_dimmer":
                    # During wave settle: Switch B becomes alive, Switch C becomes SBM.
                    world.after(0.1, node_b, "alive")
                    world.after(0.15, "select.ee72hh_smart_bulb_mode", "Enable")

        hass.services.async_register("homeassistant", "turn_on", _turn_on_72d)
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};1,1,1")

    inputs72d = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa72fb_dimmer", "select.aa72fb_smart_bulb_mode", ["light.aa72fb_bulb_1"]),
            ("light.cc72gg_dimmer", "select.cc72gg_smart_bulb_mode", ["light.cc72gg_bulb_1"]),
            ("light.ee72hh_dimmer", "select.ee72hh_smart_bulb_mode", ["light.ee72hh_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 500,
        "bulb_wait_seconds": 3,
        "bulb_boot_grace_seconds": 0,
        "bulb_min_window_seconds": 0,
        "post_deadline_seconds": 180,
        "switch_start_delay_seconds": 1,
        "switch_retry_seconds": 20,
        "switch_retry_interval_seconds": 3,
        "max_bulbs_per_wave": 4,
    }
    world, response = await run(text, inputs72d, setup72d, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert [
        as_list(d["entity_id"]) for n, d in world.calls if n == "homeassistant.turn_on"
    ] == [["light.ee72hh_dimmer"], ["light.cc72gg_dimmer"]], world.calls
    assert [
        as_list(d["entity_id"]) for n, d in world.calls if n == "select.select_option"
    ] == [["select.cc72gg_smart_bulb_mode"]], world.calls
    for ms in (
        "select.aa72fb_smart_bulb_mode",
        "select.cc72gg_smart_bulb_mode",
        "select.ee72hh_smart_bulb_mode",
    ):
        assert world.hass.states.get(ms).state == "Enable", ms
    ok("post wave selects built from wave_live_switches and re-read SBM state")

    # 73. D18(a): a turn_on to an already-on bulb is a reaffirm, not a
    # deliberate turn-on — the bulb is still turned off.
    async def setup73(hass, world):
        register_vzw31(hass, "aa73bb")
        hass.states.async_set("select.aa73bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa73bb_dimmer", "off")
        hass.states.async_set("light.aa73bb_bulb_1", "on")
        async def fire_reaffirm():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa73bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-73", id="auto-reaffirm-73"))
        asyncio.ensure_future(fire_reaffirm())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs73 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa73bb_dimmer", "select.aa73bb_smart_bulb_mode", ["light.aa73bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs73, setup73, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa73bb_bulb_1").state == "off"
    assert any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post reaffirm turn_on to an already-on bulb still turns it off")

    # 74. D18(a) + P6(a): a homeassistant.turn_on to an off bulb is
    # deliberate even though ZHA only writes the on-report afterwards.
    async def setup74(hass, world):
        register_vzw31(hass, "aa74bb")
        hass.states.async_set("select.aa74bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa74bb_dimmer", "off")
        hass.states.async_set("light.aa74bb_bulb_1", "off")
        async def fire_then_report():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "homeassistant", "turn_on", {"entity_id": "light.aa74bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-74", id="auto-ha-74"))
        asyncio.ensure_future(fire_then_report())
        world.after(2.05, "light.aa74bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs74 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa74bb_dimmer", "select.aa74bb_smart_bulb_mode", ["light.aa74bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs74, setup74, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa74bb_bulb_1").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post homeassistant.turn_on to an off bulb is deliberate")

    # 75. D22: a turn_on to a group that reads off classifies per member —
    # the off member is deliberate and stays on, the already-on member is
    # a reaffirm and is turned off.
    async def setup75(hass, world):
        register_vzw31(hass, "aa75bb")
        hass.states.async_set("select.aa75bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa75bb_dimmer", "off")
        hass.states.async_set("light.aa75bb_bulb_1", "off")
        hass.states.async_set("light.aa75bb_bulb_2", "on")
        hass.states.async_set(
            "light.test_grp_75", "off",
            {"group_entities": ["light.aa75bb_bulb_1", "light.aa75bb_bulb_2"]},
        )
        async def fire_group():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_75"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-75", id="auto-grp-75"))
        asyncio.ensure_future(fire_group())
        world.after(2.5, "light.aa75bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs75 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa75bb_dimmer", "select.aa75bb_smart_bulb_mode",
             ["light.aa75bb_bulb_1", "light.aa75bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs75, setup75, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa75bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa75bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post group turn_on classifies each member on its own state")

    # 76. P6(a): a toggle to an off bulb is deliberate (it is about to
    # turn on), so the bulb stays on once it reports.
    async def setup76(hass, world):
        register_vzw31(hass, "aa76bb")
        hass.states.async_set("select.aa76bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa76bb_dimmer", "off")
        hass.states.async_set("light.aa76bb_bulb_1", "off")
        async def fire_toggle():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "toggle", {"entity_id": "light.aa76bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-76", id="auto-toggle-76"))
        asyncio.ensure_future(fire_toggle())
        world.after(2.5, "light.aa76bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs76 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa76bb_dimmer", "select.aa76bb_smart_bulb_mode", ["light.aa76bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs76, setup76, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa76bb_bulb_1").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post toggle to an off bulb is deliberate")

    # 77. P6(a): a toggle that changes nothing on an already-on bulb is
    # neither deliberate nor a reaffirm — the bulb is turned off.
    async def setup77(hass, world):
        register_vzw31(hass, "aa77bb")
        hass.states.async_set("select.aa77bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa77bb_dimmer", "off")
        hass.states.async_set("light.aa77bb_bulb_1", "on")
        async def fire_toggle():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "toggle", {"entity_id": "light.aa77bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-77", id="auto-toggle-77"))
        asyncio.ensure_future(fire_toggle())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs77 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa77bb_dimmer", "select.aa77bb_smart_bulb_mode", ["light.aa77bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs77, setup77, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa77bb_bulb_1").state == "off"
    assert any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post toggle that changes nothing on an on bulb still turns it off")

    # 78. D18(b): an attribute-only write carrying a captured reaffirm
    # context is not deliberate — the bulb is turned off.
    async def setup78(hass, world):
        register_vzw31(hass, "aa78bb")
        hass.states.async_set("select.aa78bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa78bb_dimmer", "off")
        hass.states.async_set("light.aa78bb_bulb_1", "on", {"brightness": 100})
        reaffirm_ctx = core.Context(
            user_id="auto-user", parent_id="auto-run-78", id="auto-reaffirm-78")

        async def fire_then_touch():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa78bb_bulb_1"},
                blocking=True, context=reaffirm_ctx)
            await asyncio.sleep(0.3)
            world.set("light.aa78bb_bulb_1", "on", {"brightness": 101},
                      context=reaffirm_ctx)

        asyncio.ensure_future(fire_then_touch())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs78 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa78bb_dimmer", "select.aa78bb_smart_bulb_mode", ["light.aa78bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs78, setup78, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa78bb_bulb_1").state == "off"
    assert any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post attribute write on a captured reaffirm context is not deliberate")

    # 79. P6(b): a deliberate group off-to-on followed by an attribute
    # write during the rounds stays deliberate through the group path.
    async def setup79(hass, world):
        register_vzw31(hass, "aa79bb")
        hass.states.async_set("select.aa79bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa79bb_dimmer", "off")
        hass.states.async_set("light.aa79bb_bulb_1", "off")
        hass.states.async_set(
            "light.test_grp_79", "off",
            {"group_entities": ["light.aa79bb_bulb_1"]},
        )
        group_ctx = core.Context(
            user_id="auto-user", parent_id="auto-run-79", id="auto-grp-79")

        world.t79_on = None
        async def group_on_then_touch():
            await asyncio.sleep(7)
            world.t79_on = time.monotonic()
            world.set("light.test_grp_79", "on",
                      {"group_entities": ["light.aa79bb_bulb_1"]},
                      context=group_ctx)
            world.set("light.aa79bb_bulb_1", "on")
            await asyncio.sleep(0.5)
            world.set("light.test_grp_79", "on",
                      {"group_entities": ["light.aa79bb_bulb_1"], "brightness": 101},
                      context=group_ctx)

        asyncio.ensure_future(group_on_then_touch())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs79 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa79bb_dimmer", "select.aa79bb_smart_bulb_mode", ["light.aa79bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 25,
    }
    world, response = await run(text, inputs79, setup79, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa79bb_bulb_1").state == "on"
    assert world.t79_on is not None
    assert not any(n == "light.turn_off" and t >= world.t79_on for t, n in world.call_times), world.call_times
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post group off-to-on plus attribute write stays deliberate")

    # 80. Q5: a group reaffirm heard during the boot grace (early_calls)
    # does not excuse the boot-on bulbs — they are turned off.
    async def setup80(hass, world):
        register_vzw31(hass, "aa80bb")
        hass.states.async_set("select.aa80bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa80bb_dimmer", "off")
        hass.states.async_set("light.aa80bb_bulb_1", "on")
        hass.states.async_set("light.aa80bb_bulb_2", "on")
        hass.states.async_set(
            "light.test_grp_80", "on",
            {"group_entities": ["light.aa80bb_bulb_1", "light.aa80bb_bulb_2"]},
        )
        grp_ctx80 = core.Context(
            user_id="auto-user", parent_id="auto-run-80", id="auto-grp-80")
        async def fire_group_reaffirm():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_80"},
                blocking=True, context=grp_ctx80)
            # Group state carries the reaffirm context into Round 1 (Q5).
            world.set(
                "light.test_grp_80", "on",
                {"group_entities": ["light.aa80bb_bulb_1", "light.aa80bb_bulb_2"],
                 "brightness": 120},
                context=grp_ctx80,
            )
        asyncio.ensure_future(fire_group_reaffirm())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs80 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa80bb_dimmer", "select.aa80bb_smart_bulb_mode",
             ["light.aa80bb_bulb_1", "light.aa80bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs80, setup80, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa80bb_bulb_1").state == "off"
    assert world.hass.states.get("light.aa80bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post group reaffirm heard during grace does not excuse boot-on bulbs")

    # 81. Q5: a mixed group reaffirm with an unavailable sibling leaves
    # the sibling unexcused — it is turned off once it boots on.
    async def setup81(hass, world):
        register_vzw31(hass, "aa81bb")
        hass.states.async_set("select.aa81bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa81bb_dimmer", "off")
        hass.states.async_set("light.aa81bb_bulb_1", "on")
        hass.states.async_set("light.aa81bb_bulb_2", "unavailable")
        hass.states.async_set(
            "light.test_grp_81", "on",
            {"group_entities": ["light.aa81bb_bulb_1", "light.aa81bb_bulb_2"]},
        )
        async def fire_group_reaffirm():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_81"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-81", id="auto-grp-81"))
        asyncio.ensure_future(fire_group_reaffirm())
        world.after(10, "light.aa81bb_bulb_2", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs81 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa81bb_dimmer", "select.aa81bb_smart_bulb_mode",
             ["light.aa81bb_bulb_1", "light.aa81bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 20,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 10,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 30,
    }
    world, response = await run(text, inputs81, setup81, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa81bb_bulb_1").state == "off"
    assert world.hass.states.get("light.aa81bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post mixed reaffirm leaves an unavailable sibling unexcused")

    # 82. Q5: a reaffirm heard during a wave stagger is captured — the
    # bulb is turned off, not excused by the later round-listen.
    async def setup82(hass, world):
        for tag, sw in (("aa82bb", "light.aa82bb_dimmer"),
                        ("cc82dd", "light.cc82dd_dimmer")):
            register_vzw31(hass, tag)
            hass.states.async_set(f"select.{tag}_smart_bulb_mode", "Disable",
                                  {"options": VZW31_OPTS})
            hass.states.async_set(sw, "off")
        for b in ("light.aa82bb_bulb_1", "light.aa82bb_bulb_2",
                  "light.aa82bb_bulb_3",
                  "light.cc82dd_bulb_1", "light.cc82dd_bulb_2",
                  "light.cc82dd_bulb_3"):
            hass.states.async_set(b, "on")
        async def fire_during_stagger():
            await asyncio.sleep(1.5)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.cc82dd_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-82", id="auto-reaffirm-82"))
        asyncio.ensure_future(fire_during_stagger())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};000,000")

    inputs82 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa82bb_dimmer", "select.aa82bb_smart_bulb_mode",
             ["light.aa82bb_bulb_1", "light.aa82bb_bulb_2", "light.aa82bb_bulb_3"]),
            ("light.cc82dd_dimmer", "select.cc82dd_smart_bulb_mode",
             ["light.cc82dd_bulb_1", "light.cc82dd_bulb_2", "light.cc82dd_bulb_3"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 1,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 25,
        "restore_stagger_seconds": 3,
        "max_bulbs_per_wave": 4,
    }
    world, response = await run(text, inputs82, setup82, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.cc82dd_bulb_1").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post reaffirm heard during a wave stagger is still captured")

    # 83. P6(e): a heard deliberate turn_on stays deliberate across
    # round boundaries and timeout wakes — the bulb is never turned off.
    async def setup83(hass, world):
        register_vzw31(hass, "aa83bb")
        hass.states.async_set("select.aa83bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa83bb_dimmer", "off")
        hass.states.async_set("light.aa83bb_bulb_1", "off")
        async def fire_once():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa83bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-83", id="auto-once-83"))
        asyncio.ensure_future(fire_once())
        world.after(2.5, "light.aa83bb_bulb_1", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};0")

    inputs83 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa83bb_dimmer", "select.aa83bb_smart_bulb_mode", ["light.aa83bb_bulb_1"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs83, setup83, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa83bb_bulb_1").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post heard deliberate turn_on stays deliberate across rounds")

    # 84. P6(a): ZHA writes `on` BEFORE capture evaluates (last_changed >=
    # time_fired) for both turn_on and toggle -> deliberate.
    async def setup84(hass, world):
        register_vzw31(hass, "aa84bb")
        hass.states.async_set("select.aa84bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa84bb_dimmer", "off")
        hass.states.async_set("light.aa84bb_bulb_1", "off")
        hass.states.async_set("light.aa84bb_bulb_2", "off")

        async def _instant_on(call):
            world.calls.append((f"{call.domain}.{call.service}", dict(call.data)))
            world.call_times.append((time.monotonic(), f"{call.domain}.{call.service}"))
            for eid in as_list(call.data.get("entity_id")):
                world.set(eid, "on", context=call.context)

        hass.services.async_register("light", "turn_on", _instant_on)
        hass.services.async_register("light", "toggle", _instant_on)

        async def fire_both():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa84bb_bulb_1"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-84a", id="auto-84a"))
            await hass.services.async_call(
                "light", "toggle", {"entity_id": "light.aa84bb_bulb_2"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-84b", id="auto-84b"))

        asyncio.ensure_future(fire_both())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs84 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa84bb_dimmer", "select.aa84bb_smart_bulb_mode",
             ["light.aa84bb_bulb_1", "light.aa84bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs84, setup84, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa84bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa84bb_bulb_2").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post ZHA on-before-capture is deliberate for turn_on and toggle")

    # 85. P6(b): deliberate group off-to-on + attribute write during boot
    # grace AND during an own slow light.turn_off call stay deliberate.
    async def setup85(hass, world):
        register_vzw31(hass, "aa85bb")
        hass.states.async_set("select.aa85bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa85bb_dimmer", "off")
        hass.states.async_set("light.aa85bb_bulb_1", "off")
        hass.states.async_set("light.aa85bb_bulb_2", "unavailable")
        hass.states.async_set("light.aa85bb_bulb_3", "on")
        world.slow["light.aa85bb_bulb_3"] = 3
        hass.states.async_set(
            "light.test_grp_85a", "off",
            {"group_entities": ["light.aa85bb_bulb_1"]},
        )
        hass.states.async_set(
            "light.test_grp_85b", "off",
            {"group_entities": ["light.aa85bb_bulb_2"]},
        )
        ctx_a = core.Context(user_id="auto-user", parent_id="auto-run-85a", id="auto-grp-85a")
        ctx_b = core.Context(user_id="auto-user", parent_id="auto-run-85b", id="auto-grp-85b")

        async def fire_events():
            # During boot grace (grace = 4 s):
            await asyncio.sleep(1.5)
            world.set("light.test_grp_85a", "on",
                      {"group_entities": ["light.aa85bb_bulb_1"]}, context=ctx_a)
            world.set("light.aa85bb_bulb_1", "on")
            await asyncio.sleep(0.2)
            world.set("light.test_grp_85a", "on",
                      {"group_entities": ["light.aa85bb_bulb_1"], "brightness": 99},
                      context=ctx_a)
            # Wait until Round 1 is inside its 3 s light.turn_off call:
            while not any(n == "light.turn_off" for n, _ in world.calls):
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.5)
            world.set("light.test_grp_85b", "on",
                      {"group_entities": ["light.aa85bb_bulb_2"]}, context=ctx_b)
            world.set("light.aa85bb_bulb_2", "on")
            await asyncio.sleep(0.2)
            world.set("light.test_grp_85b", "on",
                      {"group_entities": ["light.aa85bb_bulb_2"], "brightness": 88},
                      context=ctx_b)

        asyncio.ensure_future(fire_events())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};000")

    inputs85 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa85bb_dimmer", "select.aa85bb_smart_bulb_mode",
             ["light.aa85bb_bulb_1", "light.aa85bb_bulb_2", "light.aa85bb_bulb_3"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 15,
        "bulb_boot_grace_seconds": 4,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 25,
    }
    world, response = await run(text, inputs85, setup85, timeout=60)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa85bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa85bb_bulb_2").state == "on"
    assert world.hass.states.get("light.aa85bb_bulb_3").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post group off-to-on plus attr write stays deliberate in grace and own call")

    # 86. Q4 + watch-loop reaffirm_ctx: (a) homeassistant.turn_on forwarding
    # light.turn_on with the same ctx.id is not deduped away, and (b) a
    # reaffirm + attribute write during the watch loop still turns the
    # late-booting bulb off.
    async def setup86(hass, world):
        register_vzw31(hass, "aa86bb")
        hass.states.async_set("select.aa86bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa86bb_dimmer", "off")
        hass.states.async_set("light.aa86bb_bulb_1", "off")
        hass.states.async_set("light.aa86bb_bulb_2", "off")
        fwd_ctx = core.Context(user_id="auto-user", parent_id="auto-run-86a", id="auto-fwd-86")
        reaf_ctx = core.Context(user_id="auto-user", parent_id="auto-run-86b", id="auto-reaf-86")

        async def _ha_on86(call):
            world.calls.append(("homeassistant.turn_on", dict(call.data)))
            world.call_times.append((time.monotonic(), "homeassistant.turn_on"))
            for eid in as_list(call.data.get("entity_id")):
                if eid == "light.aa86bb_dimmer":
                    world.set(eid, "on", context=call.context)

        hass.services.async_register("homeassistant", "turn_on", _ha_on86)

        async def fire_seq():
            # During grace (grace = 2 s): homeassistant.turn_on on bulb_1,
            # forwarded to light.turn_on with the exact same context id.
            await asyncio.sleep(1.2)
            await hass.services.async_call(
                "homeassistant", "turn_on", {"entity_id": "light.aa86bb_bulb_1"},
                blocking=True, context=fwd_ctx)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa86bb_bulb_1"},
                blocking=True, context=fwd_ctx)
            world.set("light.aa86bb_bulb_1", "on")
            # During watch loop (after active phase ~6.5 s): bulb_2 boots on
            # without context, then gets a reaffirm turn_on + attr touch.
            await asyncio.sleep(8.8)
            world.set("light.aa86bb_bulb_2", "on")
            await asyncio.sleep(0.2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.aa86bb_bulb_2"},
                blocking=True, context=reaf_ctx)
            await asyncio.sleep(0.2)
            world.set("light.aa86bb_bulb_2", "on", {"brightness": 77}, context=reaf_ctx)

        asyncio.ensure_future(fire_seq())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs86 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa86bb_dimmer", "select.aa86bb_smart_bulb_mode",
             ["light.aa86bb_bulb_1", "light.aa86bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 6,
        "bulb_boot_grace_seconds": 2,
        "bulb_min_window_seconds": 4,
        "bulb_round_seconds": 4,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs86, setup86, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa86bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa86bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post forwarded turn_on and watch-loop reaffirm attr touch work cleanly")

    # 87. D22 (F1): ZHA group reaffirm sequence (ZHA group with group_entities,
    # single Zigbee group call, no forwarding) — member A on before the call
    # (so group is on with last_changed < time_fired), member B stale off;
    # later both carry ctx X -> both turned off.
    async def setup87(hass, world):
        register_vzw31(hass, "aa87bb")
        hass.states.async_set("select.aa87bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa87bb_dimmer", "off")
        hass.states.async_set("light.aa87bb_bulb_1", "on")
        hass.states.async_set("light.aa87bb_bulb_2", "off")
        hass.states.async_set(
            "light.test_grp_87", "on",
            {"group_entities": ["light.aa87bb_bulb_1", "light.aa87bb_bulb_2"]},
        )
        group_reaffirm_ctx = core.Context(
            user_id="auto-user", parent_id="auto-run-87", id="auto-grp-87")

        async def fire_group_reaffirm():
            await asyncio.sleep(2)
            # Automation calls light.turn_on on the already-on ZHA group.
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_87"},
                blocking=True, context=group_reaffirm_ctx)
            # 1 s later, bulb_2 reports on carrying ctx X, and bulb_1 + group
            # also carry ctx X.
            await asyncio.sleep(1.0)
            world.set("light.aa87bb_bulb_1", "on", {"brightness": 120}, context=group_reaffirm_ctx)
            world.set("light.aa87bb_bulb_2", "on", {"brightness": 120}, context=group_reaffirm_ctx)
            world.set(
                "light.test_grp_87", "on",
                {"group_entities": ["light.aa87bb_bulb_1", "light.aa87bb_bulb_2"],
                 "brightness": 120},
                context=group_reaffirm_ctx,
            )

        asyncio.ensure_future(fire_group_reaffirm())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs87 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa87bb_dimmer", "select.aa87bb_smart_bulb_mode",
             ["light.aa87bb_bulb_1", "light.aa87bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 25,
    }
    world, response = await run(text, inputs87, setup87, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa87bb_bulb_1").state == "off"
    assert world.hass.states.get("light.aa87bb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post already-on group reaffirm turns off stale-off member too")

    # 87b. D23: real HA `light: platform: group` forwarding overwrites
    # wait.trigger on the same tick with the forwarded member list; the
    # blueprint matches the member list back to the already-on HA group
    # and classifies both members as reaffirmed.
    async def setup87b(hass, world):
        from homeassistant import setup as ha_setup
        register_vzw31(hass, "aa87cb")
        hass.states.async_set("select.aa87cb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa87cb_dimmer", "off")
        await ha_setup.async_setup_component(
            hass, "light",
            {"light": [{"platform": "group", "name": "test_grp_87b",
                        "entities": ["light.aa87cb_bulb_1", "light.aa87cb_bulb_2"]}]},
        )
        await hass.async_start()
        # Keep HA's real light.turn_on so LightGroup forwards; re-register
        # world's light.turn_off mock so turn_off flips our fake bulb states.
        async def _turn_off_87b(call):
            world.calls.append(("light.turn_off", dict(call.data)))
            world.call_times.append((time.monotonic(), "light.turn_off"))
            for eid in as_list(call.data.get("entity_id")):
                if eid not in world.dead and world.available(eid):
                    world.set(eid, "off", context=call.context)
        hass.services.async_register("light", "turn_off", _turn_off_87b)
        hass.states.async_set("light.aa87cb_bulb_1", "on")
        hass.states.async_set("light.aa87cb_bulb_2", "off")
        await hass.async_block_till_done()
        assert hass.states.get("light.test_grp_87b").state == "on"
        ha_grp_ctx = core.Context(
            user_id=None, parent_id="auto-run-87b", id="auto-ha-grp-87b")

        async def fire_ha_group():
            await asyncio.sleep(2)
            # Call the real HA LightGroup: forwards synchronously to
            # [bulb_1, bulb_2] on the same tick with the same ctx.
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_87b"},
                blocking=True, context=ha_grp_ctx)
            await asyncio.sleep(1.0)
            world.set("light.aa87cb_bulb_1", "on", {"brightness": 120}, context=ha_grp_ctx)
            world.set("light.aa87cb_bulb_2", "on", {"brightness": 120}, context=ha_grp_ctx)

        asyncio.ensure_future(fire_ha_group())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs87b = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa87cb_dimmer", "select.aa87cb_smart_bulb_mode",
             ["light.aa87cb_bulb_1", "light.aa87cb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 25,
    }
    world, response = await run(text, inputs87b, setup87b, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa87cb_bulb_1").state == "off"
    assert world.hass.states.get("light.aa87cb_bulb_2").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post HA light group forwarding matches member list back to reaffirmed group")

    # 88. D22 (F1): a group that is off at capture with all members off ->
    # deliberate, both stay on.
    async def setup88(hass, world):
        register_vzw31(hass, "aa88bb")
        hass.states.async_set("select.aa88bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa88bb_dimmer", "off")
        hass.states.async_set("light.aa88bb_bulb_1", "off")
        hass.states.async_set("light.aa88bb_bulb_2", "off")
        hass.states.async_set(
            "light.test_grp_88", "off",
            {"group_entities": ["light.aa88bb_bulb_1", "light.aa88bb_bulb_2"]},
        )

        async def fire_group_on():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on", {"entity_id": "light.test_grp_88"},
                blocking=True,
                context=core.Context(
                    user_id="auto-user", parent_id="auto-run-88", id="auto-grp-88"))

        asyncio.ensure_future(fire_group_on())
        world.after(2.5, "light.aa88bb_bulb_1", "on")
        world.after(2.5, "light.aa88bb_bulb_2", "on")
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

    inputs88 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa88bb_dimmer", "select.aa88bb_smart_bulb_mode",
             ["light.aa88bb_bulb_1", "light.aa88bb_bulb_2"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 8,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 20,
    }
    world, response = await run(text, inputs88, setup88, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa88bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa88bb_bulb_2").state == "on"
    assert not any(n == "light.turn_off" for n, _ in world.calls), world.calls
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post off group turn_on with all members off stays deliberate")

    # 89. D22 (F1): mixed call [deliberate bulb, already-on group] populates
    # reaffirm_pairs so the deliberate bulb stays on while the group's
    # members (including a stale-off member) are turned off even after
    # carrying the same context.
    async def setup89(hass, world):
        register_vzw31(hass, "aa89bb")
        hass.states.async_set("select.aa89bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
        hass.states.async_set("light.aa89bb_dimmer", "off")
        hass.states.async_set("light.aa89bb_bulb_1", "off")
        hass.states.async_set("light.aa89bb_bulb_2", "on")
        hass.states.async_set("light.aa89bb_bulb_3", "off")
        hass.states.async_set(
            "light.test_grp_89", "on",
            {"group_entities": ["light.aa89bb_bulb_2", "light.aa89bb_bulb_3"]},
        )
        mixed_ctx = core.Context(
            user_id="auto-user", parent_id="auto-run-89", id="auto-mixed-89")

        async def fire_mixed():
            await asyncio.sleep(2)
            await hass.services.async_call(
                "light", "turn_on",
                {"entity_id": ["light.aa89bb_bulb_1", "light.test_grp_89"]},
                blocking=True, context=mixed_ctx)
            await asyncio.sleep(0.5)
            world.set("light.aa89bb_bulb_1", "on", context=mixed_ctx)
            world.set("light.aa89bb_bulb_2", "on", {"brightness": 111}, context=mixed_ctx)
            world.set("light.aa89bb_bulb_3", "on", {"brightness": 111}, context=mixed_ctx)
            world.set(
                "light.test_grp_89", "on",
                {"group_entities": ["light.aa89bb_bulb_2", "light.aa89bb_bulb_3"],
                 "brightness": 111},
                context=mixed_ctx,
            )

        asyncio.ensure_future(fire_mixed())
        import time as _t
        hass.states.async_set("input_text.test_mask", f"{int(_t.time())};000")

    inputs89 = {
        "phase": "post",
        "switches": switches_input([
            ("light.aa89bb_dimmer", "select.aa89bb_smart_bulb_mode",
             ["light.aa89bb_bulb_1", "light.aa89bb_bulb_2", "light.aa89bb_bulb_3"]),
        ]),
        "state_helper": "input_text.test_mask",
        "settle_ms": 100,
        "bulb_wait_seconds": 10,
        "bulb_boot_grace_seconds": 5,
        "bulb_min_window_seconds": 5,
        "bulb_round_seconds": 5,
        "post_deadline_seconds": 25,
    }
    world, response = await run(text, inputs89, setup89, timeout=50)
    assert response["ok"] is True, response
    assert response["failed"] == [], response
    assert world.hass.states.get("light.aa89bb_bulb_1").state == "on"
    assert world.hass.states.get("light.aa89bb_bulb_2").state == "off"
    assert world.hass.states.get("light.aa89bb_bulb_3").state == "off"
    assert world.hass.states.get("input_text.test_mask").state == ""
    ok("post mixed deliberate bulb and already-on group respects reaffirm_pairs")

    # 90. Area call expanding to both a reaffirmed ZHA group and its members
    # (member A on, member B stale off, with member B listed before the
    # group in the area) -> both members are reaffirmed and turned off.
    # Tests both early_fold (during boot grace) and heard (during rounds).
    for label90, delay90 in (("early_fold", 2.0), ("heard", 6.0)):
        async def setup90(hass, world, _delay=delay90):
            register_vzw31(hass, "aa90bb")
            hass.states.async_set("select.aa90bb_smart_bulb_mode", "Disable", {"options": VZW31_OPTS})
            hass.states.async_set("light.aa90bb_dimmer", "off")
            area90 = ar.async_get(hass).async_create("Test Area 90")
            ent_reg = er.async_get(hass)
            e_b2 = ent_reg.async_get_or_create(
                "light", "test", "aa90bb_bulb_2_uid", suggested_object_id="aa90bb_bulb_2")
            e_b1 = ent_reg.async_get_or_create(
                "light", "test", "aa90bb_bulb_1_uid", suggested_object_id="aa90bb_bulb_1")
            e_grp = ent_reg.async_get_or_create(
                "light", "test", "test_grp_90_uid", suggested_object_id="test_grp_90")
            for ent in (e_b2, e_b1, e_grp):
                ent_reg.async_update_entity(ent.entity_id, area_id=area90.id)
            hass.states.async_set("light.aa90bb_bulb_1", "on")
            hass.states.async_set("light.aa90bb_bulb_2", "off")
            hass.states.async_set(
                "light.test_grp_90", "on",
                {"group_entities": ["light.aa90bb_bulb_1", "light.aa90bb_bulb_2"]},
            )
            area_grp_ctx = core.Context(
                user_id="auto-user", parent_id="auto-run-90", id="auto-area-grp-90")

            async def fire_area_grp():
                await asyncio.sleep(_delay)
                await hass.services.async_call(
                    "light", "turn_on", {"area_id": area90.id},
                    blocking=True, context=area_grp_ctx)
                await asyncio.sleep(0.5)
                world.set("light.aa90bb_bulb_1", "on", {"brightness": 120}, context=area_grp_ctx)
                world.set("light.aa90bb_bulb_2", "on", {"brightness": 120}, context=area_grp_ctx)
                world.set(
                    "light.test_grp_90", "on",
                    {"group_entities": ["light.aa90bb_bulb_1", "light.aa90bb_bulb_2"],
                     "brightness": 120},
                    context=area_grp_ctx,
                )

            asyncio.ensure_future(fire_area_grp())
            import time as _t
            hass.states.async_set("input_text.test_mask", f"{int(_t.time())};00")

        inputs90 = {
            "phase": "post",
            "switches": switches_input([
                ("light.aa90bb_dimmer", "select.aa90bb_smart_bulb_mode",
                 ["light.aa90bb_bulb_1", "light.aa90bb_bulb_2"]),
            ]),
            "state_helper": "input_text.test_mask",
            "settle_ms": 100,
            "bulb_wait_seconds": 12,
            "bulb_boot_grace_seconds": 4,
            "bulb_min_window_seconds": 8,
            "bulb_round_seconds": 4,
            "post_deadline_seconds": 30,
        }
        world, response = await run(text, inputs90, setup90, timeout=50)
        assert response["ok"] is True, (label90, response)
        assert response["failed"] == [], (label90, response)
        assert world.hass.states.get("light.aa90bb_bulb_1").state == "off", label90
        assert world.hass.states.get("light.aa90bb_bulb_2").state == "off", label90
        assert world.hass.states.get("input_text.test_mask").state == "", label90
        ok(f"post area call with reaffirmed group and members turns both off ({label90})")

    print(f"DONE {count} checks", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
