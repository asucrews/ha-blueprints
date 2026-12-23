"""Offline HA automation-runtime checks for witb_plus_actions_lights_fan v3.8.0 fan manual-off hold.

Exercises real triggers, conditions, variables, and actions of witb_plus_actions_lights_fan.yaml
on a bare Home Assistant core with deterministic virtual time (no wall-clock bounds).
Usage: python tests/witb_fan_manual_off_hold_runtime.py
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
FAN_ENT = "fan.example_room_fan"
FAN_SW_1 = "switch.example_room_fan_1"
FAN_SW_2 = "switch.example_room_fan_2"
FAN_TAG = "input_boolean.example_room_auto_fan"
ON_DELAY_TIMER = "timer.example_room_actions_fan_on_delay"
RUNON_TIMER = "timer.example_room_actions_fan_runon"
LIGHT = "light.example_room_main"


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_witb_fan_manual_off_hold",
        "alias": "Test WITB fan manual off hold",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return [PLATFORM_SCHEMA(bound.async_substitute())]


def bp(text, bp_inputs):
    return lambda: expand(text, bp_inputs)


async def run(automations, initial, steps, trip_fan_off_during_light_turn_on=None):
    # trip_fan_off_during_light_turn_on: optional fan entity id switched off by
    # hand (no automation parent) inside the light.turn_on call, simulating a
    # manual off that lands while the occupied_on light calls are in progress.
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
        tempfile.TemporaryDirectory(prefix="witb-fan-manual-off-runtime-") as config,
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
        def svc_fan_turn_on(call):
            ents = _extract_entities(call)
            calls.append(("fan.turn_on", ents))
            for ent in ents:
                hass.loop.call_soon(hass.states.async_set, ent, "on", context=contextvars.Context())

        @core.callback
        def svc_fan_turn_off(call):
            ents = _extract_entities(call)
            calls.append(("fan.turn_off", ents))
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

        @core.callback
        def svc_light_turn_on(call):
            ents = _extract_entities(call)
            calls.append(("light.turn_on", ents))
            for ent in ents:
                hass.states.async_set(ent, "on")
            if trip_fan_off_during_light_turn_on is not None:
                hass.states.async_set(trip_fan_off_during_light_turn_on, "off")

        @core.callback
        def svc_light_turn_off(call):
            ents = _extract_entities(call)
            calls.append(("light.turn_off", ents))
            for ent in ents:
                hass.states.async_set(ent, "off")

        hass.services.async_register("homeassistant", "turn_on", svc_ha_turn_on)
        hass.services.async_register("homeassistant", "turn_off", svc_ha_turn_off)
        hass.services.async_register("light", "turn_on", svc_light_turn_on)
        hass.services.async_register("light", "turn_off", svc_light_turn_off)
        hass.services.async_register("fan", "turn_on", svc_fan_turn_on)
        hass.services.async_register("fan", "turn_off", svc_fan_turn_off)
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
            name = f"test_witb_fan_hold_{index}"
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
                elif kind == "ctx_state":
                    # State change with an explicit automation-style context.
                    hass.states.async_set(step[1], step[2], context=core.Context(parent_id=step[3]))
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


def make_inputs(fan_kind, **overrides):
    base = {
        "occupied_effective": OCC,
        "auto_tag_fan": FAN_TAG,
        "fan_turn_on_on_occupy": True,
        "fan_turn_off_on_vacant": True,
        "fan_on_delay": "00:00:15",
        "fan_on_delay_timer": ON_DELAY_TIMER,
        "fan_runon_timer": RUNON_TIMER,
        "fan_runon_duration": "00:02:00",
        "lights_off_delay": "00:00:00",
        "lights_off_verify_enabled": False,
        "startup_cleanup": False,
    }
    if fan_kind == "switches":
        base["fan_switches"] = [FAN_SW_1]
    else:
        base["fan_switches"] = []
        base["fan_entity"] = FAN_ENT
    base.update(overrides)
    return base


def fan_entities(fan_kind):
    if fan_kind == "switches":
        return FAN_SW_1, ("homeassistant.turn_on", [FAN_SW_1])
    return FAN_ENT, ("fan.turn_on", [FAN_ENT])


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    for fan_kind in ("switches", "entity"):
        fan, on_call = fan_entities(fan_kind)
        tag_on = ("input_boolean.turn_on", [FAN_TAG])
        tag = f"[{fan_kind}]"

        # 1. Off during on-delay (manual) -> stays off: no turn-on, no tag.
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("state", OCC, "on"),
                ("advance", 5),
                ("state", fan, "off"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call not in r["calls"], r["calls"]
        assert tag_on not in r["calls"], r["calls"]
        assert r["states"][fan] == "off" and r["states"][FAN_TAG] == "off", r["states"]
        ok(f"{tag} manual off during on-delay: stays off, no turn-on, no tag")

        # 2. Off 1 s before occupancy -> stays off (timer never starts).
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("advance", 59),
                ("state", fan, "off"),
                ("advance", 1),
                ("state", OCC, "on"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert ("timer.start", [ON_DELAY_TIMER]) not in r["calls"], r["calls"]
        assert on_call not in r["calls"], r["calls"]
        assert tag_on not in r["calls"], r["calls"]
        assert r["states"][fan] == "off" and r["states"][FAN_TAG] == "off", r["states"]
        ok(f"{tag} manual off 1 s before occupancy: stays off, on-delay never starts")

        # 3. Off, occupancy flicker inside window -> stays off on re-entry.
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("state", OCC, "on"),
                ("advance", 5),
                ("state", fan, "off"),
                ("state", OCC, "off"),
                ("advance", 5),
                ("state", OCC, "on"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call not in r["calls"], r["calls"]
        assert tag_on not in r["calls"], r["calls"]
        assert r["states"][fan] == "off" and r["states"][FAN_TAG] == "off", r["states"]
        ok(f"{tag} off then occupancy flicker inside window: stays off on re-entry")

        # 4. Off long before occupancy -> starts normally.
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("advance", 61),
                ("state", fan, "off"),
                ("advance", 61),
                ("state", OCC, "on"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call in r["calls"], r["calls"]
        assert tag_on in r["calls"], r["calls"]
        assert r["states"][fan] == "on" and r["states"][FAN_TAG] == "on", r["states"]
        ok(f"{tag} manual off long before occupancy: starts normally")

        # 5. Off by automation (context with parent_id) during occupancy -> starts.
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("state", OCC, "on"),
                ("advance", 5),
                ("ctx_state", fan, "off", "automation-parent-id"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call in r["calls"], r["calls"]
        assert tag_on in r["calls"], r["calls"]
        assert r["states"][fan] == "on" and r["states"][FAN_TAG] == "on", r["states"]
        ok(f"{tag} automation off during occupancy: starts normally")

        # 6. Vacate, wait past the window, re-enter -> starts normally.
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("state", OCC, "on"),
                ("advance", 5),
                ("state", fan, "off"),
                ("state", OCC, "off"),
                ("advance", 61),
                ("state", OCC, "on"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call in r["calls"], r["calls"]
        assert tag_on in r["calls"], r["calls"]
        assert r["states"][fan] == "on" and r["states"][FAN_TAG] == "on", r["states"]
        ok(f"{tag} vacate, wait past window, re-enter: starts normally")

        # 7. No on-delay path (delay 0), both ways.
        r = await run(
            bp(text, make_inputs(fan_kind, fan_on_delay="00:00:00")),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("advance", 59),
                ("state", fan, "off"),
                ("advance", 1),
                ("state", OCC, "on"),
            ],
        )
        assert on_call not in r["calls"], r["calls"]
        assert tag_on not in r["calls"], r["calls"]
        assert r["states"][fan] == "off" and r["states"][FAN_TAG] == "off", r["states"]
        ok(f"{tag} delay 0, manual off 1 s before occupancy: stays off")

        r = await run(
            bp(text, make_inputs(fan_kind, fan_on_delay="00:00:00")),
            {OCC: "off", fan: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                # Age the initial off past the window so it is not a fresh manual off.
                ("advance", 61),
                ("state", OCC, "on"),
            ],
        )
        assert on_call in r["calls"], r["calls"]
        assert tag_on in r["calls"], r["calls"]
        ok(f"{tag} delay 0, no prior manual off: turns on immediately")

        # 7b. Delay 0 with lights: manual off lands while the light call is in
        # progress (auto tag off). The live recompute still holds the fan off.
        r = await run(
            bp(text, make_inputs(fan_kind, fan_on_delay="00:00:00", lights=[LIGHT])),
            {OCC: "off", fan: "on", LIGHT: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [("state", OCC, "on")],
            trip_fan_off_during_light_turn_on=fan,
        )
        assert ("light.turn_on", [LIGHT]) in r["calls"], r["calls"]
        assert on_call not in r["calls"], r["calls"]
        assert tag_on not in r["calls"], r["calls"]
        assert r["states"][fan] == "off" and r["states"][FAN_TAG] == "off", r["states"]
        ok(f"{tag} delay 0, manual off during light call: stays off, no turn-on, no tag")

        # 8. Window 0: off before occupancy starts; off after occupancy holds.
        r = await run(
            bp(text, make_inputs(fan_kind, fan_manual_off_window=0)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("advance", 59),
                ("state", fan, "off"),
                ("advance", 1),
                ("state", OCC, "on"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call in r["calls"], r["calls"]
        assert tag_on in r["calls"], r["calls"]
        ok(f"{tag} window 0, manual off 1 s before occupancy: starts normally")

        r = await run(
            bp(text, make_inputs(fan_kind, fan_manual_off_window=0)),
            {OCC: "off", fan: "on", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [
                ("state", OCC, "on"),
                ("advance", 5),
                ("state", fan, "off"),
                ("timer_finished", ON_DELAY_TIMER),
            ],
        )
        assert on_call not in r["calls"], r["calls"]
        assert tag_on not in r["calls"], r["calls"]
        assert r["states"][fan] == "off" and r["states"][FAN_TAG] == "off", r["states"]
        ok(f"{tag} window 0, manual off after occupancy: stays off")

        # 9. Unavailable fan never raises.
        r = await run(
            bp(text, make_inputs(fan_kind)),
            {OCC: "off", fan: "unavailable", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
            [("state", OCC, "on")],
        )
        assert r["states"][OCC] == "on", r["states"]
        ok(f"{tag} unavailable fan at occupancy: run completes without raising")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
