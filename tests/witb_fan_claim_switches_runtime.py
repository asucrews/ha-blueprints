"""Offline HA automation-runtime checks for witb_plus_actions_lights_fan v3.7.1 fan_switches claim logic.

Exercises real triggers, conditions, variables, and actions of witb_plus_actions_lights_fan.yaml
on a bare Home Assistant core with deterministic virtual time (no wall-clock bounds).
Usage: python tests/witb_fan_claim_switches_runtime.py
Fixtures use generic entities only.
"""

import asyncio
import contextvars
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import tempfile
from unittest.mock import patch

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.helpers import (
    condition as condition_helper,
    event as event_helper,
    trigger as trigger_helper,
)
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/witb_plus_actions_lights_fan/v3/witb_plus_actions_lights_fan.yaml"

OCC = "binary_sensor.example_room_occupied_effective"
FAN_SW_1 = "switch.example_room_fan_1"
FAN_SW_2 = "switch.example_room_fan_2"
FAN_TAG = "input_boolean.example_room_auto_fan_on"
ON_DELAY_TIMER = "timer.example_room_actions_fan_on_delay"
RUNON_TIMER = "timer.example_room_actions_fan_runon"


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_witb_fan_claim",
        "alias": "Test WITB fan claim",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return [PLATFORM_SCHEMA(bound.async_substitute())]


def bp(text, bp_inputs):
    return lambda: expand(text, bp_inputs)


