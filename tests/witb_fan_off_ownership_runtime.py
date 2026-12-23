"""Offline HA automation-runtime checks for witb_plus_actions_lights_fan v3.7.2 fan_off ownership sync.

Exercises real triggers, conditions, trigger_variables, variables, and actions of
witb_plus_actions_lights_fan.yaml on a bare Home Assistant core with deterministic virtual time.
Usage: python tests/witb_fan_off_ownership_runtime.py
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
    script as script_mod,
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
FAN_TAG = "input_boolean.example_room_auto_fan_on"
LIGHTS_TAG = "input_boolean.example_room_auto_lights_on"
LIGHT_1 = "light.example_room_light"
FAN_GATE = "binary_sensor.example_room_fan_vacancy_gate"
ON_DELAY_TIMER = "timer.example_room_actions_fan_on_delay"
RUNON_TIMER = "timer.example_room_actions_fan_runon"


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_witb_fan_off_ownership",
        "alias": "Test WITB fan off ownership",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return [PLATFORM_SCHEMA(bound.async_substitute())]


def bp(text, bp_inputs):
    return lambda: expand(text, bp_inputs)


async def run(automations, initial, steps, *, on_delay=None):
    fake_now = datetime(2026, 6, 15, 14, 0, 0, tzinfo=timezone.utc)
    scheduled = []
    calls = []
    triggered = []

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

    orig_step_delay = script_mod._ScriptRun._async_step_delay

    async def fake_step_delay(self):
        delay_s = self._get_pos_time_period_template(script_mod.CONF_DELAY).total_seconds()
        nonlocal fake_now
        fake_now = fake_now + timedelta(seconds=delay_s)
        if on_delay is not None:
            on_delay(self._hass)
            for _ in range(5):
                await asyncio.sleep(0)

    with (
        tempfile.TemporaryDirectory(prefix="witb-fan-off-runtime-") as config,
        patch.object(dt_util, "utcnow", utcnow),
        patch.object(dt_util, "now", now),
        patch("time.time", lambda: fake_now.timestamp()),
        patch.object(event_helper, "time_tracker_timestamp", lambda: fake_now.timestamp()),
        patch.object(event_helper, "time_tracker_utcnow", utcnow),
        patch.object(event_helper, "async_track_point_in_utc_time", fake_track_point_in_utc_time),
        patch.object(event_helper, "async_call_later", fake_call_later),
        patch.object(script_mod._ScriptRun, "_async_step_delay", fake_step_delay),
    ):
        assert script_mod._ScriptRun._async_step_delay is not orig_step_delay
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
        def svc_light_turn_on(call):
            ents = _extract_entities(call)
            calls.append(("light.turn_on", ents))
            for ent in ents:
                hass.loop.call_soon(hass.states.async_set, ent, "on", context=contextvars.Context())

        @core.callback
        def svc_light_turn_off(call):
            ents = _extract_entities(call)
            calls.append(("light.turn_off", ents))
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
        def svc_noop(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        hass.services.async_register("homeassistant", "turn_on", svc_ha_turn_on)
        hass.services.async_register("homeassistant", "turn_off", svc_ha_turn_off)
        hass.services.async_register("fan", "turn_on", svc_fan_turn_on)
        hass.services.async_register("fan", "turn_off", svc_fan_turn_off)
        hass.services.async_register("light", "turn_on", svc_light_turn_on)
        hass.services.async_register("light", "turn_off", svc_light_turn_off)
        hass.services.async_register("input_boolean", "turn_on", svc_bool_turn_on)
        hass.services.async_register("input_boolean", "turn_off", svc_bool_turn_off)
        hass.services.async_register("timer", "start", svc_timer_start)
        hass.services.async_register("timer", "cancel", svc_timer_cancel)
        hass.services.async_register("persistent_notification", "create", svc_noop)

        for entity_id, state in initial.items():
            hass.states.async_set(entity_id, state)

        pending = []
        unsubs = []
        scripts = []

        for index, valid in enumerate(automations()):
            name = f"test_witb_fan_off_{index}"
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
                passed = cond_fn(variables)
                trig = run_variables.get("trigger", {})
                triggered.append((trig.get("id"), passed))
                if passed:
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
                elif kind == "ha_start":
                    hass.bus.async_fire(core.EVENT_HOMEASSISTANT_STARTED)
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
                "triggered": triggered,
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
        "fan_claim_if_already_on": False,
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

    # (a) Occupied: WITB turns fan ON -> physical OFF clears tag -> physical ON -> vacancy does not run-on or turn fan OFF
    r = await run(
        bp(text, make_inputs()),
        {OCC: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", FAN_SW_1, "off"),
            ("state", FAN_SW_1, "on"),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert r["states"][FAN_TAG] == "off", r["states"]
    assert r["states"][FAN_SW_1] == "on", r["states"]
    assert ("timer.start", [RUNON_TIMER]) not in r["calls"], r["calls"]
    assert ("homeassistant.turn_off", [FAN_SW_1]) not in r["calls"], r["calls"]
    ok("(a) occupied: WITB on -> physical off clears tag -> physical on -> vacancy leaves fan on without run-on")

    # (b) Run-on active -> physical OFF clears tag and cancels run-on timer -> physical ON -> fan still ON after run-on window
    r = await run(
        bp(text, make_inputs(lights=[LIGHT_1])),
        {OCC: "off", LIGHT_1: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", OCC, "off"),
            ("state", FAN_SW_1, "off"),
            ("state", FAN_SW_1, "on"),
        ],
    )
    assert ("timer.start", [RUNON_TIMER]) in r["calls"], r["calls"]
    assert ("timer.cancel", [RUNON_TIMER]) in r["calls"], r["calls"]
    assert ("input_boolean.turn_off", [FAN_TAG]) in r["calls"], r["calls"]
    assert ("homeassistant.turn_off", [FAN_SW_1]) not in r["calls"], r["calls"]
    assert r["states"][FAN_TAG] == "off" and r["states"][RUNON_TIMER] == "idle" and r["states"][FAN_SW_1] == "on", r["states"]
    ok("(b) run-on active: physical off clears tag and cancels run-on timer; physical re-on stays on")

    # (c) Parity: WITB's own offs still turn fan off and clear tag (run-on done, direct shutoff, vacancy gate, ha_start)
    # c1: fan_runon_done
    r = await run(
        bp(text, make_inputs(lights=[LIGHT_1])),
        {OCC: "off", LIGHT_1: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
    assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]

    # c2: direct shutoff (no fan_runon_timer)
    r = await run(
        bp(text, make_inputs(fan_runon_timer="")),
        {OCC: "off", FAN_SW_1: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", OCC, "off"),
        ],
    )
    assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
    assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]

    # c3: fan_gate_cleared
    r = await run(
        bp(text, make_inputs(fan_runon_timer="", fan_vacancy_gate_entity=FAN_GATE)),
        {OCC: "off", FAN_SW_1: "off", FAN_TAG: "off", FAN_GATE: "off", ON_DELAY_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", OCC, "off"),
            ("state", FAN_GATE, "on"),
        ],
    )
    assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
    assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]

    # c4: ha_start cleanup
    r = await run(
        bp(text, make_inputs(startup_cleanup=True, startup_cleanup_delay="00:00:01")),
        {OCC: "off", FAN_SW_1: "on", FAN_TAG: "on", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [("ha_start",)],
    )
    assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
    assert r["states"][FAN_SW_1] == "off" and r["states"][FAN_TAG] == "off", r["states"]
    ok("(c) parity: WITB run-on, direct, gate-cleared, and ha_start offs still turn fan off and clear tag")

    # (d) unavailable/unknown -> off: no run; off with tag already off does not abort in-flight ha_start
    for bad_state in ("unavailable", "unknown"):
        r = await run(
            bp(text, make_inputs()),
            {OCC: "off", FAN_SW_1: bad_state, FAN_TAG: "on", ON_DELAY_TIMER: "idle", RUNON_TIMER: "active"},
            [("state", FAN_SW_1, "off")],
        )
        assert r["calls"] == [], r["calls"]
        assert r["states"][FAN_TAG] == "on" and r["states"][RUNON_TIMER] == "active", r["states"]

        r = await run(
            bp(text, make_inputs(fan_switches=[], fan_entity=FAN_ENT)),
            {OCC: "off", FAN_ENT: bad_state, FAN_TAG: "on", ON_DELAY_TIMER: "idle", RUNON_TIMER: "active"},
            [("state", FAN_ENT, "off")],
        )
        assert r["calls"] == [], r["calls"]
        assert r["states"][FAN_TAG] == "on" and r["states"][RUNON_TIMER] == "active", r["states"]
        assert ("fan_off", False) in r["triggered"], r["triggered"]

    # Off with tag already off during ha_start delay must not abort ha_start
    fired = False

    def inject_switch_off(hass):
        nonlocal fired
        if not fired:
            fired = True
            hass.states.async_set(FAN_SW_1, "off")

    r = await run(
        bp(
            text,
            make_inputs(
                startup_cleanup=True,
                startup_cleanup_delay="00:00:01",
                lights=[LIGHT_1],
                auto_tag_lights=LIGHTS_TAG,
            ),
        ),
        {
            OCC: "off",
            FAN_SW_1: "on",
            FAN_TAG: "off",
            LIGHT_1: "on",
            LIGHTS_TAG: "on",
            ON_DELAY_TIMER: "idle",
            RUNON_TIMER: "idle",
        },
        [("ha_start",)],
        on_delay=inject_switch_off,
    )
    assert ("light.turn_off", [LIGHT_1]) in r["calls"], r["calls"]
    assert ("input_boolean.turn_off", [LIGHTS_TAG]) in r["calls"], r["calls"]
    assert r["states"][LIGHT_1] == "off" and r["states"][LIGHTS_TAG] == "off", r["states"]

    # Same ha_start non-abort check for fan_entity: unavailable -> off with tag on, and on -> off with tag off
    fired_ent_unavail = False

    def inject_ent_unavail_off(hass):
        nonlocal fired_ent_unavail
        if not fired_ent_unavail:
            fired_ent_unavail = True
            hass.states.async_set(FAN_ENT, "off")

    r = await run(
        bp(
            text,
            make_inputs(
                fan_switches=[],
                fan_entity=FAN_ENT,
                startup_cleanup=True,
                startup_cleanup_delay="00:00:01",
                lights=[LIGHT_1],
                auto_tag_lights=LIGHTS_TAG,
            ),
        ),
        {
            OCC: "off",
            FAN_ENT: "unavailable",
            FAN_TAG: "on",
            LIGHT_1: "on",
            LIGHTS_TAG: "on",
            ON_DELAY_TIMER: "idle",
            RUNON_TIMER: "idle",
        },
        [("ha_start",)],
        on_delay=inject_ent_unavail_off,
    )
    assert ("light.turn_off", [LIGHT_1]) in r["calls"], r["calls"]
    assert r["states"][LIGHTS_TAG] == "off" and r["states"][FAN_TAG] == "on", r["states"]

    fired_ent_tag_off = False

    def inject_ent_off_tag_off(hass):
        nonlocal fired_ent_tag_off
        if not fired_ent_tag_off:
            fired_ent_tag_off = True
            hass.states.async_set(FAN_ENT, "off")

    r = await run(
        bp(
            text,
            make_inputs(
                fan_switches=[],
                fan_entity=FAN_ENT,
                startup_cleanup=True,
                startup_cleanup_delay="00:00:01",
                lights=[LIGHT_1],
                auto_tag_lights=LIGHTS_TAG,
            ),
        ),
        {
            OCC: "off",
            FAN_ENT: "on",
            FAN_TAG: "off",
            LIGHT_1: "on",
            LIGHTS_TAG: "on",
            ON_DELAY_TIMER: "idle",
            RUNON_TIMER: "idle",
        },
        [("ha_start",)],
        on_delay=inject_ent_off_tag_off,
    )
    assert ("light.turn_off", [LIGHT_1]) in r["calls"], r["calls"]
    assert r["states"][LIGHTS_TAG] == "off", r["states"]
    ok("(d) unavailable/unknown -> off does not run; off with tag off (or unavailable->off) does not abort ha_start")

    # (e) 2 switches: one off -> tag kept and run-on kept; both off -> tag cleared and run-on cancelled
    r = await run(
        bp(text, make_inputs(fan_switches=[FAN_SW_1, FAN_SW_2])),
        {OCC: "off", FAN_SW_1: "on", FAN_SW_2: "on", FAN_TAG: "on", ON_DELAY_TIMER: "idle", RUNON_TIMER: "active"},
        [("state", FAN_SW_1, "off")],
    )
    assert r["calls"] == [], r["calls"]
    assert r["states"][FAN_TAG] == "on" and r["states"][RUNON_TIMER] == "active", r["states"]
    assert ("fan_off", False) in r["triggered"], r["triggered"]

    r = await run(
        bp(text, make_inputs(fan_switches=[FAN_SW_1, FAN_SW_2])),
        {OCC: "off", FAN_SW_1: "on", FAN_SW_2: "on", FAN_TAG: "on", ON_DELAY_TIMER: "idle", RUNON_TIMER: "active"},
        [
            ("state", FAN_SW_1, "off"),
            ("state", FAN_SW_2, "off"),
        ],
    )
    assert ("input_boolean.turn_off", [FAN_TAG]) in r["calls"], r["calls"]
    assert ("timer.cancel", [RUNON_TIMER]) in r["calls"], r["calls"]
    assert r["states"][FAN_TAG] == "off" and r["states"][RUNON_TIMER] == "idle", r["states"]
    ok("(e) 2 fan_switches: one off keeps tag and run-on; both off clears tag and cancels run-on")

    # (f) fan_entity path + empty fan_entity / fan_switches / auto_tag_fan validation & legacy behaviour
    # f1: fan_entity occupied + physical off + re-on -> stays on at vacancy
    r = await run(
        bp(text, make_inputs(fan_switches=[], fan_entity=FAN_ENT)),
        {OCC: "off", FAN_ENT: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", FAN_ENT, "off"),
            ("state", FAN_ENT, "on"),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert ("fan.turn_on", [FAN_ENT]) in r["calls"], r["calls"]
    assert ("fan.turn_off", [FAN_ENT]) not in r["calls"], r["calls"]
    assert ("timer.start", [RUNON_TIMER]) not in r["calls"], r["calls"]
    assert r["states"][FAN_TAG] == "off" and r["states"][FAN_ENT] == "on", r["states"]

    # f2: fan_entity run-on active -> physical off clears tag and cancels run-on -> physical on stays on
    r = await run(
        bp(text, make_inputs(lights=[LIGHT_1], fan_switches=[], fan_entity=FAN_ENT)),
        {OCC: "off", LIGHT_1: "off", FAN_ENT: "off", FAN_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", OCC, "off"),
            ("state", FAN_ENT, "off"),
            ("state", FAN_ENT, "on"),
        ],
    )
    assert ("timer.start", [RUNON_TIMER]) in r["calls"], r["calls"]
    assert ("timer.cancel", [RUNON_TIMER]) in r["calls"], r["calls"]
    assert ("input_boolean.turn_off", [FAN_TAG]) in r["calls"], r["calls"]
    assert ("fan.turn_off", [FAN_ENT]) not in r["calls"], r["calls"]
    assert r["states"][FAN_TAG] == "off" and r["states"][RUNON_TIMER] == "idle" and r["states"][FAN_ENT] == "on", r["states"]

    # f3: empty fan_entity, fan_switches, auto_tag_fan validate cleanly (lights-only)
    r = await run(
        bp(text, make_inputs(fan_entity="", fan_switches=[], auto_tag_fan="", lights=[LIGHT_1], auto_tag_lights=LIGHTS_TAG)),
        {OCC: "off", LIGHT_1: "off", LIGHTS_TAG: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [("state", OCC, "on"), ("state", OCC, "off")],
    )
    assert r["states"][LIGHT_1] == "off" and r["states"][LIGHTS_TAG] == "off", r["states"]

    # f4: legacy (empty auto_tag_fan) with fan_switches or fan_entity validates and preserves legacy run-on shutoff
    r = await run(
        bp(text, make_inputs(lights=[LIGHT_1], auto_tag_fan="", fan_switches=[FAN_SW_1])),
        {OCC: "off", LIGHT_1: "off", FAN_SW_1: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", FAN_SW_1, "off"),
            ("state", FAN_SW_1, "on"),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert all(c[0] not in ("input_boolean.turn_on", "input_boolean.turn_off") for c in r["calls"]), r["calls"]
    assert ("homeassistant.turn_off", [FAN_SW_1]) in r["calls"], r["calls"]
    assert r["states"][FAN_SW_1] == "off", r["states"]

    r = await run(
        bp(text, make_inputs(lights=[LIGHT_1], auto_tag_fan="", fan_switches=[], fan_entity=FAN_ENT)),
        {OCC: "off", LIGHT_1: "off", FAN_ENT: "off", ON_DELAY_TIMER: "idle", RUNON_TIMER: "idle"},
        [
            # Age the initial off past the manual-off hold window.
            ("advance", 61),
            ("state", OCC, "on"),
            ("state", FAN_ENT, "off"),
            ("state", FAN_ENT, "on"),
            ("state", OCC, "off"),
            ("timer_finished", RUNON_TIMER),
        ],
    )
    assert all(c[0] not in ("input_boolean.turn_on", "input_boolean.turn_off") for c in r["calls"]), r["calls"]
    assert ("fan.turn_off", [FAN_ENT]) in r["calls"], r["calls"]
    assert r["states"][FAN_ENT] == "off", r["states"]
    ok("(f) fan_entity path, empty fan_entity/fan_switches/auto_tag_fan validation, and legacy behaviour")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
