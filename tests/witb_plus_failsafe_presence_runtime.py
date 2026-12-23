"""Offline HA automation-runtime checks for witb_plus v4 failsafe presence hold.

Exercises real triggers, conditions, variables, and actions of
witb_plus.yaml on a bare Home Assistant core with deterministic virtual time.
Usage: python tests/witb_plus_failsafe_presence_runtime.py
Set WITB_PLUS_YAML to run against a different copy (e.g. the pre-fix 4.6.2
file to show the presence-on case failing there).
Fixtures use generic entities only.
"""

import asyncio
import contextvars
from datetime import datetime, timedelta, timezone
import logging
import os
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
SOURCE = os.environ.get(
    "WITB_PLUS_YAML", "blueprints/automation/witb_plus/v4/witb_plus.yaml"
)

SEAL = "binary_sensor.example_room_seal_door"
TRANS = "binary_sensor.example_room_transition_door"
MOTION = "binary_sensor.example_room_motion"
MM = "binary_sensor.example_room_presence"
OCC = "input_boolean.example_room_occupied"
LAST_MOTION = "input_datetime.example_room_last_motion"
LAST_DOOR = "input_datetime.example_room_last_door"
EXIT_EVAL = "timer.example_room_exit_eval"
FS_TIMER = "timer.example_room_failsafe"
FORCE = "input_boolean.example_room_force_occupied"
MANUAL = "input_boolean.example_room_manual_occupied"

# Last motion stamp a full hour before the virtual now, so PIR idle (3600 s)
# is well beyond 1.5x any small failsafe duration used below. Offset-aware so
# the stamp parses the same regardless of the machine running the test.
LAST_MOTION_LONG_AGO = "2026-06-15T13:00:00+00:00"
LAST_DOOR_LONG_AGO = "2026-06-15T13:00:00+00:00"


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_witb_failsafe_presence",
        "alias": "Test WITB failsafe presence",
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
        tempfile.TemporaryDirectory(prefix="witb-failsafe-presence-runtime-") as config,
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
        def svc_datetime_set(call):
            ents = _extract_entities(call)
            calls.append(("input_datetime.set_datetime", ents))
            for ent in ents:
                hass.states.async_set(ent, "2026-06-15T14:00:00+00:00")

        hass.services.async_register("input_boolean", "turn_on", svc_bool_turn_on)
        hass.services.async_register("input_boolean", "turn_off", svc_bool_turn_off)
        hass.services.async_register("timer", "start", svc_timer_start)
        hass.services.async_register("timer", "cancel", svc_timer_cancel)
        hass.services.async_register("input_datetime", "set_datetime", svc_datetime_set)

        for entity_id, state in initial.items():
            hass.states.async_set(entity_id, state)

        pending = []
        unsubs = []
        scripts = []

        for index, valid in enumerate(automations()):
            name = f"test_witb_failsafe_{index}"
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
        "seal_door": SEAL,
        "transition_doors": [TRANS],
        "motion_sensor": MOTION,
        "occupancy_helper": OCC,
        "last_motion_helper": LAST_MOTION,
        "last_door_helper": LAST_DOOR,
        "exit_eval_timer": EXIT_EVAL,
        "mmwave_sensor": MM,
        "failsafe_timer": FS_TIMER,
        "failsafe_minutes": 5,
    }
    base.update(overrides)
    return base


def base_initial(**overrides):
    # Sealed room (seal door closed), PIR long idle, failsafe timer elapsed.
    base = {
        SEAL: "off",
        TRANS: "off",
        MOTION: "off",
        MM: "on",
        OCC: "on",
        LAST_MOTION: LAST_MOTION_LONG_AGO,
        LAST_DOOR: LAST_DOOR_LONG_AGO,
        EXIT_EVAL: "idle",
        FS_TIMER: "active",
        FORCE: "off",
        MANUAL: "off",
    }
    base.update(overrides)
    return base


def cleared(result):
    return result["states"][OCC] == "off" and ("input_boolean.turn_off", [OCC]) in result["calls"]


def held_with_restart(result):
    return result["states"][OCC] == "on" and ("timer.start", [FS_TIMER]) in result["calls"]


async def main():
    src = Path(SOURCE)
    if not src.is_absolute():
        src = ROOT / src
    text = src.read_text(encoding="utf-8")
    print(f"Home Assistant {HA_VERSION} against {src}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 1. Presence on, PIR idle beyond 1.5x, sealed -> stays occupied, restarts.
    r = await run(
        bp(text, make_inputs()),
        base_initial(),
        [("timer_finished", FS_TIMER)],
    )
    assert held_with_restart(r), r
    ok("presence on + sealed + PIR idle: stays occupied and restarts the failsafe timer")

    # 2. Presence then off -> cleared at the next expiry.
    r = await run(
        bp(text, make_inputs()),
        base_initial(),
        [("state", MM, "off"), ("timer_finished", FS_TIMER)],
    )
    assert cleared(r), r
    ok("presence off at next expiry: clears")

    # 3. Presence unavailable -> clears (a dead sensor must not hold the room).
    r = await run(
        bp(text, make_inputs()),
        base_initial(**{MM: "unavailable"}),
        [("timer_finished", FS_TIMER)],
    )
    assert cleared(r), r
    ok("presence unavailable: clears")

    # 4. mmwave_blocks_clear false with presence on -> clears.
    r = await run(
        bp(text, make_inputs(mmwave_blocks_clear=False)),
        base_initial(),
        [("timer_finished", FS_TIMER)],
    )
    assert cleared(r), r
    ok("mmwave_blocks_clear false + presence on: clears")

    # 5. No mmWave configured -> clears.
    r = await run(
        bp(text, make_inputs(mmwave_sensor=[])),
        base_initial(),
        [("timer_finished", FS_TIMER)],
    )
    assert cleared(r), r
    ok("no mmWave configured: clears")

    # 6. Force still pins the room: stays occupied and restarts.
    r = await run(
        bp(text, make_inputs(force_occupied=[FORCE])),
        base_initial(**{MM: "off", FORCE: "on"}),
        [("timer_finished", FS_TIMER)],
    )
    assert held_with_restart(r), r
    ok("force on: stays occupied and restarts the failsafe timer")

    # 7. Manual still holds the room: stays occupied and restarts.
    r = await run(
        bp(text, make_inputs(manual_occupied=[MANUAL])),
        base_initial(**{MM: "off", MANUAL: "on"}),
        [("timer_finished", FS_TIMER)],
    )
    assert held_with_restart(r), r
    ok("manual on: stays occupied and restarts the failsafe timer")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