async def run(automations, initial, steps):
    fake_now = datetime(2026, 6, 15, 14, 0, 0, tzinfo=timezone.utc)
    scheduled = []
    calls = []

    def utcnow():
        return fake_now

    def now(tz=None):
        return fake_now.astimezone(tz or timezone.utc)

    def fake_track_point_in_utc_time(hass, action, point_in_time):
        utc_pt = dt_util.as_utc(point_in_time)
        job = (
            action
            if isinstance(action, core.HassJob)
            else core.HassJob(action, f"fake track point {utc_pt}")
        )
        entry = {"ts": utc_pt.timestamp(), "dt": utc_pt, "job": job, "cancelled": False}
        scheduled.append(entry)

        @core.callback
        def cancel():
            entry["cancelled"] = True

        return cancel

    def fake_call_later(hass, delay, action):
        delay_s = delay.total_seconds() if isinstance(delay, timedelta) else float(delay)
        return fake_track_point_in_utc_time(hass, action, fake_now + timedelta(seconds=delay_s))

    with (
        tempfile.TemporaryDirectory(prefix="witb-fan-claim-runtime-") as config,
        patch.object(dt_util, "utcnow", utcnow),
        patch.object(dt_util, "now", now),
        patch("time.time", lambda: fake_now.timestamp()),
        patch.object(event_helper, "time_tracker_timestamp", lambda: fake_now.timestamp()),
        patch.object(event_helper, "time_tracker_utcnow", utcnow),
        patch.object(event_helper, "async_track_point_in_utc_time", fake_track_point_in_utc_time),
        patch.object(event_helper, "async_call_later", fake_call_later),
    ):
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)

        def _extract_entities(call):
            e = call.data.get("entity_id")
            return [e] if isinstance(e, str) else list(e or [])

        @core.callback
        def svc_ha_turn_on(call):
            ents = _extract_entities(call)
            calls.append(("homeassistant.turn_on", ents))
            for ent in ents:
                hass.loop.call_soon(hass.states.async_set, ent, "on", context=contextvars.Context())

        @core.callback
        def svc_ha_turn_off(call):
            ents = _extract_entities(call)
            calls.append(("homeassistant.turn_off", ents))
            for ent in ents:
                hass.loop.call_soon(hass.states.async_set, ent, "off", context=contextvars.Context())

        @core.callback
        def svc_bool_turn_on(call):
            ents = _extract_entities(call)
            calls.append(("input_boolean.turn_on", ents))
            for ent in ents:
                hass.states.async_set(ent, "on")

        @core.callback
        def svc_bool_turn_off(call):
            ents = _extract_entities(call)
            calls.append(("input_boolean.turn_off", ents))
            for ent in ents:
                hass.states.async_set(ent, "off")

        @core.callback
        def svc_timer_start(call):
            ents = _extract_entities(call)
            calls.append(("timer.start", ents))
            for ent in ents:
                hass.states.async_set(ent, "active")

        @core.callback
        def svc_timer_cancel(call):
            ents = _extract_entities(call)
            calls.append(("timer.cancel", ents))
            for ent in ents:
                hass.states.async_set(ent, "idle")

        hass.services.async_register("homeassistant", "turn_on", svc_ha_turn_on)
        hass.services.async_register("homeassistant", "turn_off", svc_ha_turn_off)
        hass.services.async_register("input_boolean", "turn_on", svc_bool_turn_on)
        hass.services.async_register("input_boolean", "turn_off", svc_bool_turn_off)
        hass.services.async_register("timer", "start", svc_timer_start)
        hass.services.async_register("timer", "cancel", svc_timer_cancel)

        for entity_id, state in initial.items():
            hass.states.async_set(entity_id, state)

        pending = []
        unsubs = []
        scripts = []

        for index, valid in enumerate(automations()):
            name = f"test_witb_fan_{index}"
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
                variables = (
                    valid["variables"].async_render(hass, {**trigger_vars, **run_variables})
                    if "variables" in valid
                    else {**trigger_vars, **run_variables}
                )
                if cond_fn(variables):
                    await script.async_run(variables, core.Context())

            @core.callback
            def action(run_variables, context=None, run_actions=run_actions):
                pending.append(hass.async_create_task(run_actions(run_variables)))

            unsub = await async_initialize_triggers(
                hass, triggers, action, "automation", name, lambda level, msg, **kw: None, variables=trigger_vars,
            )
            if unsub:
                unsubs.append(unsub)

        async def drain():
            while True:
                await hass.async_block_till_done()
                if not pending:
                    break
                batch = list(pending)
                pending.clear()
                results = await asyncio.gather(*batch, return_exceptions=True)
                for res in results:
                    if isinstance(res, Exception):
                        raise res

        try:
            for step in steps:
                kind = step[0]
                if kind == "state":
                    hass.states.async_set(step[1], step[2])
                    await drain()
                elif kind == "advance":
                    target_ts = fake_now.timestamp() + step[1]
                    while True:
                        due = [e for e in scheduled if not e["cancelled"] and e["ts"] <= target_ts]
                        if not due:
                            break
                        due.sort(key=lambda e: e["ts"])
                        nxt = due[0]
                        nxt["cancelled"] = True
                        if nxt["ts"] > fake_now.timestamp():
                            fake_now = datetime.fromtimestamp(nxt["ts"], tz=timezone.utc)
                        hass.async_run_hass_job(nxt["job"], nxt["dt"])
                        await drain()
                    if target_ts > fake_now.timestamp():
                        fake_now = datetime.fromtimestamp(target_ts, tz=timezone.utc)
                    await drain()
                elif kind == "timer_finished":
                    timer_id = step[1]
                    hass.states.async_set(timer_id, "idle")
                    hass.bus.async_fire("timer.finished", {"entity_id": timer_id})
                    await drain()
                else:
                    raise ValueError(f"Unknown step: {step}")

            return {
                "calls": calls,
                "states": {eid: s.state for eid in initial if (s := hass.states.get(eid)) is not None},
            }
        finally:
            for unsub in unsubs:
                unsub()
            for script in scripts:
                await script.async_stop()
            await hass.async_stop()


