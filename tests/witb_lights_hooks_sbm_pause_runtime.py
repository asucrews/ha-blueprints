"""Offline HA Script-runtime checks for the WITB lights hooks' sbm_pause_entities input.

Runs the four hook blueprints (VZW31-SN and ZEN71, ON and OFF) on a bare Home Assistant core with
recording service mocks. No live connection or physical services are used.
Usage: python tests/witb_lights_hooks_sbm_pause_runtime.py
Fixtures use generic placeholder entities only.
"""

import asyncio
from pathlib import Path
import sys
import tempfile

from homeassistant import core, loader
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
DIR = "blueprints/script/witb_switch_light_profiles/v1/"
BULB = "light.example_bulb"
SWITCH = "light.example_switch"
ZSW = "switch.example_zen_switch"
ZSEL = "select.example_zen_mode"
PAUSE_1 = "script.example_restart_pre"
PAUSE_2 = "script.example_restart_post"
LOCKED = "Local and Z-Wave control disabled"
UNLOCKED = "Local and Z-Wave control enabled"

HOOKS = {
    "on_vzw31": ("witb_lights_on_hook_vzw31sn.yaml", {"vzw31_entity": SWITCH}),
    "off_vzw31": ("witb_lights_off_hook_vzw31sn.yaml", {"vzw31_entity": SWITCH}),
    "on_zen71": ("witb_lights_on_hook_zen71.yaml", {"zen71_switch": ZSW, "smart_switch_mode_select": ZSEL}),
    "off_zen71": ("witb_lights_off_hook_zen71.yaml", {"zen71_switch": ZSW, "smart_switch_mode_select": ZSEL}),
}
# Fast, deterministic: no waits, rechecks or verify loops.
FAST = {
    "lights": [BULB],
    "power_on_delay_ms": 0,
    "availability_timeout_s": 0,
    "settle_after_rejoin_ms": 0,
    "recheck_enabled": False,
    "verify_enabled": False,
    "notify_enabled": False,
    "sbm_toggle_delay_ms": 0,
}


def expand(text, inputs):
    bp = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    bp.validate()
    bound = BlueprintInputs(bp, {"use_blueprint": {"path": "t.yaml", "input": inputs}})
    bound.validate()
    sub = bound.async_substitute()
    sub.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(sub)


async def run_hook(key, pause_state, bulb_state, extra=None):
    name, req = HOOKS[key]
    text = (ROOT / DIR / name).read_text()
    inputs = {**FAST, **req, "sbm_pause_entities": [PAUSE_1, PAUSE_2], **(extra or {})}
    if key.endswith("zen71"):
        inputs.pop("sbm_toggle_delay_ms")
        inputs["sbm_toggle_delay_ms"] = 0
    with tempfile.TemporaryDirectory(prefix="witb-hook-pause-") as cfg:
        hass = core.HomeAssistant(cfg)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        calls = []

        async def rec(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        for dom, svc in [
            ("zwave_js", "set_config_parameter"), ("select", "select_option"),
            ("light", "turn_on"), ("light", "turn_off"), ("switch", "turn_on"),
            ("switch", "turn_off"), ("button", "press"), ("input_datetime", "set_datetime"),
            ("persistent_notification", "create"), ("persistent_notification", "dismiss"),
        ]:
            hass.services.async_register(dom, svc, rec)
        events = []
        hass.bus.async_listen("witb_switch_light_profile_sbm_reset", lambda e: events.append(e))
        hass.states.async_set(BULB, bulb_state)
        hass.states.async_set(SWITCH, "on")
        hass.states.async_set(ZSW, "on")
        hass.states.async_set(ZSEL, UNLOCKED)
        hass.states.async_set(PAUSE_1, pause_state)
        hass.states.async_set(PAUSE_2, "off")
        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(hass, valid["sequence"], "t", "script", script_mode="queued", max_exceeded="WARNING")
        try:
            await asyncio.wait_for(script.async_run({}, core.Context()), timeout=30)
            await hass.async_block_till_done()
        finally:
            await script.async_stop()
            await hass.async_stop()
        return calls, events


def sbm_writes(calls):
    return [c for c in calls if c[0] == "zwave_js.set_config_parameter"
            or (c[0] == "select.select_option" and ZSEL in str(c[1].get("entity_id")))]


async def main():
    failures = []

    def check(label, cond, detail=""):
        print(("PASS " if cond else "FAIL ") + label + (f"  {detail}" if not cond else ""))
        if not cond:
            failures.append(label)

    for key in HOOKS:
        for bulb_state, scenario in [("unavailable", "bulb unavailable (reset path)"), ("off", "bulb ok (ensure path)")]:
            # Unpaused baseline: the hook does write SBM (so the paused case is a real change).
            calls, events = await run_hook(key, "off", bulb_state)
            base = sbm_writes(calls)
            check(f"{key} / {scenario} / pause off: SBM writes happen", len(base) > 0, str(calls))
            # Paused by the first entity.
            calls, events = await run_hook(key, "on", bulb_state)
            check(f"{key} / {scenario} / pause on: no SBM writes", sbm_writes(calls) == [], str(sbm_writes(calls)))
            check(f"{key} / {scenario} / pause on: no reset event", events == [], str(events))
            check(f"{key} / {scenario} / pause on: no reset bookkeeping/power cycle",
                  not [c for c in calls if c[0] == "input_datetime.set_datetime"
                       or (c[0] == "switch.turn_off" and key.endswith("zen71"))], str(calls))
            lights = [c for c in calls if c[0] in ("light.turn_on", "light.turn_off")
                      and BULB in str(c[1].get("entity_id"))]
            base_calls, _ = await run_hook(key, "off", bulb_state)
            base_lights = [c for c in base_calls if c[0] in ("light.turn_on", "light.turn_off")
                           and BULB in str(c[1].get("entity_id"))]
            check(f"{key} / {scenario} / pause on: bulb light commands unchanged",
                  lights == base_lights, f"{lights} vs {base_lights}")
        # Empty list keeps default behaviour.
        calls, _ = await run_hook(key, "on", "unavailable", {"sbm_pause_entities": []})
        check(f"{key} / empty pause list ignores a running script", len(sbm_writes(calls)) > 0)

    print()
    if failures:
        print(f"{len(failures)} FAILED")
        sys.exit(1)
    print("All checks passed")


if __name__ == "__main__":
    asyncio.run(main())