def make_inputs(**overrides):
    base = {
        "occupied_effective": OCC,
        "fan_switches": [FAN_SW_1],
        "auto_tag_fan": FAN_TAG,
        "fan_turn_on_on_occupy": True,
        "fan_turn_off_on_vacant": True,
        "fan_on_delay": "00:00:00",
        "fan_on_delay_timer": ON_DELAY_TIMER,
        "fan_runon_timer": RUNON_TIMER,
        "fan_runon_duration": "00:02:00",
        "lights_off_delay": "00:00:00",
        "lights_off_verify_enabled": False,
        "startup_cleanup": False,
    }
    base.update(overrides)
    return base


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 1. fan_claim_if_already_on: false + switch already ON at occupied_on -> no turn_on, tag off, no vacancy off
    r = await run(
        bp(text, make_inputs(fan_claim_if_already_on=False)),
        {OCC: "off", FAN_SW_1: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            ("state", OCC, "on"),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert all(c[0] not in ("homeassistant.turn_on", "homeassistant.turn_off", "input_boolean.turn_on") for c in r["calls"]), r
    assert r["states"][FAN_TAG] == "off" and r["states"][FAN_SW_1] == "on", r["states"]
    ok("fan_claim_if_already_on=false + switch already ON at occupied_on: no turn_on, tag stays off, no vacancy off")

    # 2. fan_claim_if_already_on: false + switch ON at fan_on_delay_done (manual on during delay) -> no turn_on, tag off, no vacancy off
    r = await run(
        bp(text, make_inputs(fan_claim_if_already_on=False, fan_on_delay="00:00:15")),
        {OCC: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", FAN_SW_1, "on"),
            ("timer_finished", ON_DELAY_TIMER),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert all(c[0] not in ("homeassistant.turn_on", "homeassistant.turn_off", "input_boolean.turn_on") for c in r["calls"]), r
    assert r["states"][FAN_TAG] == "off" and r["states"][FAN_SW_1] == "on", r["states"]
    ok("fan_claim_if_already_on=false + switch ON at fan_on_delay_done: no turn_on, tag stays off, no vacancy off")

    # 3. fan_claim_if_already_on: false + multi-switch where one is already ON -> skipped
    r = await run(
        bp(text, make_inputs(fan_claim_if_already_on=False, fan_switches=[FAN_SW_1, FAN_SW_2])),
        {OCC: "off", FAN_SW_1: "on", FAN_SW_2: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
        ],
    )
    assert all(c[0] not in ("homeassistant.turn_on", "input_boolean.turn_on") for c in r["calls"]), r
    assert r["states"][FAN_TAG] == "off" and r["states"][FAN_SW_2] == "off", r["states"]
    ok("fan_claim_if_already_on=false + one of multiple fan_switches ON: skips turn_on and tagging")

    # 4. fan_claim_if_already_on: true (and default omitted) + switch OFF -> turns ON, tags ON, turns OFF on vacancy
    for overrides in ({"fan_claim_if_already_on": True}, {}):
        # Immediate occupied_on
        r = await run(
            bp(text, make_inputs(**overrides)),
            {OCC: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                # Age the initial off past the manual-off hold window.
                ("advance", 61),
                ("state", OCC, "on"),
                ("state", OCC, "off"),
                ("timer_finished", RUNON_TIMER),
            ],
        )
        assert ("homeassistant.turn_on", [FAN_SW_1]) in r["calls"], r["calls"]
        assert ("input_boolean.turn_on", [FAN_TAG]) in r["calls"], r["calls"]
        assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
        assert ("input_boolean.turn_off", [FAN_TAG]) in r["calls"], r["calls"]
        assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]

        # Delayed fan_on_delay_done
        r = await run(
            bp(text, make_inputs(fan_on_delay="00:00:15", **overrides)),
            {OCC: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                # Age the initial off past the manual-off hold window.
                ("advance", 61),
                ("state", OCC, "on"),
                ("timer_finished", ON_DELAY_TIMER),
                ("state", OCC, "off"),
                ("timer_finished", RUNON_TIMER),
            ],
        )
        assert ("homeassistant.turn_on", [FAN_SW_1]) in r["calls"], r["calls"]
        assert ("input_boolean.turn_on", [FAN_TAG]) in r["calls"], r["calls"]
        assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
        assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]

    # 5. fan_claim_if_already_on: true + switch already ON -> claims ownership and turns OFF on vacancy
    r = await run(
        bp(text, make_inputs(fan_claim_if_already_on=True, fan_on_delay="00:00:15")),
        {OCC: "off", FAN_SW_1: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            ("state", OCC, "on"),
            ("timer_finished", ON_DELAY_TIMER),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert ("homeassistant.turn_on", [FAN_SW_1]) in r["calls"], r["calls"]
    assert ("input_boolean.turn_on", [FAN_TAG]) in r["calls"], r["calls"]
    assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
    assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]
    ok("fan_claim_if_already_on=true (and default) + fan_switches preserves turn_on/claim/vacancy-off")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
