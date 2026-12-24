"""Offline HA runtime checks for co2_ventilation; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. The blueprint is
expanded, its variables rendered, its conditions and actions run on a bare Home Assistant core,
and real HA triggers/automations are exercised to verify ownership, JSON persistence, context
loop avoidance, verify+retry, and control gating.
Usage: python tests/co2_ventilation_runtime.py
Fixtures use generic placeholder entities only.
"""

import asyncio
from datetime import datetime, timedelta
import json
import math
from pathlib import Path
import tempfile
import time

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, __version__ as HA_VERSION
from homeassistant.core import Context, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import condition as condition_helper, script as script_mod, trace as trace_mod, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/co2_ventilation/v1/co2_ventilation.yaml"

CO2 = "sensor.bedroom_co2"
FAN_A = "switch.bathroom_fan"
FAN_B = "fan.exhaust_fan"
FAN_C = "light.vent_fan"
CLIMATE_A = "climate.example_thermostat_a"
CLIMATE_B = "climate.example_thermostat_b"
CLIMATE_C = "climate.example_thermostat_c"
WIN_A = "binary_sensor.example_window_a"
WIN_B = "binary_sensor.example_window_b"
RUN_STATE = "input_text.co2_ventilation_state"
PEER_A = "input_text.example_peer_a_co2_state"
PEER_B = "input_text.example_peer_b_co2_state"
OVERRIDE = "input_boolean.co2_override"
BLOCKER_A = "input_boolean.co2_blocker_a"
BLOCKER_B = "binary_sensor.co2_blocker_b"
EXTRA_BOOL = "input_boolean.co2_extra"
THIS = "automation.example_co2_ventilation"
SLUG = "example_co2_ventilation"

_real_now = dt_util.now
_clock = [None]  # (base_utc_datetime, offset_s, mono_start) when shifted inside run()


def fake_now(time_zone=None):
    if _clock[0] is not None:
        base, offset_s, mono_start = _clock[0]
        tz = time_zone or dt_util.get_default_time_zone()
        return (base + timedelta(seconds=offset_s + (time.monotonic() - mono_start))).astimezone(tz)
    return _real_now(time_zone)


dt_util.now = fake_now


def hms_at(hours=0, minutes=0, seconds=0, base=None):
    ref = base if base is not None else fake_now()
    return (ref + timedelta(hours=hours, minutes=minutes, seconds=seconds)).strftime("%H:%M:%S")


def window(active=True, base=None):
    """Return (window_start, window_end) bracketing ref when active=True, else in the future."""
    if active:
        return (hms_at(hours=-1, base=base), hms_at(hours=2, base=base))
    return (hms_at(hours=2, base=base), hms_at(hours=4, base=base))


def inputs(in_window=True, base=None, **extra):
    start, end = window(in_window, base=base)
    cfg = {
        "co2_sensor": CO2,
        "fans": [FAN_A, FAN_B],
        "run_state": RUN_STATE,
        "co2_enabled": True,
        "co2_on_threshold": 1000,
        "co2_on_for": {"hours": 0, "minutes": 10, "seconds": 0},
        "co2_off_threshold": 800,
        "co2_off_for": {"hours": 0, "minutes": 5, "seconds": 0},
        "min_run": {"hours": 0, "minutes": 10, "seconds": 0},
        "max_run": {"hours": 0, "minutes": 30, "seconds": 0},
        "window_start": start,
        "window_end": end,
        "schedule_enabled": True,
        "schedule_time": "03:00:00",
        "schedule_duration": {"hours": 0, "minutes": 30, "seconds": 0},
        "cooldown": {"hours": 0, "minutes": 30, "seconds": 0},
    }
    cfg.update(extra)
    return cfg


def full_inputs(in_window=True, base=None, **extra):
    return inputs(
        in_window,
        base=base,
        automation_override=OVERRIDE,
        blocking_entities=[BLOCKER_A, BLOCKER_B],
        **extra,
    )


def hvac_inputs(in_window=True, base=None, hvac_fans=None, **extra):
    return full_inputs(
        in_window,
        base=base,
        fans=[],
        hvac_fans=[CLIMATE_A, CLIMATE_B] if hvac_fans is None else hvac_fans,
        **extra,
    )


def open_inputs(in_window=False, base=None, open_sensors=None, with_co2_sensor=False, **extra):
    cfg = full_inputs(
        in_window,
        base=base,
        co2_enabled=extra.pop("co2_enabled", False),
        schedule_enabled=extra.pop("schedule_enabled", False),
        open_sensors=[WIN_A, WIN_B] if open_sensors is None else open_sensors,
        **extra,
    )
    if not with_co2_sensor:
        cfg.pop("co2_sensor", None)
    return cfg


def climate_state(
    hvac_mode="heat",
    fan_mode="auto",
    *,
    current_temperature=68,
    temperature=70,
    fan_modes=("on", "auto", "circulate"),
    ctx=None,
    ts=None,
):
    if hvac_mode in ("unavailable", "unknown"):
        return (hvac_mode, {}, ctx, ts)
    attrs = {
        "fan_mode": fan_mode,
        "fan_modes": list(fan_modes),
        "current_temperature": current_temperature,
        "temperature": temperature,
    }
    return (hvac_mode, attrs, ctx, ts)


def base_states(
    co2="1100",
    fan_a="off",
    fan_b="off",
    fan_c="off",
    run_state="",
    override="off",
    blocker_a="off",
    blocker_b="off",
    extra="on",
    fan_ts=None,
    **extra_states,
):
    out = {
        CO2: (str(co2), {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}, None),
        FAN_A: (fan_a, {}, None, fan_ts),
        FAN_B: (fan_b, {}, None, fan_ts),
        FAN_C: (fan_c, {}, None, fan_ts),
        RUN_STATE: (run_state if isinstance(run_state, str) else json.dumps(run_state, separators=(",", ":")), {}, None),
        OVERRIDE: (override, {}, None),
        BLOCKER_A: (blocker_a, {}, None),
        BLOCKER_B: (blocker_b, {}, None),
        EXTRA_BOOL: (extra, {}, None),
        WIN_A: ("off", {}, None),
        WIN_B: ("off", {}, None),
    }
    out.update(extra_states)
    return out


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {"id": SLUG, "alias": "Example CO2 Ventilation", "use_blueprint": {"path": "test.yaml", "input": bp_inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def trig(trig_id, entity=None, frm=None, to=None, to_ctx=None, frm_ctx=None, to_ts=None, frm_attrs=None, to_attrs=None):
    out = {"platform": "test", "id": trig_id, "entity_id": entity}
    if frm is not None:
        out["from_state"] = State(entity or FAN_A, frm, attributes=frm_attrs or {}, context=frm_ctx)
    if to is not None:
        lc = datetime.fromtimestamp(to_ts, tz=dt_util.UTC) if to_ts is not None else None
        out["to_state"] = State(entity or FAN_A, to, attributes=to_attrs or {}, last_changed=lc, context=to_ctx)
    return out


class Result:
    def __init__(self):
        self.calls = []
        self.logs = []
        self.logbook = []
        self.stop = None
        self.finals = {}
        self.final_attrs = {}
        self.cond_passed = None
        self.record = None

    def sends(self, entity, service=None):
        return [c for c in self.calls if c[1] == entity and (service is None or c[0] == service)]


class Rig:
    def __init__(self, hass, drop, on_call=None):
        self.hass = hass
        self.drop = drop
        self.on_call = on_call
        self.n = {}
        self.res = Result()

    def ents(self, call):
        e = call.data.get("entity_id", [])
        return [e] if isinstance(e, str) else list(e)

    def bump(self, key):
        self.n[key] = self.n.get(key, 0) + 1
        return self.n[key]

    def register(self):
        hass = self.hass

        async def ha_turn_on(call):
            for e in self.ents(call):
                self.res.calls.append(("homeassistant.turn_on", e, call.context))
                cnt = self.bump(e)
                if self.drop(e, cnt, "turn_on"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                hass.states.async_set(e, "on", st.attributes if st else {}, context=call.context, timestamp=fake_now().timestamp())
                if self.on_call:
                    await self.on_call("turn_on", e, cnt, hass, call)

        async def ha_turn_off(call):
            for e in self.ents(call):
                self.res.calls.append(("homeassistant.turn_off", e, call.context))
                cnt = self.bump(e)
                if self.drop(e, cnt, "turn_off"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                hass.states.async_set(e, "off", st.attributes if st else {}, context=call.context, timestamp=fake_now().timestamp())
                if self.on_call:
                    await self.on_call("turn_off", e, cnt, hass, call)

        async def text_set_value(call):
            val = str(call.data["value"])
            for e in self.ents(call):
                self.res.calls.append(("input_text.set_value", e, val))
                cnt = self.bump(e)
                if len(val) > 255 or self.drop(e, cnt, "set_value"):
                    raise HomeAssistantError("input_text.set_value failed")
                st = hass.states.get(e)
                max_attr = st.attributes.get("max") if st else None
                if isinstance(max_attr, (int, float)) and not isinstance(max_attr, bool) and max_attr > 0 and len(val) > int(max_attr):
                    raise HomeAssistantError(f"value exceeds max length {int(max_attr)}")
                hass.states.async_set(e, val, st.attributes if st else {}, context=call.context, timestamp=fake_now().timestamp())
                if self.on_call:
                    await self.on_call("set_value", e, cnt, hass, call)

        async def log_write(call):
            self.res.logs.append(dict(call.data))

        async def logbook_log(call):
            self.res.logbook.append(dict(call.data))

        async def climate_set_fan_mode(call):
            fan_mode = str(call.data["fan_mode"])
            for e in self.ents(call):
                self.res.calls.append(("climate.set_fan_mode", e, fan_mode, call.context))
                cnt = self.bump(e)
                if self.drop(e, cnt, "set_fan_mode"):
                    raise HomeAssistantError("thermostat did not respond")
                st = hass.states.get(e)
                attrs = dict(st.attributes) if st else {}
                attrs["fan_mode"] = fan_mode
                hass.states.async_set(e, st.state if st else "heat", attrs, context=call.context, timestamp=fake_now().timestamp())
                if self.on_call:
                    await self.on_call("set_fan_mode", e, cnt, hass, call)

        hass.services.async_register("homeassistant", "turn_on", ha_turn_on)
        hass.services.async_register("homeassistant", "turn_off", ha_turn_off)
        hass.services.async_register("climate", "set_fan_mode", climate_set_fan_mode)
        hass.services.async_register("input_text", "set_value", text_set_value)
        hass.services.async_register("system_log", "write", log_write)
        hass.services.async_register("logbook", "log", logbook_log)


async def run(
    text,
    bp_inputs,
    trigger,
    *,
    states,
    drop=None,
    on_call=None,
    settle=0.05,
    manual=False,
    skip_conditions=False,
    offset_s=0.0,
    this_ctx=None,
    run_ctx=None,
):
    """Run the blueprint once for `trigger` and return a Result."""
    text = text.replace("verify_settle_s: 5", f"verify_settle_s: {settle}")
    _clock[0] = (_real_now(dt_util.UTC), offset_s, time.monotonic())
    with tempfile.TemporaryDirectory(prefix="co2-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)
        rig = Rig(hass, drop or (lambda *a: False), on_call=on_call)
        rig.register()
        now_ts = fake_now().timestamp()
        effective_ctx = run_ctx or Context()
        for entity_id, entry in states.items():
            state, attrs, ctx = entry[:3]
            ts = entry[3] if len(entry) > 3 and entry[3] is not None else now_ts
            hass.states.async_set(entity_id, state, attrs, context=ctx, timestamp=ts)
        hass.states.async_set(THIS, "on", {"id": SLUG}, context=this_ctx or effective_ctx, timestamp=now_ts)
        await hass.async_block_till_done()

        valid = expand(text, bp_inputs)
        actions = await async_validate_actions_config(hass, valid["actions"])
        conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
        trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
        cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, None, "co2-test")
        script = Script(hass, actions, "co2-test", "automation", script_mode=valid["mode"], max_runs=valid["max"])
        run_vars = {"trigger": {"platform": None}} if manual else {"trigger": trigger}
        run_vars["this"] = hass.states.get(THIS)
        variables = valid["variables"].async_render(hass, {**trigger_vars, **run_vars})

        try:
            trace_mod.trace_clear()
            passed = True if skip_conditions else cond_fn(variables)
            rig.res.cond_passed = passed
            if passed:
                await script.async_run(variables, effective_ctx)
            trace_d = trace_mod.trace_get(clear=False) or {}
            for elems in trace_d.values():
                for el in elems:
                    res_d = el.as_dict().get("result") or {}
                    if "stop" in res_d:
                        rig.res.stop = res_d["stop"]
            await hass.async_block_till_done()
            for entity_id in states:
                st = hass.states.get(entity_id)
                rig.res.finals[entity_id] = st.state if st else None
                rig.res.final_attrs[entity_id] = dict(st.attributes) if st else {}
            rs = hass.states.get(RUN_STATE)
            if rs and rs.state.startswith("{"):
                try:
                    rig.res.record = json.loads(rs.state)
                except ValueError:
                    rig.res.record = None
            return rig.res
        finally:
            _clock[0] = None
            await script.async_stop()
            await hass.async_stop()


async def run_triggers(text, bp_inputs, *, states, steps, offset_s=0.0):
    """Attach real HA triggers and replay state changes; return fired trigger tuples."""
    _clock[0] = (_real_now(dt_util.UTC), offset_s, time.monotonic())
    with tempfile.TemporaryDirectory(prefix="co2-trig-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)
        for entity_id, entry in states.items():
            state, attrs, ctx = entry[:3]
            hass.states.async_set(entity_id, state, attrs, context=ctx)
        await hass.async_block_till_done()

        valid = expand(text, bp_inputs)
        triggers = await async_validate_trigger_config(hass, valid["triggers"])
        trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
        fired = []

        async def on_trigger(run_variables, context=None):
            t = run_variables.get("trigger", {})
            fired.append((t.get("id"), t.get("entity_id"), t.get("attribute")))

        unsub = await async_initialize_triggers(
            hass,
            triggers,
            on_trigger,
            "automation",
            "co2-trig-test",
            lambda *a, **kw: None,
            variables=trigger_vars,
        )
        try:
            for step in steps:
                kind = step[0]
                if kind == "sleep":
                    await asyncio.sleep(step[1])
                elif kind == "set":
                    _, entity_id, state, attrs = step
                    hass.states.async_set(entity_id, state, attrs)
                elif kind == "fire":
                    _, event_type, event_data = step
                    hass.bus.async_fire(event_type, event_data)
                await hass.async_block_till_done()
            return fired
        finally:
            if unsub:
                unsub()
            _clock[0] = None
            await hass.async_stop()


def sends(res, entity, service=None):
    return len(res.sends(entity, service))


def dropped(entity, *nth):
    return lambda e, n, kind: e == entity and (not nth or n in nth)


async def day_profile_cases(text, now_ts, ok):
    """Day-profile runtime cases (D1-D9 + T2b); also runnable standalone."""
    # Day profile (1.5.0): night 900/700 inside the window, day 1000/800 outside it.
    def day_cfg(in_window=False, **extra):
        cfg = dict(
            co2_on_threshold=900,
            co2_off_threshold=700,
            day_profile_enabled=True,
            day_co2_on_threshold=1000,
            day_co2_on_for={"hours": 0, "minutes": 10, "seconds": 0},
            day_co2_off_threshold=800,
            day_co2_off_for={"hours": 0, "minutes": 5, "seconds": 0},
            day_min_run={"hours": 0, "minutes": 10, "seconds": 0},
            day_max_run={"hours": 0, "minutes": 30, "seconds": 0},
            day_cooldown={"hours": 0, "minutes": 30, "seconds": 0},
        )
        cfg.update(extra)
        return full_inputs(in_window, **cfg)

    dnow = int(_real_now().timestamp())

    # D1. Day profile off behaves like 1.4.0: window_end stops a co2 run.
    rec_d1 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 1100, "n": 0}
    r_d1 = await run(
        text,
        full_inputs(in_window=False, day_profile_enabled=False),
        trig("window_end"),
        states=base_states(co2="1100", fan_a="on", run_state=rec_d1, fan_ts=rec_d1["s"]),
    )
    assert r_d1.finals[FAN_A] == "off" and r_d1.record["f"] == [], (r_d1.finals, r_d1.record)
    ok("day D1: day profile off keeps 1.4.0 behaviour (window_end stops co2 run)")

    # D2. Day start at the day threshold (1000), not the night one (900).
    r_d2_low = await run(
        text,
        day_cfg(in_window=False),
        trig("co2_high", CO2),
        states=base_states(co2="950"),
    )
    assert r_d2_low.calls == [] and r_d2_low.finals[FAN_A] == "off", r_d2_low.calls
    r_d2 = await run(
        text,
        day_cfg(in_window=False),
        trig("co2_high_day", CO2),
        states=base_states(co2="1050"),
    )
    assert r_d2.finals[FAN_A] == "on" and r_d2.record["r"] == "co2", r_d2.record
    assert r_d2.record["u"] == r_d2.record["s"] + 1800, r_d2.record
    ok("day D2: outside window starts at day on threshold, ignores night crossing")

    # D3. Night start at the night threshold (900) while the day profile is on.
    # Night max_run (2 h) differs from day max_run (1 h) to prove which one applied.
    r_d3 = await run(
        text,
        day_cfg(in_window=True, max_run={"hours": 2, "minutes": 0, "seconds": 0}, day_max_run={"hours": 1, "minutes": 0, "seconds": 0}),
        trig("co2_high", CO2),
        states=base_states(co2="950"),
    )
    assert r_d3.finals[FAN_A] == "on" and r_d3.record["r"] == "co2", r_d3.record
    assert r_d3.record["u"] == r_d3.record["s"] + 7200, r_d3.record
    ok("day D3: inside window starts at night on threshold with day profile on (night max_run 2 h)")

    # D4. Night run crossing window_end continues, then stops on the day off threshold.
    rec_d4 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 5000, "n": 0}
    r_d4_cont = await run(
        text,
        day_cfg(in_window=False),
        trig("window_end"),
        states=base_states(co2="850", fan_a="on", run_state=rec_d4, fan_ts=rec_d4["s"]),
    )
    assert r_d4_cont.calls == [] and r_d4_cont.finals[FAN_A] == "on", (r_d4_cont.calls, r_d4_cont.finals)
    assert r_d4_cont.record["f"] == [FAN_A], r_d4_cont.record
    r_d4_stop = await run(
        text,
        day_cfg(in_window=False),
        trig("co2_low_day", CO2),
        states=base_states(co2="750", fan_a="on", run_state=rec_d4, fan_ts=rec_d4["s"]),
    )
    assert r_d4_stop.finals[FAN_A] == "off" and r_d4_stop.record["f"] == [], (r_d4_stop.finals, r_d4_stop.record)
    assert r_d4_stop.record["n"] >= dnow + 1790, r_d4_stop.record
    assert "co2_low" in r_d4_stop.logbook[0]["message"], r_d4_stop.logbook
    ok("day D4: night run survives window_end, stops on day off threshold")

    # D5. Boundary stop: at window_end, CO2 already below day off and past day min_run.
    rec_d5 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 5000, "n": 0}
    r_d5 = await run(
        text,
        day_cfg(in_window=False),
        trig("window_end"),
        states=base_states(co2="750", fan_a="on", run_state=rec_d5, fan_ts=rec_d5["s"]),
    )
    assert r_d5.finals[FAN_A] == "off" and r_d5.record["f"] == [], (r_d5.finals, r_d5.record)
    assert "co2_low" in r_d5.logbook[0]["message"], r_d5.logbook
    ok("day D5: window_end stops co2 run already below day off past day min_run")

    # D6. Boundary start at window_end when idle and CO2 is above the day on threshold.
    r_d6 = await run(
        text,
        day_cfg(in_window=False),
        trig("window_end"),
        states=base_states(co2="1050"),
    )
    assert r_d6.finals[FAN_A] == "on" and r_d6.record["r"] == "co2", r_d6.record
    assert r_d6.record["u"] == r_d6.record["s"] + 1800, r_d6.record
    ok("day D6: window_end starts idle run above day on threshold")

    # D7. Day max_run (1 h) bounds the run and day cooldown (60 min) is written at stop.
    r_d7 = await run(
        text,
        day_cfg(in_window=False, day_max_run={"hours": 1, "minutes": 0, "seconds": 0}, day_cooldown={"hours": 1, "minutes": 0, "seconds": 0}),
        trig("co2_high_day", CO2),
        states=base_states(co2="1050"),
    )
    assert r_d7.finals[FAN_A] == "on", r_d7.finals
    assert r_d7.record["u"] == r_d7.record["s"] + 3600, r_d7.record
    rec_d7 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 2900, "n": 0}
    r_d7_stop = await run(
        text,
        day_cfg(in_window=False, day_max_run={"hours": 1, "minutes": 0, "seconds": 0}, day_cooldown={"hours": 1, "minutes": 0, "seconds": 0}),
        trig("co2_low_day", CO2),
        states=base_states(co2="750", fan_a="on", run_state=rec_d7, fan_ts=rec_d7["s"]),
    )
    assert r_d7_stop.finals[FAN_A] == "off" and r_d7_stop.record["f"] == [], (r_d7_stop.finals, r_d7_stop.record)
    assert r_d7_stop.record["n"] >= dnow + 3590, r_d7_stop.record
    ok("day D7: day max_run bounds the run, day cooldown written at stop")

    # D8. All-day window (start == end) ignores the day profile.
    allday_cfg = day_cfg()
    allday_cfg.update(window_start="00:00:00", window_end="00:00:00")
    r_d8 = await run(
        text,
        allday_cfg,
        trig("co2_high", CO2),
        states=base_states(co2="950"),
    )
    assert r_d8.finals[FAN_A] == "on" and r_d8.record["r"] == "co2", r_d8.record
    rec_d8 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 1100, "n": 0}
    r_d8_we = await run(
        text,
        allday_cfg,
        trig("window_end"),
        states=base_states(co2="1100", fan_a="on", run_state=rec_d8, fan_ts=rec_d8["s"]),
    )
    assert r_d8_we.calls == [] and r_d8_we.finals[FAN_A] == "on", (r_d8_we.calls, r_d8_we.finals)
    ok("day D8: all-day window uses night thresholds, window_end never stops")

    # D9. HVAC peer sharing still works with the day profile on (peer runs night settings).
    def peer_entry_d9(rec):
        val = rec if isinstance(rec, str) else json.dumps(rec, separators=(",", ":"))
        return (val, {"max": 255}, None)

    peer_cfg_d9 = day_cfg(in_window=False, fans=[], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A])
    peer_night_rec = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": dnow - 300, "a": dnow - 300, "u": dnow + 1500, "n": 0}
    # Below the day on threshold: no start even though the night threshold is passed.
    r_d9_low = await run(
        text,
        peer_cfg_d9,
        trig("co2_high", CO2),
        states=base_states(
            co2="950",
            **{
                CLIMATE_A: climate_state("heat", "on"),
                PEER_A: peer_entry_d9(peer_night_rec),
            },
        ),
    )
    assert r_d9_low.calls == [] and r_d9_low.record is None, (r_d9_low.calls, r_d9_low.record)
    # Above the day on threshold: starts and joins the peer-owned thermostat without commanding it.
    r_d9 = await run(
        text,
        peer_cfg_d9,
        trig("co2_high_day", CO2),
        states=base_states(
            co2="1050",
            **{
                CLIMATE_A: climate_state("heat", "on"),
                PEER_A: peer_entry_d9(peer_night_rec),
            },
        ),
    )
    assert sends(r_d9, CLIMATE_A) == 0, r_d9.calls
    assert r_d9.record["h"] == [CLIMATE_A] and r_d9.record["r"] == "co2", r_d9.record
    # Stop while the peer still owns the thermostat: reset skipped, ownership cleared.
    rec_d9 = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": dnow - 700, "a": dnow - 700, "u": dnow - 5, "n": 0}
    r_d9_stop = await run(
        text,
        peer_cfg_d9,
        trig("run_end"),
        states=base_states(
            co2="1050",
            run_state=rec_d9,
            **{
                CLIMATE_A: climate_state("heat", "on"),
                PEER_A: peer_entry_d9(peer_night_rec),
            },
        ),
    )
    assert sends(r_d9_stop, CLIMATE_A, "climate.set_fan_mode") == 0, r_d9_stop.calls
    assert r_d9_stop.record["h"] == [] and r_d9_stop.final_attrs[CLIMATE_A]["fan_mode"] == "on", (
        r_d9_stop.record, r_d9_stop.final_attrs,
    )
    ok("day D9: peer-owned HVAC joins without command, reset skipped while peer owns")

    # T2b (1.5.0): cooldown_end re-checks idle state; each profile uses only its own triggers.
    idle_expired = {"f": [], "r": "co2", "s": dnow - 5000, "a": dnow - 5000, "u": dnow - 4000, "n": dnow - 5}

    # E1. cooldown_end starts an idle run above the active profile's threshold (day, then night).
    r_e1 = await run(
        text,
        day_cfg(in_window=False),
        trig("cooldown_end"),
        states=base_states(co2="1050", run_state=dict(idle_expired)),
    )
    assert r_e1.finals[FAN_A] == "on" and r_e1.record["r"] == "co2", r_e1.record
    assert r_e1.record["u"] == r_e1.record["s"] + 1800, r_e1.record
    r_e1n = await run(
        text,
        day_cfg(in_window=True),
        trig("cooldown_end"),
        states=base_states(co2="950", run_state=dict(idle_expired)),
    )
    assert r_e1n.finals[FAN_A] == "on" and r_e1n.record["r"] == "co2", r_e1n.record
    ok("day E1: cooldown_end starts idle run above the active threshold (day and night)")

    # E2. No start while override is on, or when CO2 is below the threshold.
    r_e2_ovr = await run(
        text,
        day_cfg(in_window=False),
        trig("cooldown_end"),
        states=base_states(co2="1050", override="on", run_state=dict(idle_expired)),
    )
    assert r_e2_ovr.calls == [] and r_e2_ovr.finals[FAN_A] == "off", r_e2_ovr.calls
    r_e2_low = await run(
        text,
        day_cfg(in_window=False),
        trig("cooldown_end"),
        states=base_states(co2="750", run_state=dict(idle_expired)),
    )
    assert r_e2_low.calls == [] and r_e2_low.finals[FAN_A] == "off", r_e2_low.calls
    ok("day E2: cooldown_end does not start while override is on or CO2 is below threshold")

    # E3. Profile off: cooldown_end starts inside the window, none outside it.
    r_e3_in = await run(
        text,
        full_inputs(in_window=True, day_profile_enabled=False),
        trig("cooldown_end"),
        states=base_states(co2="1050", run_state=dict(idle_expired)),
    )
    assert r_e3_in.finals[FAN_A] == "on" and r_e3_in.record["r"] == "co2", r_e3_in.record
    r_e3_out = await run(
        text,
        full_inputs(in_window=False, day_profile_enabled=False),
        trig("cooldown_end"),
        states=base_states(co2="1050", run_state=dict(idle_expired)),
    )
    assert r_e3_out.calls == [] and r_e3_out.finals[FAN_A] == "off", r_e3_out.calls
    ok("day E3: profile off keeps 1.4.0 window gating for cooldown_end")

    # E4. Day ignores the raw co2_high trigger even above the day threshold (Decision 15).
    r_e4 = await run(
        text,
        day_cfg(in_window=False),
        trig("co2_high", CO2),
        states=base_states(co2="1050"),
    )
    assert r_e4.calls == [] and r_e4.finals[FAN_A] == "off", r_e4.calls
    ok("day E4: day ignores raw co2_high above the day threshold (day trigger still starts, D2)")

    # E5. Night ignores co2_low_day; raw co2_low still stops (Decision 15 mirror gap).
    rec_e5 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 5000, "n": 0}
    r_e5_day = await run(
        text,
        day_cfg(in_window=True),
        trig("co2_low_day", CO2),
        states=base_states(co2="650", fan_a="on", run_state=dict(rec_e5), fan_ts=rec_e5["s"]),
    )
    assert r_e5_day.finals[FAN_A] == "on" and r_e5_day.record["f"] == [FAN_A], (r_e5_day.finals, r_e5_day.record)
    r_e5_raw = await run(
        text,
        day_cfg(in_window=True),
        trig("co2_low", CO2),
        states=base_states(co2="650", fan_a="on", run_state=dict(rec_e5), fan_ts=rec_e5["s"]),
    )
    assert r_e5_raw.finals[FAN_A] == "off" and r_e5_raw.record["f"] == [], (r_e5_raw.finals, r_e5_raw.record)
    ok("day E5: night ignores co2_low_day, raw co2_low still stops")

    # E6. window_start stops a night run already below the night off threshold, else continues.
    r_e6 = await run(
        text,
        day_cfg(in_window=True),
        trig("window_start"),
        states=base_states(co2="650", fan_a="on", run_state=dict(rec_e5), fan_ts=rec_e5["s"]),
    )
    assert r_e6.finals[FAN_A] == "off" and r_e6.record["f"] == [], (r_e6.finals, r_e6.record)
    assert "co2_low" in r_e6.logbook[0]["message"], r_e6.logbook
    r_e6_cont = await run(
        text,
        day_cfg(in_window=True),
        trig("window_start"),
        states=base_states(co2="950", fan_a="on", run_state=dict(rec_e5), fan_ts=rec_e5["s"]),
    )
    assert r_e6_cont.finals[FAN_A] == "on" and r_e6_cont.record["f"] == [FAN_A], (r_e6_cont.finals, r_e6_cont.record)
    ok("day E6: window_start stops night run below night off threshold, continues above")

    # E7. window_end start blocked by cooldown, then started by cooldown_end.
    rec_e7_cd = {"f": [], "r": "co2", "s": dnow - 5000, "a": dnow - 5000, "u": dnow - 4000, "n": dnow + 600}
    r_e7_we = await run(
        text,
        day_cfg(in_window=False),
        trig("window_end"),
        states=base_states(co2="1050", run_state=dict(rec_e7_cd)),
    )
    assert r_e7_we.calls == [] and r_e7_we.finals[FAN_A] == "off", r_e7_we.calls
    r_e7_ce = await run(
        text,
        day_cfg(in_window=False),
        trig("cooldown_end"),
        states=base_states(co2="1050", run_state=dict(idle_expired)),
    )
    assert r_e7_ce.finals[FAN_A] == "on" and r_e7_ce.record["r"] == "co2", r_e7_ce.record
    ok("day E7: window_end start blocked by cooldown, cooldown_end starts after expiry")

    # E8. ha_start / manual reconcile starts an idle day run above the day threshold.
    r_e8_ha = await run(
        text,
        day_cfg(in_window=False),
        trig("ha_start"),
        states=base_states(co2="1050", run_state=""),
    )
    assert r_e8_ha.finals[FAN_A] == "on" and r_e8_ha.record["r"] == "co2", r_e8_ha.record
    r_e8_man = await run(
        text,
        day_cfg(in_window=False),
        None,
        states=base_states(co2="1050", run_state=""),
        manual=True,
        skip_conditions=True,
    )
    assert r_e8_man.finals[FAN_A] == "on" and r_e8_man.record["r"] == "co2", r_e8_man.record
    ok("day E8: ha_start and manual start idle day run above day threshold")

    # E9. Per-profile off >= on suppression: that profile's co2_low never stops.
    cfg_e9_day = day_cfg(in_window=False, day_co2_on_threshold=1000, day_co2_off_threshold=1100)
    rec_e9 = {"f": [FAN_A], "r": "co2", "s": dnow - 700, "u": dnow + 5000, "n": 0}
    r_e9_day = await run(
        text,
        cfg_e9_day,
        trig("co2_low_day", CO2),
        states=base_states(co2="1050", fan_a="on", run_state=dict(rec_e9), fan_ts=rec_e9["s"]),
    )
    assert r_e9_day.finals[FAN_A] == "on" and r_e9_day.record["f"] == [FAN_A], (r_e9_day.finals, r_e9_day.record)
    cfg_e9_night = day_cfg(in_window=True, co2_on_threshold=900, co2_off_threshold=950)
    r_e9_night = await run(
        text,
        cfg_e9_night,
        trig("co2_low", CO2),
        states=base_states(co2="920", fan_a="on", run_state=dict(rec_e9), fan_ts=rec_e9["s"]),
    )
    assert r_e9_night.finals[FAN_A] == "on" and r_e9_night.record["f"] == [FAN_A], (r_e9_night.finals, r_e9_night.record)
    ok("day E9: off >= on suppresses that profile's co2_low stops")

    # E10. Real HA trigger: cooldown_end fires when idle cooldown expires, not otherwise.
    fired_ce = await run_triggers(
        text,
        day_cfg(in_window=False),
        states=base_states(co2="1050", run_state={"f": [], "r": "co2", "s": dnow - 5000, "u": dnow - 4000, "n": dnow + 3600}),
        steps=[
            ("set", RUN_STATE, json.dumps({"f": [], "r": "co2", "s": dnow - 5000, "u": dnow - 4000, "n": dnow - 1}), {}),
            ("sleep", 0.05),
            ("set", RUN_STATE, json.dumps({"f": [], "r": "co2", "s": dnow - 5000, "u": dnow - 4000, "n": dnow + 3600}), {}),
            ("sleep", 0.05),
            ("set", RUN_STATE, json.dumps({"f": [FAN_A], "r": "co2", "s": dnow - 100, "u": dnow + 1700, "n": dnow - 1}), {}),
            ("sleep", 0.05),
        ],
    )
    assert fired_ce == [("cooldown_end", RUN_STATE, None)], fired_ce
    ok("day E10: cooldown_end trigger fires on idle cooldown expiry only")


async def main():
    text = (ROOT / SOURCE).read_text()
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    now_dt = _real_now()
    now_ts = int(now_dt.timestamp())

    # 1. CO2 start in window / outside window / during cooldown / window_start reconcile
    r = await run(text, full_inputs(in_window=True), trig("co2_high", CO2), states=base_states(co2="1050"))
    assert r.finals[FAN_A] == "on" and r.finals[FAN_B] == "on", r.finals
    assert r.record is not None and set(r.record["f"]) == {FAN_A, FAN_B}, r.record
    assert r.record["r"] == "co2" and r.record["s"] <= r.record["a"] <= r.record["s"] + 2 and r.record["u"] == r.record["s"] + 1800, r.record
    assert len(r.logbook) == 1 and "co2" in r.logbook[0]["message"] and "1050 ppm" in r.logbook[0]["message"], r.logbook

    # Outside window -> no start
    r_out = await run(text, full_inputs(in_window=False), trig("co2_high", CO2), states=base_states(co2="1200"))
    assert r_out.calls == [] and r_out.finals[FAN_A] == "off" and r_out.finals[FAN_B] == "off", r_out.calls

    # During cooldown -> no start
    cd_rec = {"f": [], "r": "co2", "s": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 600}
    r_cd = await run(text, full_inputs(in_window=True), trig("co2_high", CO2), states=base_states(co2="1200", run_state=cd_rec))
    assert r_cd.calls == [] and r_cd.finals[FAN_A] == "off", r_cd.calls

    # window_start reconciles when CO2 already > threshold
    r_ws = await run(text, full_inputs(in_window=True), trig("window_start"), states=base_states(co2="1050"))
    assert r_ws.finals[FAN_A] == "on" and r_ws.finals[FAN_B] == "on" and r_ws.record["r"] == "co2", r_ws.record
    ok("co2 start: in window starts, outside window blocked, cooldown blocked, window_start reconciles")

    # 2. co2_low before and after min_run
    # Before min_run (started 300 s ago, min_run 600 s) -> stays on
    rec_young = {"f": [FAN_A, FAN_B], "r": "co2", "s": now_ts - 300, "u": now_ts + 1500, "n": 0}
    r_early = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_low", CO2),
        states=base_states(co2="750", fan_a="on", fan_b="on", run_state=rec_young),
    )
    assert r_early.calls == [] and r_early.finals[FAN_A] == "on" and r_early.finals[FAN_B] == "on", r_early.calls

    # After min_run (started 700 s ago, min_run 600 s) -> stops, clears f, sets cooldown n
    rec_old = {"f": [FAN_A, FAN_B], "r": "co2", "s": now_ts - 700, "u": now_ts + 1100, "n": 0}
    r_low = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_low", CO2),
        states=base_states(co2="750", fan_a="on", fan_b="on", run_state=rec_old, fan_ts=rec_old["s"]),
    )
    assert r_low.finals[FAN_A] == "off" and r_low.finals[FAN_B] == "off", r_low.finals
    assert r_low.record["f"] == [] and r_low.record["o"] == [] and r_low.record["n"] >= now_ts + 1790, r_low.record
    assert len(r_low.logbook) == 1 and "co2_low" in r_low.logbook[0]["message"] and "750 ppm" in r_low.logbook[0]["message"], r_low.logbook

    # co2_low does NOT stop a scheduled run
    rec_sched = {"f": [FAN_A], "r": "sched", "s": now_ts - 700, "u": now_ts + 1100, "n": 0}
    r_low_sched = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_low", CO2),
        states=base_states(co2="700", fan_a="on", run_state=rec_sched, fan_ts=rec_sched["s"]),
    )
    assert r_low_sched.calls == [] and r_low_sched.finals[FAN_A] == "on", r_low_sched.calls
    ok("co2_low: blocked before min_run, stops after min_run, never stops sched run")

    # 3. max_run end (run_end)
    rec_due = {"f": [FAN_A, FAN_B], "r": "co2", "s": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(co2="1100", fan_a="on", fan_b="on", run_state=rec_due, fan_ts=rec_due["s"]),
    )
    assert r_end.finals[FAN_A] == "off" and r_end.finals[FAN_B] == "off", r_end.finals
    assert r_end.record["f"] == [] and r_end.record["o"] == [] and r_end.record["n"] >= now_ts + 1790, r_end.record
    assert "run_end" in r_end.logbook[0]["message"], r_end.logbook
    ok("max_run / run_end: stops owned fans, clears f, sets cooldown, logs entry")

    # 4. window_end ends co2 run but not sched run; window crossing midnight & start == end
    rec_co2 = {"f": [FAN_A], "r": "co2", "s": now_ts - 300, "u": now_ts + 1500, "n": 0}
    r_we_co2 = await run(
        text,
        full_inputs(in_window=False),
        trig("window_end"),
        states=base_states(co2="1100", fan_a="on", run_state=rec_co2, fan_ts=rec_co2["s"]),
    )
    assert r_we_co2.finals[FAN_A] == "off" and r_we_co2.record["f"] == [], (r_we_co2.finals, r_we_co2.record)

    rec_sched2 = {"f": [FAN_A], "r": "sched", "s": now_ts - 300, "u": now_ts + 1500, "n": 0}
    r_we_sched = await run(
        text,
        full_inputs(in_window=False),
        trig("window_end"),
        states=base_states(co2="1100", fan_a="on", run_state=rec_sched2, fan_ts=rec_sched2["s"]),
    )
    assert r_we_sched.calls == [] and r_we_sched.finals[FAN_A] == "on", r_we_sched.calls

    # Midnight crossing: 22:00:00 -> 07:00:00 at 23:30, 01:00, and 12:00
    d_2330 = (now_dt.replace(hour=23, minute=30, second=0, microsecond=0) - now_dt).total_seconds()
    d_0100 = (now_dt.replace(hour=1, minute=0, second=0, microsecond=0) - now_dt).total_seconds()
    d_1200 = (now_dt.replace(hour=12, minute=0, second=0, microsecond=0) - now_dt).total_seconds()
    mc_cfg = full_inputs(window_start="22:00:00", window_end="07:00:00")
    r_2330 = await run(text, mc_cfg, trig("co2_high", CO2), states=base_states(co2="1100"), offset_s=d_2330)
    assert r_2330.finals[FAN_A] == "on", r_2330.finals
    r_0100 = await run(text, mc_cfg, trig("co2_high", CO2), states=base_states(co2="1100"), offset_s=d_0100)
    assert r_0100.finals[FAN_A] == "on", r_0100.finals
    r_1200 = await run(text, mc_cfg, trig("co2_high", CO2), states=base_states(co2="1100"), offset_s=d_1200)
    assert r_1200.calls == [] and r_1200.finals[FAN_A] == "off", r_1200.calls

    # start == end means all day: CO2 starts at 12:00, and window_end does NOT stop co2 run
    allday_cfg = full_inputs(window_start="00:00:00", window_end="00:00:00")
    r_ad_start = await run(text, allday_cfg, trig("co2_high", CO2), states=base_states(co2="1100"), offset_s=d_1200)
    assert r_ad_start.finals[FAN_A] == "on", r_ad_start.finals
    r_ad_we = await run(text, allday_cfg, trig("window_end"), states=base_states(fan_a="on", run_state=rec_co2))
    assert r_ad_we.calls == [] and r_ad_we.finals[FAN_A] == "on", r_ad_we.calls
    ok("window_end & sleep window: stops co2 not sched, midnight crossing works, start == end means all day")

    # 5. Schedule starts (ignores window & cooldown) and extends an active co2 run
    r_sch = await run(
        text,
        full_inputs(in_window=False),
        trig("schedule"),
        states=base_states(co2="600", run_state=cd_rec),
    )
    assert r_sch.finals[FAN_A] == "on" and r_sch.finals[FAN_B] == "on", r_sch.finals
    assert r_sch.record["r"] == "sched" and set(r_sch.record["f"]) == {FAN_A, FAN_B}, r_sch.record

    # Extend active CO2 run (FAN_A owned, FAN_B was off -> turned on & added; u extended to max(u, now + sched_dur))
    rec_short_co2 = {"f": [FAN_A], "r": "co2", "s": now_ts - 1500, "u": now_ts + 300, "n": 0}
    r_ext = await run(
        text,
        full_inputs(in_window=True),
        trig("schedule"),
        states=base_states(co2="950", fan_a="on", fan_b="off", run_state=rec_short_co2),
    )
    assert sends(r_ext, FAN_A) == 0 and sends(r_ext, FAN_B, "homeassistant.turn_on") == 1, r_ext.calls
    assert r_ext.record["r"] == "sched" and set(r_ext.record["f"]) == {FAN_A, FAN_B}, r_ext.record
    assert r_ext.record["u"] >= now_ts + 1790 and r_ext.record["s"] == rec_short_co2["s"] and r_ext.record["a"] >= now_ts, r_ext.record
    assert "Extended" in r_ext.logbook[0]["message"], r_ext.logbook
    ok("schedule: ignores window & cooldown, extends active co2 run and adds newly turned-on fans")

    # 6. Ownership safety: already-on fan never recorded and never turned off; mixed domains supported
    mixed_cfg = full_inputs(in_window=True, fans=[FAN_A, FAN_B, FAN_C])
    r_own = await run(
        text,
        mixed_cfg,
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="on", fan_c="off"),
    )
    assert sends(r_own, FAN_A, "homeassistant.turn_on") == 1, r_own.calls
    assert sends(r_own, FAN_B) == 0, r_own.calls
    assert sends(r_own, FAN_C, "homeassistant.turn_on") == 1, r_own.calls
    assert set(r_own.record["f"]) == {FAN_A, FAN_C} and FAN_B not in r_own.record["f"], r_own.record

    # Now stop -> FAN_B stays on, FAN_A and FAN_C turn off
    r_own_stop = await run(
        text,
        mixed_cfg,
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", fan_c="on", run_state=r_own.record, fan_ts=r_own.record["s"]),
        offset_s=1805,
    )
    assert r_own_stop.finals[FAN_A] == "off" and r_own_stop.finals[FAN_C] == "off", r_own_stop.finals
    assert r_own_stop.finals[FAN_B] == "on" and sends(r_own_stop, FAN_B) == 0, (r_own_stop.finals, r_own_stop.calls)
    ok("ownership safety: already-on fan never recorded or turned off; mixed switch/fan/light supported")

    # 7. Owned fan turned off by others is dropped (partial drop vs last fan drop); transient recovery kept
    rec_two = {"f": [FAN_A, FAN_B], "r": "co2", "s": now_ts - 100, "u": now_ts + 1700, "n": 0}
    r_drop1 = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="on", run_state=rec_two),
        this_ctx=Context(id="auto-run-1"),
    )
    assert r_drop1.cond_passed is True and r_drop1.record["f"] == [FAN_B], r_drop1.record
    assert sends(r_drop1, FAN_A) == 0 and sends(r_drop1, FAN_B) == 0, r_drop1.calls

    # Drop last remaining fan -> f=[], n set, logbook entry
    r_drop2 = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="on", to="off", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="off", run_state=r_drop1.record),
        this_ctx=Context(id="auto-run-1"),
    )
    assert r_drop2.record["f"] == [] and r_drop2.record["n"] >= now_ts + 1790, r_drop2.record
    assert len(r_drop2.logbook) == 1 and FAN_B in r_drop2.logbook[0]["message"], r_drop2.logbook

    # Transient unavailable -> on does NOT drop owned fan, and updates actuation timestamp `a` = now (CV-P17)
    r_recov = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_two),
        this_ctx=Context(id="auto-run-1"),
    )
    assert sends(r_recov, FAN_A) == 0 and sends(r_recov, FAN_B) == 0, r_recov.calls
    assert sends(r_recov, RUN_STATE, "input_text.set_value") == 1, r_recov.calls
    assert set(r_recov.record["f"]) == {FAN_A, FAN_B} and r_recov.record["a"] >= now_ts, r_recov.record

    # Foreign-context off -> on (e.g. slow Z-Wave confirm or context mismatch) keeps ownership and turns off at run_end
    r_slow_on = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="off", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_two),
        this_ctx=Context(id="auto-run-1"),
    )
    assert r_slow_on.calls == [] and set(r_slow_on.record["f"]) == {FAN_A, FAN_B}, (r_slow_on.calls, r_slow_on.record)
    r_slow_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=r_slow_on.record, fan_ts=r_slow_on.record["s"]),
        offset_s=1705,
    )
    assert r_slow_end.finals[FAN_A] == "off" and r_slow_end.finals[FAN_B] == "off" and r_slow_end.record["f"] == [], (
        r_slow_end.finals, r_slow_end.record,
    )
    ok("fan_change: external turn-off drops ownership without fight; off->on & transient recovery kept")

    # 8. Own writes don't trigger fan_change work (exact context.id match; child parent_id is foreign per CV-P20b)
    own_ctx = Context(id="run-ctx-42")
    r_self = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="off", to="on", to_ctx=Context(id="run-ctx-42")),
        states=base_states(fan_a="on", run_state={"f": [FAN_A], "r": "co2", "s": now_ts, "u": now_ts + 1800, "n": 0}),
        this_ctx=own_ctx,
    )
    assert r_self.cond_passed is False and r_self.calls == [], (r_self.cond_passed, r_self.calls)

    # Child context (parent_id == this.context.id) is another automation reacting to us -> foreign -> drops ownership
    r_child_fc = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(parent_id="run-ctx-42")),
        states=base_states(fan_a="off", fan_b="on", run_state={"f": [FAN_A, FAN_B], "r": "co2", "s": now_ts, "u": now_ts + 1800, "n": 0}),
        this_ctx=own_ctx,
    )
    assert r_child_fc.cond_passed is True and r_child_fc.record["f"] == [FAN_B], (r_child_fc.cond_passed, r_child_fc.record)
    ok("loop avoidance: own fan writes (exact context.id) drop fan_change; child parent_id is treated as foreign")

    # 9. ha_start with expired / live / corrupt record + manual run
    r_exp = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", run_state=rec_due, fan_ts=rec_due["s"]),
    )
    assert r_exp.finals[FAN_A] == "off" and r_exp.record["f"] == [], (r_exp.finals, r_exp.record)

    r_live = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", run_state=rec_two, fan_ts=rec_two["s"]),
    )
    assert sends(r_live, FAN_A) == 0 and sends(r_live, FAN_B) == 0 and r_live.finals[FAN_A] == "on", (
        r_live.calls, r_live.finals,
    )
    assert sends(r_live, RUN_STATE, "input_text.set_value") == 1 and r_live.record["a"] >= now_ts, (
        r_live.calls, r_live.record,
    )

    r_corrupt = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(co2="1100", run_state="{broken-json"),
    )
    assert r_corrupt.finals[FAN_A] == "on" and r_corrupt.record["r"] == "co2", (r_corrupt.finals, r_corrupt.record)

    # Active record with missing or <=0 `u` is treated as expired on ha_start, manual, and run_end
    # Refresh `now_ts`: the earlier cases burned wall-clock, and the 120 s
    # actuation guard below compares these records against it. A stale `now_ts`
    # reads the fan as manually restarted and skips the turn-off.
    now_ts = int(_real_now().timestamp())
    for bad_rec in (
        {"f": [FAN_A], "r": "co2", "s": now_ts - 100, "n": 0},
        {"f": [FAN_A], "r": "co2", "s": now_ts - 100, "u": 0, "n": 0},
        {"f": [FAN_A], "r": "sched", "s": now_ts - 100, "u": -5, "n": 0},
    ):
        r_nou_ha = await run(
            text,
            full_inputs(in_window=True),
            trig("ha_start"),
            states=base_states(fan_a="on", run_state=bad_rec),
        )
        assert r_nou_ha.finals[FAN_A] == "off" and r_nou_ha.record["f"] == [], (bad_rec, r_nou_ha.finals, r_nou_ha.record)

    r_nou_man = await run(
        text,
        full_inputs(in_window=True),
        None,
        states=base_states(fan_a="on", run_state={"f": [FAN_A], "r": "co2", "s": now_ts - 100, "u": 0, "n": 0}),
        manual=True,
        skip_conditions=True,
    )
    assert r_nou_man.finals[FAN_A] == "off" and r_nou_man.record["f"] == [], (r_nou_man.finals, r_nou_man.record)

    r_nou_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", run_state={"f": [FAN_A], "r": "co2", "s": now_ts - 100, "n": 0}),
    )
    assert r_nou_end.finals[FAN_A] == "off" and r_nou_end.record["f"] == [], (r_nou_end.finals, r_nou_end.record)

    # Manual run reconciles inside window when idle, does nothing outside window
    r_man_in = await run(
        text,
        full_inputs(in_window=True),
        None,
        states=base_states(co2="1100"),
        manual=True,
        skip_conditions=True,
    )
    assert r_man_in.finals[FAN_A] == "on" and r_man_in.record["r"] == "co2", (r_man_in.finals, r_man_in.record)
    r_man_out = await run(
        text,
        full_inputs(in_window=False),
        None,
        states=base_states(co2="1100"),
        manual=True,
        skip_conditions=True,
    )
    assert r_man_out.calls == [], r_man_out.calls
    ok("ha_start & manual: expired stops, live keeps, corrupt treated as idle & reconciles")

    # 10. Override, blockers, extra_conditions: block start & reconcile, never block stop
    r_ov_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1200", override="on"),
    )
    assert r_ov_start.cond_passed is False and r_ov_start.calls == [], (r_ov_start.cond_passed, r_ov_start.calls)

    # Override ON does NOT block stop!
    r_ov_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", override="on", run_state=rec_due, fan_ts=rec_due["s"]),
    )
    assert r_ov_stop.cond_passed is True and r_ov_stop.finals[FAN_A] == "off" and r_ov_stop.record["f"] == [], r_ov_stop.finals

    # Blocker ON does NOT block stop, blocks start, and release reconciles only when last blocker clears
    r_blk_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_low", CO2),
        states=base_states(co2="750", fan_a="on", blocker_a="on", run_state=rec_old, fan_ts=rec_old["s"]),
    )
    assert r_blk_stop.cond_passed is True and r_blk_stop.finals[FAN_A] == "off", r_blk_stop.finals

    r_blk_partial = await run(
        text,
        full_inputs(in_window=True),
        trig("blocker_released", BLOCKER_A, frm="on", to="off"),
        states=base_states(co2="1100", blocker_a="off", blocker_b="on"),
    )
    assert r_blk_partial.cond_passed is False and r_blk_partial.calls == [], r_blk_partial.calls

    r_blk_clear = await run(
        text,
        full_inputs(in_window=True),
        trig("blocker_released", BLOCKER_B, frm="on", to="off"),
        states=base_states(co2="1100", blocker_a="off", blocker_b="off"),
    )
    assert r_blk_clear.cond_passed is True and r_blk_clear.finals[FAN_A] == "on", r_blk_clear.finals

    r_ov_off = await run(
        text,
        full_inputs(in_window=True),
        trig("override_off", OVERRIDE, frm="on", to="off"),
        states=base_states(co2="1100", override="off"),
    )
    assert r_ov_off.cond_passed is True and r_ov_off.finals[FAN_A] == "on", r_ov_off.finals

    r_extra = await run(
        text,
        full_inputs(in_window=True, extra_conditions=[{"condition": "state", "entity_id": EXTRA_BOOL, "state": "on"}]),
        trig("co2_high", CO2),
        states=base_states(co2="1100", extra="off"),
    )
    assert r_extra.cond_passed is False and r_extra.calls == [], r_extra.calls
    ok("controls: override/blocker block start & reconcile on release, never block stop; extra_conditions enforced")

    # 11. Sensor unavailable / unknown: no CO2 start, no CO2 stop; run_end & schedule still work
    for bad in ("unavailable", "unknown"):
        r_u_start = await run(
            text,
            full_inputs(in_window=True),
            trig("window_start"),
            states=base_states(co2=bad),
        )
        assert r_u_start.calls == [] and r_u_start.finals[FAN_A] == "off", (bad, r_u_start.calls)

        r_u_low = await run(
            text,
            full_inputs(in_window=True),
            trig("co2_low", CO2),
            states=base_states(co2=bad, fan_a="on", run_state=rec_old),
        )
        assert r_u_low.calls == [] and r_u_low.finals[FAN_A] == "on", (bad, r_u_low.calls)

    r_u_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(co2="unavailable", fan_a="on", run_state=rec_due, fan_ts=rec_due["s"]),
    )
    assert r_u_end.finals[FAN_A] == "off" and "unavailable" in r_u_end.logbook[0]["message"], r_u_end.logbook

    r_u_sched = await run(
        text,
        full_inputs(in_window=False),
        trig("schedule"),
        states=base_states(co2="unavailable"),
    )
    assert r_u_sched.finals[FAN_A] == "on" and "unavailable" in r_u_sched.logbook[0]["message"], r_u_sched.logbook
    ok("sensor unavailable: blocks CO2 start/stop; run_end and schedule still operate")

    # 12. Verify + one re-send on start and stop (CV-P8)
    # Start: FAN_B drops first turn_on, succeeds on second -> recorded
    r_retry_on = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100"),
        drop=dropped(FAN_B, 1),
    )
    assert sends(r_retry_on, FAN_A, "homeassistant.turn_on") == 1, r_retry_on.calls
    assert sends(r_retry_on, FAN_B, "homeassistant.turn_on") == 2, r_retry_on.calls
    assert set(r_retry_on.record["f"]) == {FAN_A, FAN_B} and r_retry_on.logs == [], (r_retry_on.record, r_retry_on.logs)

    # Start: FAN_B drops both attempts -> ownership RETAINED (CV-P12), warning logged
    r_fail_on = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100"),
        drop=dropped(FAN_B),
    )
    assert sends(r_fail_on, FAN_B, "homeassistant.turn_on") == 2, r_fail_on.calls
    assert set(r_fail_on.record["f"]) == {FAN_A, FAN_B} and len(r_fail_on.logs) == 1, (r_fail_on.record, r_fail_on.logs)
    assert FAN_B in r_fail_on.logs[0]["message"] and r_fail_on.logs[0]["level"] == "warning", r_fail_on.logs

    # Stop: FAN_A drops first turn_off, succeeds on second -> no warning
    r_retry_off = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_due, fan_ts=rec_due["s"]),
        drop=dropped(FAN_A, 1),
    )
    assert sends(r_retry_off, FAN_A, "homeassistant.turn_off") == 2 and r_retry_off.logs == [], (r_retry_off.calls, r_retry_off.logs)

    # Stop: FAN_A drops both attempts -> warning lists FAN_A (on), f cleared, FAN_A kept in pending-off `o`, n set
    r_fail_off = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_due, fan_ts=rec_due["s"]),
        drop=dropped(FAN_A),
    )
    assert sends(r_fail_off, FAN_A, "homeassistant.turn_off") == 2, r_fail_off.calls
    assert r_fail_off.record["f"] == [] and r_fail_off.record["o"] == [FAN_A] and r_fail_off.record["n"] >= now_ts + 1790, (
        r_fail_off.record,
    )
    assert len(r_fail_off.logs) == 1 and FAN_A in r_fail_off.logs[0]["message"] and "(on)" in r_fail_off.logs[0]["message"], (
        r_fail_off.logs,
    )
    ok("verify & one re-send: start retains ownership (CV-P12), stop moves unresolved to pending-off o (CV-P13)")

    # 13. run_state unavailable -> warning & no-op (never runs fans untracked)
    r_rs_bad = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1200", run_state="unavailable"),
    )
    assert sends(r_rs_bad, FAN_A) == 0 and len(r_rs_bad.logs) == 1, (r_rs_bad.calls, r_rs_bad.logs)
    ok("run_state unavailable: logs warning and stops safely")

    # 14. Real HA trigger checks: fan_change ignores attribute updates & unavailable, fires on off; co2_high/co2_low/run_end fire
    fired = await run_triggers(
        text,
        full_inputs(in_window=True, co2_on_for={"seconds": 0.1}, co2_off_for={"seconds": 0.1}),
        states=base_states(
            co2="900",
            fan_a="on",
            run_state={"f": [FAN_A], "r": "co2", "s": now_ts - 1800, "u": now_ts + 100, "n": 0},
        ),
        steps=[
            # Attribute-only update while still "on" must NOT fire fan_change
            ("set", FAN_A, "on", {"current_power_w": 45.2}),
            ("sleep", 0.02),
            # Going unavailable must NOT fire fan_change
            ("set", FAN_A, "unavailable", {}),
            ("sleep", 0.02),
            # Returning to "on" from unavailable DOES fire fan_change (actions keep ownership)
            ("set", FAN_A, "on", {}),
            ("sleep", 0.02),
            # Turning off DOES fire fan_change
            ("set", FAN_A, "off", {}),
            ("sleep", 0.02),
            # Override on -> off fires override_off
            ("set", OVERRIDE, "on", {}),
            ("sleep", 0.02),
            ("set", OVERRIDE, "off", {}),
            ("sleep", 0.02),
            # CO2 above on threshold for co2_on_for fires co2_high
            ("set", CO2, "1050", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.15),
            # CO2 below off threshold for co2_off_for fires co2_low
            ("set", CO2, "750", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.15),
            # run_end template trigger fires when u <= now() and f non-empty
            ("set", RUN_STATE, json.dumps({"f": [FAN_A], "r": "co2", "s": now_ts - 1900, "u": now_ts - 1, "n": 0}), {}),
            ("sleep", 0.02),
            # Reset to idle so template trigger re-arms (False -> True), then test missing u
            ("set", RUN_STATE, "", {}),
            ("sleep", 0.02),
            # run_end template trigger also fires when f non-empty and u is missing / <= 0
            ("set", RUN_STATE, json.dumps({"f": [FAN_A], "r": "co2", "s": now_ts - 100, "n": 0}), {}),
            ("sleep", 0.02),
            # automation_reloaded event fires ha_start trigger
            ("fire", "automation_reloaded", {}),
            ("sleep", 0.02),
        ],
    )
    assert fired == [
        ("fan_change", FAN_A, None),
        ("fan_change", FAN_A, None),
        ("override_off", OVERRIDE, None),
        ("co2_high", CO2, None),
        ("co2_low", CO2, None),
        ("run_end", RUN_STATE, None),
        ("run_end", RUN_STATE, None),
        ("ha_start", None, None),
    ], f"unexpected fired triggers: {fired}"
    ok("real HA triggers: attribute-only & unavailable fan changes ignored; fan_change, override_off, co2_high, co2_low, run_end fire")

    # 15. Payload size pre-check (>255 / helper max) & set_value failure rollback
    long_fans = [f"switch.exhaust_ventilation_fan_number_{i}_long_entity" for i in range(1, 7)]
    long_states = base_states(co2="1100")
    for lf in long_fans:
        long_states[lf] = ("off", {}, None)
    r_over_255 = await run(
        text,
        full_inputs(in_window=True, fans=long_fans),
        trig("co2_high", CO2),
        states=long_states,
    )
    assert r_over_255.calls == [] and all(r_over_255.finals[lf] == "off" for lf in long_fans), r_over_255.calls
    assert len(r_over_255.logs) == 1 and r_over_255.logs[0]["level"] == "warning" and THIS in r_over_255.logs[0]["message"], r_over_255.logs

    # Smaller helper `max` attribute (e.g. 90) is also respected before any turn_on
    attr_states = base_states(co2="1100")
    attr_states[RUN_STATE] = ("", {"max": 90}, None)
    r_over_attr = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=attr_states,
    )
    assert r_over_attr.calls == [] and r_over_attr.finals[FAN_A] == "off" and r_over_attr.finals[FAN_B] == "off", r_over_attr.calls
    assert len(r_over_attr.logs) == 1 and THIS in r_over_attr.logs[0]["message"], r_over_attr.logs

    # Scheduled extend when adding all fans exceeds helper max: adds only fans that fit, logs skipped, still extends
    ext_fit_states = base_states(
        co2="900",
        fan_a="on",
        fan_b="off",
        fan_c="off",
        run_state={"f": [FAN_A], "r": "co2", "s": now_ts - 600, "u": now_ts + 300, "n": 0},
    )
    # Fits [FAN_A, FAN_B] (~120 chars with "o":[] and "a":...) but not [FAN_A, FAN_B, FAN_C] (~137 chars)
    ext_fit_states[RUN_STATE] = (ext_fit_states[RUN_STATE][0], {"max": 130}, None)
    r_ext_fit = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A, FAN_B, FAN_C]),
        trig("schedule"),
        states=ext_fit_states,
    )
    assert sends(r_ext_fit, FAN_B, "homeassistant.turn_on") == 1 and sends(r_ext_fit, FAN_C) == 0, r_ext_fit.calls
    assert set(r_ext_fit.record["f"]) == {FAN_A, FAN_B} and r_ext_fit.record["r"] == "sched", r_ext_fit.record
    assert len(r_ext_fit.logs) == 1 and FAN_C in r_ext_fit.logs[0]["message"] and THIS in r_ext_fit.logs[0]["message"], r_ext_fit.logs

    # Record write failure BEFORE start (retry also fails): nothing turned on, warning logged (CV-P12)
    r_set_fail = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100"),
        drop=dropped(RUN_STATE),
    )
    assert sends(r_set_fail, RUN_STATE, "input_text.set_value") == 2, r_set_fail.calls
    assert sends(r_set_fail, FAN_A) == 0 and sends(r_set_fail, FAN_B) == 0, r_set_fail.calls
    assert r_set_fail.finals[FAN_A] == "off" and r_set_fail.finals[FAN_B] == "off", r_set_fail.finals
    assert r_set_fail.record is None and r_set_fail.logbook == [], (r_set_fail.record, r_set_fail.logbook)
    assert len(r_set_fail.logs) == 1 and THIS in r_set_fail.logs[0]["message"] and "no fans" in r_set_fail.logs[0]["message"], r_set_fail.logs

    # Start write fails on 1st attempt, succeeds on retry -> proceeds and turns fans on
    r_set_retry = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100"),
        drop=dropped(RUN_STATE, 1),
    )
    assert sends(r_set_retry, RUN_STATE, "input_text.set_value") == 2, r_set_retry.calls
    assert r_set_retry.finals[FAN_A] == "on" and r_set_retry.finals[FAN_B] == "on" and r_set_retry.logs == [], (
        r_set_retry.finals, r_set_retry.logs,
    )

    # Extend where set_value fails (initial + retry): turns NOTHING on; leaves FAN_A owned and manual FAN_C untouched
    r_ext_fail = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A, FAN_B, FAN_C]),
        trig("schedule"),
        states=base_states(
            co2="900",
            fan_a="on",
            fan_b="off",
            fan_c="on",
            run_state={"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 600, "u": now_ts + 300, "n": 0},
            fan_ts=now_ts - 600,
        ),
        drop=dropped(RUN_STATE),
    )
    assert sends(r_ext_fail, RUN_STATE, "input_text.set_value") == 2, r_ext_fail.calls
    assert sends(r_ext_fail, FAN_A) == 0 and sends(r_ext_fail, FAN_B) == 0 and sends(r_ext_fail, FAN_C) == 0, r_ext_fail.calls
    assert r_ext_fail.finals[FAN_A] == "on" and r_ext_fail.finals[FAN_B] == "off" and r_ext_fail.finals[FAN_C] == "on", r_ext_fail.finals
    assert r_ext_fail.record["f"] == [FAN_A] and r_ext_fail.logbook == [] and len(r_ext_fail.logs) == 1, (
        r_ext_fail.record, r_ext_fail.logbook, r_ext_fail.logs,
    )

    # Pre-check includes pending-off `o` and `a`: f=[FAN_A, FAN_C], o=[] (~117 chars) fits max=125,
    # but adding o=[FAN_B] makes ~135 chars > 125 -> turns nothing on and logs warning
    o_limit_states = base_states(
        co2="1100",
        fan_a="off",
        fan_b="on",
        fan_c="off",
        run_state={"f": [], "o": [FAN_B], "r": "co2", "s": now_ts - 3600, "a": now_ts - 3600, "u": now_ts - 1800, "n": 0},
    )
    o_limit_states[RUN_STATE] = (o_limit_states[RUN_STATE][0], {"max": 125}, None)
    r_o_limit = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A, FAN_B, FAN_C]),
        trig("co2_high", CO2),
        states=o_limit_states,
    )
    assert r_o_limit.calls == [] and r_o_limit.finals[FAN_A] == "off" and r_o_limit.finals[FAN_C] == "off", r_o_limit.calls
    assert len(r_o_limit.logs) == 1 and "125-char" in r_o_limit.logs[0]["message"], r_o_limit.logs
    ok("payload pre-check (incl. o) & write-before-actuate: failed write turns nothing on, retry recovers")

    # 16. CV-P12: restart/reload after record write before verify & delayed confirmation after both waits
    rec_mid_verify = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 3, "u": now_ts + 1797, "n": 0}
    r_mid_ha = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="off", run_state=rec_mid_verify, fan_ts=now_ts - 2),
    )
    assert sends(r_mid_ha, FAN_A) == 0 and sends(r_mid_ha, FAN_B) == 0, r_mid_ha.calls
    assert sends(r_mid_ha, RUN_STATE, "input_text.set_value") == 1 and r_mid_ha.record["a"] >= now_ts, (
        r_mid_ha.calls, r_mid_ha.record,
    )
    assert set(r_mid_ha.record["f"]) == {FAN_A, FAN_B}, r_mid_ha.record
    r_mid_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=r_mid_ha.record, fan_ts=now_ts),
        offset_s=1805,
    )
    assert r_mid_end.finals[FAN_A] == "off" and r_mid_end.finals[FAN_B] == "off" and r_mid_end.record["f"] == [], (
        r_mid_end.finals, r_mid_end.record,
    )

    # Delayed confirmation after both 5s waits (using r_fail_on where FAN_B stayed off during start) -> still owned & turned off at run_end
    r_late_fan_chg = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="off", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", fan_b="on", run_state=r_fail_on.record, fan_ts=r_fail_on.record["s"] + 20),
        offset_s=20,
    )
    assert set(r_late_fan_chg.record["f"]) == {FAN_A, FAN_B}, r_late_fan_chg.record
    r_late_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=r_late_fan_chg.record, fan_ts=r_fail_on.record["s"] + 20),
        offset_s=1805,
    )
    assert r_late_end.finals[FAN_A] == "off" and r_late_end.finals[FAN_B] == "off" and r_late_end.record["f"] == [], (
        r_late_end.finals, r_late_end.record,
    )
    # Fan that never came on stays off and is skipped at stop (not moved to `o`)
    r_never_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="off", run_state=r_fail_on.record, fan_ts=r_fail_on.record["s"]),
        offset_s=1805,
    )
    assert sends(r_never_end, FAN_B) == 0 and r_never_end.finals[FAN_A] == "off", (r_never_end.calls, r_never_end.finals)
    assert r_never_end.record["f"] == [] and r_never_end.record["o"] == [], r_never_end.record
    ok("CV-P12: restart mid-verify keeps ownership; delayed confirmation turned off at run_end; unstarted fan skipped")

    # 17. CV-P13: expired record with unavailable fan -> stays in `o` + warning; recovers on -> turned off, leaves `o`;
    #     manual off->on on pending-off fan -> dropped, not turned off
    rec_exp_unavail = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_exp_unav = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="unavailable", run_state=rec_exp_unavail, fan_ts=rec_exp_unavail["s"]),
    )
    assert sends(r_exp_unav, FAN_A, "homeassistant.turn_off") == 1 and sends(r_exp_unav, FAN_B) == 0, r_exp_unav.calls
    assert r_exp_unav.finals[FAN_A] == "off" and r_exp_unav.record["f"] == [] and r_exp_unav.record["o"] == [FAN_B], (
        r_exp_unav.finals, r_exp_unav.record,
    )
    assert len(r_exp_unav.logs) == 1 and FAN_B in r_exp_unav.logs[0]["message"] and "unavailable" in r_exp_unav.logs[0]["message"], (
        r_exp_unav.logs,
    )

    # FAN_B recovers unavailable -> on: turned off and removed from `o`
    r_po_recov = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="on", run_state=r_exp_unav.record),
    )
    assert sends(r_po_recov, FAN_B, "homeassistant.turn_off") == 1 and r_po_recov.finals[FAN_B] == "off", (
        r_po_recov.calls, r_po_recov.finals,
    )
    assert r_po_recov.record["o"] == [] and len(r_po_recov.logbook) == 1, (r_po_recov.record, r_po_recov.logbook)

    # Person turns pending-off fan on from off (foreign-context off -> on): dropped from `o`, NOT turned off
    r_po_manual_on = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="off", to="on", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="on", run_state=r_exp_unav.record),
    )
    assert r_po_manual_on.finals[FAN_B] == "on" and sends(r_po_manual_on, FAN_B) == 0 and r_po_manual_on.record["o"] == [], (
        r_po_manual_on.finals, r_po_manual_on.calls, r_po_manual_on.record,
    )

    # ha_start resolves an `on` pending-off fan and clears `off` pending-off fans
    rec_po_ha = {"f": [], "o": [FAN_A, FAN_B], "r": "co2", "s": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}
    r_po_ha = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="off", run_state=rec_po_ha),
    )
    assert sends(r_po_ha, FAN_A, "homeassistant.turn_off") == 1 and sends(r_po_ha, FAN_B) == 0, r_po_ha.calls
    assert r_po_ha.finals[FAN_A] == "off" and r_po_ha.record["o"] == [], (r_po_ha.finals, r_po_ha.record)
    ok("CV-P13: unavailable fan kept in o with warning; recovery turns off; manual off->on drops from o")

    # 18. CV-P14: failed drop write + retry fail + manual on + run_end -> fan NOT turned off, warning
    rec_active_drop = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_drop_fail = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="on", run_state=rec_active_drop, fan_ts=rec_active_drop["s"]),
        drop=dropped(RUN_STATE),
    )
    assert sends(r_drop_fail, RUN_STATE, "input_text.set_value") == 2, r_drop_fail.calls
    assert set(r_drop_fail.record["f"]) == {FAN_A, FAN_B} and len(r_drop_fail.logs) == 1, (r_drop_fail.record, r_drop_fail.logs)

    # Drop write succeeds on retry
    r_drop_retry_ok = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="on", run_state=rec_active_drop, fan_ts=rec_active_drop["s"]),
        drop=dropped(RUN_STATE, 1),
    )
    assert sends(r_drop_retry_ok, RUN_STATE, "input_text.set_value") == 2 and r_drop_retry_ok.record["f"] == [FAN_B], (
        r_drop_retry_ok.calls, r_drop_retry_ok.record,
    )
    assert r_drop_retry_ok.logs == [], r_drop_retry_ok.logs

    # Now person manually turns FAN_A back on at now_ts - 10 (> s + 120), while FAN_B has been on since s
    manual_restart_states = base_states(fan_b="on", run_state=r_drop_fail.record, fan_ts=rec_active_drop["s"])
    manual_restart_states[FAN_A] = ("on", {}, Context(), now_ts - 10)
    r_manual_protected = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=manual_restart_states,
    )
    assert sends(r_manual_protected, FAN_A) == 0 and r_manual_protected.finals[FAN_A] == "on", (
        r_manual_protected.calls, r_manual_protected.finals,
    )
    assert sends(r_manual_protected, FAN_B, "homeassistant.turn_off") == 1 and r_manual_protected.finals[FAN_B] == "off", (
        r_manual_protected.calls, r_manual_protected.finals,
    )
    assert r_manual_protected.record["f"] == [] and r_manual_protected.record["o"] == [], r_manual_protected.record
    assert len(r_manual_protected.logs) == 1 and FAN_A in r_manual_protected.logs[0]["message"], r_manual_protected.logs

    # Own context after s + 120 IS turned off at stop
    own_late_ctx = Context(id="auto-late-1")
    own_late_states = base_states(run_state={"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 1805, "u": now_ts - 5, "n": 0})
    own_late_states[FAN_A] = ("on", {}, own_late_ctx, now_ts - 10)
    r_own_late = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=own_late_states,
        this_ctx=own_late_ctx,
    )
    assert sends(r_own_late, FAN_A, "homeassistant.turn_off") == 1 and r_own_late.finals[FAN_A] == "off", (
        r_own_late.calls, r_own_late.finals,
    )
    ok("CV-P14: verified/retried drop writes; manual on after s+120 never turned off at stop, own context allowed")

    # 19. CV-P15: stale/foreign/malformed ids in f and o -> never commanded, warning
    foreign_rec = {
        "f": [EXTRA_BOOL, 123, "switch.removed_stale_fan", FAN_A],
        "o": [OVERRIDE, "", None, FAN_B],
        "r": "co2",
        "s": now_ts - 1805,
        "u": now_ts - 5,
        "n": 0,
    }
    r_foreign = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(
            fan_a="on",
            fan_b="on",
            extra="on",
            override="on",
            run_state=foreign_rec,
            fan_ts=foreign_rec["s"],
        ),
    )
    assert sends(r_foreign, EXTRA_BOOL) == 0 and sends(r_foreign, OVERRIDE) == 0 and sends(r_foreign, "switch.removed_stale_fan") == 0, (
        r_foreign.calls,
    )
    assert r_foreign.finals[EXTRA_BOOL] == "on" and r_foreign.finals[OVERRIDE] == "on", r_foreign.finals
    assert r_foreign.finals[FAN_A] == "off" and r_foreign.finals[FAN_B] == "off", r_foreign.finals
    assert r_foreign.record["f"] == [] and r_foreign.record["o"] == [], r_foreign.record
    assert len(r_foreign.logs) == 1 and EXTRA_BOOL in r_foreign.logs[0]["message"] and OVERRIDE in r_foreign.logs[0]["message"], (
        r_foreign.logs,
    )

    # Non-list malformed f/o on ha_start -> never commanded, sanitized, warning
    r_malformed_type = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(co2="700", extra="on", run_state={"f": EXTRA_BOOL, "o": 42, "r": "co2", "s": 0, "u": 0, "n": 0}),
    )
    assert sends(r_malformed_type, EXTRA_BOOL) == 0 and r_malformed_type.finals[EXTRA_BOOL] == "on", r_malformed_type.calls
    assert r_malformed_type.record["f"] == [] and r_malformed_type.record["o"] == [], r_malformed_type.record
    assert len(r_malformed_type.logs) == 1 and EXTRA_BOOL in r_malformed_type.logs[0]["message"], r_malformed_type.logs
    ok("CV-P15: stale/foreign/malformed ids in f and o discarded with warning and never commanded")

    # 20. CV-P16: stop warning reports actual post-retry states and explicitly lists fans still on
    r_stop_warn = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="unavailable", run_state=rec_due, fan_ts=rec_due["s"]),
        drop=dropped(FAN_A),
    )
    assert len(r_stop_warn.logs) == 1, r_stop_warn.logs
    stop_msg = r_stop_warn.logs[0]["message"]
    assert f"{FAN_A} (on)" in stop_msg and f"{FAN_B} (unavailable)" in stop_msg and f"Still on: {FAN_A}" in stop_msg, stop_msg

    # Stop write failure when FAN_A remains on -> warning lists FAN_A still on
    r_stop_write_fail = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="off", run_state=rec_due, fan_ts=rec_due["s"]),
        drop=lambda e, n, k: e in (FAN_A, RUN_STATE),
    )
    assert len(r_stop_write_fail.logs) == 2, r_stop_write_fail.logs
    assert any(FAN_A in m["message"] and "still on" in m["message"].lower() for m in r_stop_write_fail.logs), r_stop_write_fail.logs
    ok("CV-P16: stop and write-failure warnings report post-retry states and list fans still on")

    # 21. CV-P17: actuation anchor `a` on start, extend turning fans on, and unavailable->on recovery; fallback to `s`
    # 21a. CO2 run starts FAN_A (FAN_B unavailable), 15 min later schedule extend turns on FAN_B -> both turned off at run_end
    r_p17_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="unavailable"),
    )
    assert r_p17_start.record["f"] == [FAN_A] and r_p17_start.record["s"] <= r_p17_start.record["a"] <= r_p17_start.record["s"] + 2, r_p17_start.record

    ext_15m_states = base_states(
        co2="950",
        fan_a="on",
        fan_b="off",
        run_state=r_p17_start.record,
        fan_ts=r_p17_start.record["s"],
    )
    r_p17_ext = await run(
        text,
        full_inputs(in_window=True),
        trig("schedule"),
        states=ext_15m_states,
        offset_s=900,
    )
    assert set(r_p17_ext.record["f"]) == {FAN_A, FAN_B}, r_p17_ext.record
    assert r_p17_ext.record["s"] == r_p17_start.record["s"] and r_p17_ext.record["a"] >= r_p17_start.record["s"] + 900, (
        r_p17_ext.record,
    )

    # At run_end (30 min after extend), FAN_B has foreign-context state from extend time (a, NOT s+120) -> BOTH turned off!
    ext_end_states = base_states(
        fan_a="on",
        fan_b="on",
        run_state=r_p17_ext.record,
    )
    ext_end_states[FAN_A] = ("on", {}, Context(), r_p17_start.record["s"])
    ext_end_states[FAN_B] = ("on", {}, Context(), r_p17_ext.record["a"])
    r_p17_ext_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=ext_end_states,
        offset_s=2705,
    )
    assert r_p17_ext_end.finals[FAN_A] == "off" and r_p17_ext_end.finals[FAN_B] == "off", r_p17_ext_end.finals
    assert r_p17_ext_end.record["f"] == [] and r_p17_ext_end.logs == [], (r_p17_ext_end.record, r_p17_ext_end.logs)

    # Extend that turns on NO new fans does NOT bump `a`
    no_new_ext_rec = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 900, "a": now_ts - 900, "u": now_ts + 300, "n": 0}
    r_p17_ext_noop = await run(
        text,
        full_inputs(in_window=True),
        trig("schedule"),
        states=base_states(fan_a="on", fan_b="on", run_state=no_new_ext_rec, fan_ts=no_new_ext_rec["s"]),
    )
    assert r_p17_ext_noop.record["a"] == no_new_ext_rec["a"] and r_p17_ext_noop.record["r"] == "sched", r_p17_ext_noop.record

    # 21b. Owned fan recovers unavailable -> on 10 min into the run -> updates `a`, then turned off at run_end
    rec_10m = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts, "a": now_ts, "u": now_ts + 1800, "n": 0}
    r_p17_recov = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", run_state=rec_10m),
        offset_s=600,
    )
    assert sends(r_p17_recov, RUN_STATE, "input_text.set_value") == 1, r_p17_recov.calls
    assert r_p17_recov.record["f"] == [FAN_A] and r_p17_recov.record["a"] >= now_ts + 600, r_p17_recov.record

    recov_end_states = base_states(run_state=r_p17_recov.record)
    recov_end_states[FAN_A] = ("on", {}, Context(), r_p17_recov.record["a"])
    r_p17_recov_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=recov_end_states,
        offset_s=1805,
    )
    assert r_p17_recov_end.finals[FAN_A] == "off" and r_p17_recov_end.record["f"] == [], (
        r_p17_recov_end.finals, r_p17_recov_end.record,
    )

    # Recovery write failure retries once and logs warning if retry also fails
    r_p17_recov_fail = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", run_state=rec_10m),
        drop=dropped(RUN_STATE),
        offset_s=600,
    )
    assert sends(r_p17_recov_fail, RUN_STATE, "input_text.set_value") == 2, r_p17_recov_fail.calls
    assert len(r_p17_recov_fail.logs) == 1 and FAN_A in r_p17_recov_fail.logs[0]["message"], r_p17_recov_fail.logs

    # 21c. Person turns an externally-dropped fan (failed drop write) on 10 min after last actuation `a` -> NOT turned off
    rec_after_ext = {"f": [FAN_A, FAN_B], "o": [], "r": "sched", "s": now_ts - 1500, "a": now_ts - 600, "u": now_ts - 5, "n": 0}
    manual_after_a_states = base_states(run_state=rec_after_ext)
    manual_after_a_states[FAN_A] = ("on", {}, Context(), now_ts - 1500)
    manual_after_a_states[FAN_B] = ("on", {}, Context(), now_ts)  # 10 min (600 s > 120 s) after `a`
    r_p17_manual_after_a = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=manual_after_a_states,
    )
    assert r_p17_manual_after_a.finals[FAN_A] == "off" and r_p17_manual_after_a.finals[FAN_B] == "on", (
        r_p17_manual_after_a.finals,
    )
    assert sends(r_p17_manual_after_a, FAN_B) == 0 and len(r_p17_manual_after_a.logs) == 1, (
        r_p17_manual_after_a.calls, r_p17_manual_after_a.logs,
    )

    # 21d. Old record without `a` (and invalid `a`) falls back to `s`
    for legacy_rec in (
        {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "u": now_ts - 5, "n": 0},
        {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "a": "bad", "u": now_ts - 5, "n": 0},
        {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "a": 0, "u": now_ts - 5, "n": 0},
    ):
        legacy_states = base_states(run_state=legacy_rec)
        legacy_states[FAN_A] = ("on", {}, Context(), legacy_rec["s"])
        legacy_states[FAN_B] = ("on", {}, Context(), legacy_rec["s"] + 600)
        r_legacy = await run(
            text,
            full_inputs(in_window=True),
            trig("run_end"),
            states=legacy_states,
        )
        assert r_legacy.finals[FAN_A] == "off" and r_legacy.finals[FAN_B] == "on", (legacy_rec, r_legacy.finals)
        assert sends(r_legacy, FAN_B) == 0 and len(r_legacy.logs) == 1, (legacy_rec, r_legacy.calls, r_legacy.logs)

    # Record length sanity check for 2 fans with 50-char entity IDs in `f` plus `a`
    fan50_1 = "switch." + "a" * 43
    fan50_2 = "switch." + "b" * 43
    assert len(fan50_1) == 50 and len(fan50_2) == 50
    r_50 = await run(
        text,
        full_inputs(in_window=True, fans=[fan50_1, fan50_2]),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{fan50_1: ("off", {}, None), fan50_2: ("off", {}, None)}),
    )
    rec50_raw = json.dumps(r_50.record, separators=(",", ":"))
    assert len(rec50_raw) <= 255 and set(r_50.record["f"]) == {fan50_1, fan50_2}, (len(rec50_raw), r_50.record)
    print(f"50-char 2-fan record length: {len(rec50_raw)} chars", flush=True)
    ok("CV-P17: actuation anchor a on start/extend/recovery, manual guard after a+120s, and legacy fallback to s")

    # 22. CV-P18: ha_start / automation_reloaded refreshes `a` = now on active runs (f non-empty, expired or not)
    # 22a. Restart mid-run (state recreated: last_changed = restart time, empty context), then run_end -> both fans off
    rec_mid_p18 = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts, "a": now_ts, "u": now_ts + 1800, "n": 0}
    restart_ts = now_ts + 600
    restart_states = base_states(run_state=rec_mid_p18)
    restart_states[FAN_A] = ("on", {}, Context(), restart_ts)
    restart_states[FAN_B] = ("on", {}, Context(), restart_ts)
    r_p18_ha = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=restart_states,
        offset_s=600,
    )
    assert sends(r_p18_ha, FAN_A) == 0 and sends(r_p18_ha, FAN_B) == 0, r_p18_ha.calls
    assert sends(r_p18_ha, RUN_STATE, "input_text.set_value") == 1 and r_p18_ha.logs == [], (
        r_p18_ha.calls, r_p18_ha.logs,
    )
    assert set(r_p18_ha.record["f"]) == {FAN_A, FAN_B} and r_p18_ha.record["a"] >= restart_ts, r_p18_ha.record

    end_after_restart = base_states(run_state=r_p18_ha.record)
    end_after_restart[FAN_A] = ("on", {}, Context(), restart_ts)
    end_after_restart[FAN_B] = ("on", {}, Context(), restart_ts)
    r_p18_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=end_after_restart,
        offset_s=1805,
    )
    assert r_p18_end.finals[FAN_A] == "off" and r_p18_end.finals[FAN_B] == "off", r_p18_end.finals
    assert r_p18_end.record["f"] == [] and r_p18_end.record["o"] == [] and r_p18_end.logs == [], (
        r_p18_end.record, r_p18_end.logs,
    )

    # 22b. Reload variant (automation_reloaded event -> id: ha_start) mid-run, then run_end -> both fans off
    reload_trig = {"platform": "event", "id": "ha_start", "event": {"event_type": "automation_reloaded"}}
    r_p18_reload = await run(
        text,
        full_inputs(in_window=True),
        reload_trig,
        states=restart_states,
        offset_s=600,
    )
    assert sends(r_p18_reload, RUN_STATE, "input_text.set_value") == 1 and r_p18_reload.record["a"] >= restart_ts, (
        r_p18_reload.calls, r_p18_reload.record,
    )
    end_after_reload = base_states(run_state=r_p18_reload.record)
    end_after_reload[FAN_A] = ("on", {}, Context(), restart_ts)
    end_after_reload[FAN_B] = ("on", {}, Context(), restart_ts)
    r_p18_reload_end = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=end_after_reload,
        offset_s=1805,
    )
    assert r_p18_reload_end.finals[FAN_A] == "off" and r_p18_reload_end.finals[FAN_B] == "off", r_p18_reload_end.finals
    assert r_p18_reload_end.record["f"] == [] and r_p18_reload_end.logs == [], (
        r_p18_reload_end.record, r_p18_reload_end.logs,
    )

    # 22c. Restart with expired record refreshes a = now first, so recreated fan states (last_changed = restart time, empty context) both turn off
    rec_exp_p18 = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0}
    exp_restart_states = base_states(run_state=rec_exp_p18)
    exp_restart_states[FAN_A] = ("on", {}, Context(), now_ts)
    exp_restart_states[FAN_B] = ("on", {}, Context(), now_ts)
    r_p18_exp = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=exp_restart_states,
    )
    assert r_p18_exp.finals[FAN_A] == "off" and r_p18_exp.finals[FAN_B] == "off", r_p18_exp.finals
    assert sends(r_p18_exp, FAN_A, "homeassistant.turn_off") == 1 and sends(r_p18_exp, FAN_B, "homeassistant.turn_off") == 1, (
        r_p18_exp.calls,
    )
    assert sends(r_p18_exp, RUN_STATE, "input_text.set_value") == 2 and r_p18_exp.logs == [], (
        r_p18_exp.calls, r_p18_exp.logs,
    )
    assert r_p18_exp.record["f"] == [] and r_p18_exp.record["o"] == [] and r_p18_exp.record["a"] >= now_ts, (
        r_p18_exp.record,
    )

    # 22d. Fresh record after step 2b (pending-off resolution preserved), retry on write failure, warning on persistent failure, 255 pre-check
    rec_with_o = {"f": [FAN_A], "o": [FAN_B], "r": "co2", "s": now_ts, "a": now_ts, "u": now_ts + 1800, "n": 0}
    r_p18_fresh = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_with_o, fan_ts=restart_ts),
        offset_s=600,
    )
    assert sends(r_p18_fresh, FAN_B, "homeassistant.turn_off") == 1 and r_p18_fresh.finals[FAN_B] == "off", (
        r_p18_fresh.calls, r_p18_fresh.finals,
    )
    assert r_p18_fresh.record["f"] == [FAN_A] and r_p18_fresh.record["o"] == [] and r_p18_fresh.record["a"] >= restart_ts, (
        r_p18_fresh.record,
    )

    # Refresh write fails 1st attempt, succeeds on retry -> no warning
    r_p18_retry = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=restart_states,
        drop=dropped(RUN_STATE, 1),
        offset_s=600,
    )
    assert sends(r_p18_retry, RUN_STATE, "input_text.set_value") == 2 and r_p18_retry.logs == [], (
        r_p18_retry.calls, r_p18_retry.logs,
    )
    assert r_p18_retry.record["a"] >= restart_ts, r_p18_retry.record

    # Refresh write fails both attempts -> warning logged
    r_p18_fail = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=restart_states,
        drop=dropped(RUN_STATE),
        offset_s=600,
    )
    assert sends(r_p18_fail, RUN_STATE, "input_text.set_value") == 2 and len(r_p18_fail.logs) == 1, (
        r_p18_fail.calls, r_p18_fail.logs,
    )
    assert r_p18_fail.logs[0]["level"] == "warning" and RUN_STATE in r_p18_fail.logs[0]["message"], r_p18_fail.logs

    # 255/max pre-check skips write and logs warning when refreshed payload exceeds helper max
    over_max_states = base_states(fan_a="on", fan_b="on", fan_ts=restart_ts)
    over_max_states[RUN_STATE] = (json.dumps({"f": [FAN_A, FAN_B], "r": "co2", "s": now_ts, "u": now_ts + 1800, "n": 0}, separators=(",", ":")), {"max": 100}, None)
    r_p18_over = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=over_max_states,
        offset_s=600,
    )
    assert sends(r_p18_over, RUN_STATE, "input_text.set_value") == 0 and len(r_p18_over.logs) == 1, (
        r_p18_over.calls, r_p18_over.logs,
    )
    assert "100-char" in r_p18_over.logs[0]["message"], r_p18_over.logs
    ok("CV-P18: ha_start/reload refreshes a on active runs (expired or not), recreated states turn off, retry/warning/max pre-check")

    # 23. CV-P19: verify re-send never overrides a person / foreign-context reversal during verify wait
    def reverse_during_verify(entity, to_state, delay=0.01, ctx=None):
        async def _hook(service, target_e, cnt, hass, call):
            if target_e == entity and cnt == 1:
                if delay <= 0:
                    hass.states.async_set(entity, to_state, {}, context=ctx or Context(), timestamp=fake_now().timestamp())
                else:
                    async def _flip():
                        await asyncio.sleep(delay)
                        hass.states.async_set(entity, to_state, {}, context=ctx or Context(), timestamp=fake_now().timestamp())
                    hass.async_create_task(_flip())
        return _hook

    # 23a. Start direction (two fans): FAN_A turns on ok, FAN_B fails 1st, person turns FAN_A off during verify
    # -> FAN_A not re-sent and dropped from f; FAN_B re-sent and owned in f
    r_p19_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=dropped(FAN_B, 1),
        on_call=reverse_during_verify(FAN_A, "off", delay=0.01),
    )
    assert sends(r_p19_start, FAN_A, "homeassistant.turn_on") == 1, r_p19_start.calls
    assert sends(r_p19_start, FAN_B, "homeassistant.turn_on") == 2, r_p19_start.calls
    assert r_p19_start.finals[FAN_A] == "off" and r_p19_start.finals[FAN_B] == "on", r_p19_start.finals
    assert r_p19_start.record["f"] == [FAN_B] and FAN_A not in r_p19_start.record["f"], r_p19_start.record
    assert r_p19_start.logs == [], r_p19_start.logs
    assert len(r_p19_start.logbook) == 1 and FAN_B in r_p19_start.logbook[0]["message"], r_p19_start.logbook

    # 23b. Start direction where FAN_B fails both attempts while person turns FAN_A off -> FAN_A dropped, warning lists only FAN_B
    r_p19_start_fail_b = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=dropped(FAN_B),
        on_call=reverse_during_verify(FAN_A, "off", delay=0.01),
    )
    assert sends(r_p19_start_fail_b, FAN_A, "homeassistant.turn_on") == 1, r_p19_start_fail_b.calls
    assert sends(r_p19_start_fail_b, FAN_B, "homeassistant.turn_on") == 2, r_p19_start_fail_b.calls
    assert r_p19_start_fail_b.record["f"] == [FAN_B], r_p19_start_fail_b.record
    assert len(r_p19_start_fail_b.logs) == 1 and FAN_B in r_p19_start_fail_b.logs[0]["message"] and FAN_A not in r_p19_start_fail_b.logs[0]["message"], (
        r_p19_start_fail_b.logs,
    )

    # 23c. Start direction where all fans are reversed by person during verify -> f=[], cooldown n set
    r_p19_start_single = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A]),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off"),
        on_call=reverse_during_verify(FAN_A, "off", delay=0),
    )
    assert sends(r_p19_start_single, FAN_A, "homeassistant.turn_on") == 1, r_p19_start_single.calls
    assert r_p19_start_single.finals[FAN_A] == "off" and r_p19_start_single.record["f"] == [] and r_p19_start_single.record["n"] >= now_ts + 1790, (
        r_p19_start_single.finals, r_p19_start_single.record,
    )
    assert r_p19_start_single.logs == [], r_p19_start_single.logs

    # 23d. Stop direction (two fans): FAN_A off ok, FAN_B fails 1st, person turns FAN_A on during verify
    # -> FAN_A not re-sent, not in o, and logs left-on warning; FAN_B re-sent and turns off
    rec_stop_p19 = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_p19_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=reverse_during_verify(FAN_A, "on", delay=0.01),
    )
    assert sends(r_p19_stop, FAN_A, "homeassistant.turn_off") == 1, r_p19_stop.calls
    assert sends(r_p19_stop, FAN_B, "homeassistant.turn_off") == 2, r_p19_stop.calls
    assert r_p19_stop.finals[FAN_A] == "on" and r_p19_stop.finals[FAN_B] == "off", r_p19_stop.finals
    assert r_p19_stop.record["f"] == [] and r_p19_stop.record["o"] == [], r_p19_stop.record
    assert len(r_p19_stop.logs) == 1 and r_p19_stop.logs[0]["level"] == "warning", r_p19_stop.logs
    stop_rev_msg = r_p19_stop.logs[0]["message"]
    assert (
        THIS in stop_rev_msg
        and FAN_A in stop_rev_msg
        and FAN_B not in stop_rev_msg
        and "left on: changed outside this automation during stop" in stop_rev_msg
    ), stop_rev_msg

    # 23e. Stop direction where FAN_B fails both attempts while person turns FAN_A on
    # -> FAN_A dropped with left-on warning, FAN_B in o with CV-P16 warning (no double-logging)
    r_p19_stop_fail_b = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_B),
        on_call=reverse_during_verify(FAN_A, "on", delay=0.01),
    )
    assert sends(r_p19_stop_fail_b, FAN_A, "homeassistant.turn_off") == 1, r_p19_stop_fail_b.calls
    assert sends(r_p19_stop_fail_b, FAN_B, "homeassistant.turn_off") == 2, r_p19_stop_fail_b.calls
    assert r_p19_stop_fail_b.record["f"] == [] and r_p19_stop_fail_b.record["o"] == [FAN_B], r_p19_stop_fail_b.record
    assert len(r_p19_stop_fail_b.logs) == 2, r_p19_stop_fail_b.logs
    stop_unres_logs = [m for m in r_p19_stop_fail_b.logs if "unresolved stop" in m["message"]]
    stop_left_logs = [m for m in r_p19_stop_fail_b.logs if "left on: changed outside this automation during stop" in m["message"]]
    assert len(stop_unres_logs) == 1 and FAN_B in stop_unres_logs[0]["message"] and FAN_A not in stop_unres_logs[0]["message"], (
        r_p19_stop_fail_b.logs,
    )
    assert len(stop_left_logs) == 1 and THIS in stop_left_logs[0]["message"] and FAN_A in stop_left_logs[0]["message"] and FAN_B not in stop_left_logs[0]["message"], (
        r_p19_stop_fail_b.logs,
    )

    # 23f. Pending-off retry direction (step 2b ha_start, two fans in o): FAN_A off ok, FAN_B fails 1st,
    # person turns FAN_A on during verify -> FAN_A not re-sent, not in o, and logs left-on warning; FAN_B re-sent and turns off
    rec_po_p19 = {"f": [], "o": [FAN_A, FAN_B], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}
    r_p19_po = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_po_p19, fan_ts=rec_po_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=reverse_during_verify(FAN_A, "on", delay=0.01),
    )
    assert sends(r_p19_po, FAN_A, "homeassistant.turn_off") == 1, r_p19_po.calls
    assert sends(r_p19_po, FAN_B, "homeassistant.turn_off") == 2, r_p19_po.calls
    assert r_p19_po.finals[FAN_A] == "on" and r_p19_po.finals[FAN_B] == "off", r_p19_po.finals
    assert r_p19_po.record["o"] == [] and len(r_p19_po.logs) == 1, (r_p19_po.record, r_p19_po.logs)
    assert (
        r_p19_po.logs[0]["level"] == "warning"
        and THIS in r_p19_po.logs[0]["message"]
        and FAN_A in r_p19_po.logs[0]["message"]
        and FAN_B not in r_p19_po.logs[0]["message"]
        and "left on: changed outside this automation during pending-off" in r_p19_po.logs[0]["message"]
    ), r_p19_po.logs

    # Pending-off ha_start with FAN_B failing both attempts and FAN_A reversed -> 2 distinct warnings, no double-logging
    r_p19_po_fail_b = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_po_p19, fan_ts=rec_po_p19["s"]),
        drop=dropped(FAN_B),
        on_call=reverse_during_verify(FAN_A, "on", delay=0.01),
    )
    assert r_p19_po_fail_b.record["o"] == [FAN_B] and len(r_p19_po_fail_b.logs) == 2, (
        r_p19_po_fail_b.record, r_p19_po_fail_b.logs,
    )
    po_unres_logs = [m for m in r_p19_po_fail_b.logs if "unresolved pending-off" in m["message"]]
    po_left_logs = [m for m in r_p19_po_fail_b.logs if "left on: changed outside this automation during pending-off" in m["message"]]
    assert len(po_unres_logs) == 1 and FAN_B in po_unres_logs[0]["message"] and FAN_A not in po_unres_logs[0]["message"], (
        r_p19_po_fail_b.logs,
    )
    assert len(po_left_logs) == 1 and THIS in po_left_logs[0]["message"] and FAN_A in po_left_logs[0]["message"] and FAN_B not in po_left_logs[0]["message"], (
        r_p19_po_fail_b.logs,
    )

    # Pending-off manual run reversal -> logs left-on warning
    r_p19_po_manual = await run(
        text,
        full_inputs(in_window=True),
        None,
        manual=True,
        states=base_states(fan_a="on", fan_b="off", run_state={"f": [], "o": [FAN_A], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}, fan_ts=now_ts - 2000),
        on_call=reverse_during_verify(FAN_A, "on", delay=0),
    )
    assert sends(r_p19_po_manual, FAN_A, "homeassistant.turn_off") == 1, r_p19_po_manual.calls
    assert r_p19_po_manual.record["o"] == [] and len(r_p19_po_manual.logs) == 1, (r_p19_po_manual.record, r_p19_po_manual.logs)
    assert (
        THIS in r_p19_po_manual.logs[0]["message"]
        and FAN_A in r_p19_po_manual.logs[0]["message"]
        and "left on: changed outside this automation during pending-off" in r_p19_po_manual.logs[0]["message"]
    ), r_p19_po_manual.logs

    # Pending-off recovery on fan_change (unavailable -> on) where person turns FAN_A back on immediately
    # -> not re-sent, dropped from o, logs left-on warning
    rec_po_fc_p19 = {"f": [], "o": [FAN_A], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}
    r_p19_po_fc = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", run_state=rec_po_fc_p19, fan_ts=now_ts - 1),
        on_call=reverse_during_verify(FAN_A, "on", delay=0),
    )
    assert sends(r_p19_po_fc, FAN_A, "homeassistant.turn_off") == 1, r_p19_po_fc.calls
    assert r_p19_po_fc.finals[FAN_A] == "on" and r_p19_po_fc.record["o"] == [] and len(r_p19_po_fc.logs) == 1, (
        r_p19_po_fc.finals, r_p19_po_fc.record, r_p19_po_fc.logs,
    )
    assert (
        r_p19_po_fc.logs[0]["level"] == "warning"
        and THIS in r_p19_po_fc.logs[0]["message"]
        and FAN_A in r_p19_po_fc.logs[0]["message"]
        and "left on: changed outside this automation during pending-off recovery" in r_p19_po_fc.logs[0]["message"]
    ), r_p19_po_fc.logs

    # Device flap inside stop verify (command lost, node goes unavailable then revives at 'on' with fresh context)
    # -> looks like foreign reversal, dropped from ownership, left on with warning
    async def flap_during_stop(service, target_e, cnt, hass, call):
        if target_e == FAN_B and cnt == 1:
            async def _flap():
                await asyncio.sleep(0.005)
                hass.states.async_set(FAN_A, "unavailable", {}, context=Context(), timestamp=fake_now().timestamp())
                await asyncio.sleep(0.005)
                hass.states.async_set(FAN_A, "on", {}, context=Context(), timestamp=fake_now().timestamp())
            hass.async_create_task(_flap())

    r_p19_flap = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_A, 1),
        on_call=flap_during_stop,
    )
    assert sends(r_p19_flap, FAN_A, "homeassistant.turn_off") == 1, r_p19_flap.calls
    assert r_p19_flap.finals[FAN_A] == "on" and r_p19_flap.record["f"] == [] and r_p19_flap.record["o"] == [], (
        r_p19_flap.finals, r_p19_flap.record,
    )
    assert len(r_p19_flap.logs) == 1 and FAN_A in r_p19_flap.logs[0]["message"] and "left on: changed outside this automation during stop" in r_p19_flap.logs[0]["message"], (
        r_p19_flap.logs,
    )

    # 23g. No-person case still re-sends the failed fan across start, stop, and pending-off
    r_p19_noperson_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=dropped(FAN_B, 1),
    )
    assert sends(r_p19_noperson_start, FAN_A, "homeassistant.turn_on") == 1, r_p19_noperson_start.calls
    assert sends(r_p19_noperson_start, FAN_B, "homeassistant.turn_on") == 2, r_p19_noperson_start.calls
    assert set(r_p19_noperson_start.record["f"]) == {FAN_A, FAN_B} and r_p19_noperson_start.finals[FAN_B] == "on", (
        r_p19_noperson_start.record, r_p19_noperson_start.finals,
    )

    r_p19_noperson_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_B, 1),
    )
    assert sends(r_p19_noperson_stop, FAN_A, "homeassistant.turn_off") == 1, r_p19_noperson_stop.calls
    assert sends(r_p19_noperson_stop, FAN_B, "homeassistant.turn_off") == 2, r_p19_noperson_stop.calls
    assert r_p19_noperson_stop.finals[FAN_B] == "off" and r_p19_noperson_stop.record["o"] == [], (
        r_p19_noperson_stop.finals, r_p19_noperson_stop.record,
    )

    r_p19_noperson_po = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_po_p19, fan_ts=rec_po_p19["s"]),
        drop=dropped(FAN_B, 1),
    )
    assert sends(r_p19_noperson_po, FAN_A, "homeassistant.turn_off") == 1, r_p19_noperson_po.calls
    assert sends(r_p19_noperson_po, FAN_B, "homeassistant.turn_off") == 2, r_p19_noperson_po.calls
    assert r_p19_noperson_po.finals[FAN_B] == "off" and r_p19_noperson_po.record["o"] == [], (
        r_p19_noperson_po.finals, r_p19_noperson_po.record,
    )

    # 23h. Unavailable during verify wait is NOT treated as person reversal (CV-P12 / CV-P13 preserved)
    r_p19_unav_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=dropped(FAN_B, 1),
        on_call=reverse_during_verify(FAN_A, "unavailable", delay=0.01),
    )
    assert sends(r_p19_unav_start, FAN_A, "homeassistant.turn_on") == 1 and sends(r_p19_unav_start, FAN_B, "homeassistant.turn_on") == 2, (
        r_p19_unav_start.calls,
    )
    assert set(r_p19_unav_start.record["f"]) == {FAN_A, FAN_B}, r_p19_unav_start.record

    r_p19_unav_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=reverse_during_verify(FAN_A, "unavailable", delay=0.01),
    )
    assert sends(r_p19_unav_stop, FAN_A, "homeassistant.turn_off") == 1 and sends(r_p19_unav_stop, FAN_B, "homeassistant.turn_off") == 2, (
        r_p19_unav_stop.calls,
    )
    assert r_p19_unav_stop.record["o"] == [FAN_A] and len(r_p19_unav_stop.logs) == 1, (
        r_p19_unav_stop.record, r_p19_unav_stop.logs,
    )
    ok("CV-P19: verify re-send excludes foreign reversals (start drops f, stop/pending-off drop o), still retries failed fans, preserves CV-P12/P13")

    # 24. CV-P20b: exact context.id match everywhere; child contexts (parent_id == our id) are foreign
    def child_reverse_during_verify(entity, to_state, delay=0.01):
        async def _hook(service, target_e, cnt, hass, call):
            if target_e == entity and cnt == 1:
                child_ctx = Context(parent_id=call.context.id)
                if delay <= 0:
                    hass.states.async_set(entity, to_state, {}, context=child_ctx, timestamp=fake_now().timestamp())
                else:
                    async def _flip():
                        await asyncio.sleep(delay)
                        hass.states.async_set(entity, to_state, {}, context=child_ctx, timestamp=fake_now().timestamp())
                    hass.async_create_task(_flip())
        return _hook

    # 24a. Child-context reversal on start -> NOT re-sent, dropped from f
    r_p20b_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=dropped(FAN_B, 1),
        on_call=child_reverse_during_verify(FAN_A, "off", delay=0.01),
    )
    assert sends(r_p20b_start, FAN_A, "homeassistant.turn_on") == 1, r_p20b_start.calls
    assert sends(r_p20b_start, FAN_B, "homeassistant.turn_on") == 2, r_p20b_start.calls
    assert r_p20b_start.finals[FAN_A] == "off" and r_p20b_start.finals[FAN_B] == "on", r_p20b_start.finals
    assert r_p20b_start.record["f"] == [FAN_B], r_p20b_start.record

    # 24b. Child-context reversal on stop -> NOT re-sent, dropped from o, logs left-on warning
    r_p20b_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=child_reverse_during_verify(FAN_A, "on", delay=0.01),
    )
    assert sends(r_p20b_stop, FAN_A, "homeassistant.turn_off") == 1, r_p20b_stop.calls
    assert sends(r_p20b_stop, FAN_B, "homeassistant.turn_off") == 2, r_p20b_stop.calls
    assert r_p20b_stop.finals[FAN_A] == "on" and r_p20b_stop.finals[FAN_B] == "off", r_p20b_stop.finals
    assert r_p20b_stop.record["o"] == [] and len(r_p20b_stop.logs) == 1, (r_p20b_stop.record, r_p20b_stop.logs)
    assert FAN_A in r_p20b_stop.logs[0]["message"] and "left on: changed outside this automation during stop" in r_p20b_stop.logs[0]["message"], (
        r_p20b_stop.logs,
    )

    # 24c. Child-context reversal on pending-off (ha_start and fan_change recovery) -> NOT re-sent, dropped from o, warns
    r_p20b_po = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_po_p19, fan_ts=rec_po_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=child_reverse_during_verify(FAN_A, "on", delay=0.01),
    )
    assert sends(r_p20b_po, FAN_A, "homeassistant.turn_off") == 1 and sends(r_p20b_po, FAN_B, "homeassistant.turn_off") == 2, r_p20b_po.calls
    assert r_p20b_po.record["o"] == [] and len(r_p20b_po.logs) == 1, (r_p20b_po.record, r_p20b_po.logs)
    assert "left on: changed outside this automation during pending-off" in r_p20b_po.logs[0]["message"], r_p20b_po.logs

    r_p20b_po_fc = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", run_state=rec_po_fc_p19, fan_ts=now_ts - 1),
        on_call=child_reverse_during_verify(FAN_A, "on", delay=0),
    )
    assert sends(r_p20b_po_fc, FAN_A, "homeassistant.turn_off") == 1 and r_p20b_po_fc.record["o"] == [], (
        r_p20b_po_fc.calls, r_p20b_po_fc.record,
    )
    assert len(r_p20b_po_fc.logs) == 1 and "left on: changed outside this automation during pending-off recovery" in r_p20b_po_fc.logs[0]["message"], (
        r_p20b_po_fc.logs,
    )

    # 24d. Stop 120s guard rejects child context (parent_id == this_id) as foreign, while accepting exact id
    child_late_states = base_states(run_state={"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 1805, "u": now_ts - 5, "n": 0})
    child_late_states[FAN_A] = ("on", {}, Context(parent_id="auto-late-1"), now_ts - 10)
    r_p20b_guard = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=child_late_states,
        this_ctx=Context(id="auto-late-1"),
    )
    assert sends(r_p20b_guard, FAN_A) == 0 and r_p20b_guard.finals[FAN_A] == "on", (r_p20b_guard.calls, r_p20b_guard.finals)
    assert len(r_p20b_guard.logs) == 1 and FAN_A in r_p20b_guard.logs[0]["message"], r_p20b_guard.logs

    # 24e. Regression: our own writes carry exact run_ctx_id (and match this_ctx.id) and still count as ours after (b)
    # Slow/unconfirmed own write arriving with run_ctx.id during verify is NOT treated as foreign reversal and IS retried if needed
    async def own_ctx_state_during_verify(service, target_e, cnt, hass, call):
        if target_e == FAN_B and cnt == 1:
            # Simulate our own service call context writing a non-target state on FAN_A with exact run_ctx id
            to_st = "on" if service == "turn_off" else "off"
            hass.states.async_set(FAN_A, to_st, {}, context=call.context, timestamp=fake_now().timestamp())

    r_p20b_own_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_A, 1),
        on_call=own_ctx_state_during_verify,
        run_ctx=Context(id="run-own-99"),
    )
    assert all(c[2].id == "run-own-99" for c in r_p20b_own_stop.calls if c[0] == "homeassistant.turn_off"), r_p20b_own_stop.calls
    assert sends(r_p20b_own_stop, FAN_A, "homeassistant.turn_off") == 2 and r_p20b_own_stop.finals[FAN_A] == "off", (
        r_p20b_own_stop.calls, r_p20b_own_stop.finals,
    )
    assert r_p20b_own_stop.record["o"] == [] and r_p20b_own_stop.logs == [], (r_p20b_own_stop.record, r_p20b_own_stop.logs)

    r_p20b_own_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=dropped(FAN_A, 1),
        on_call=own_ctx_state_during_verify,
        run_ctx=Context(id="run-own-100"),
    )
    assert all(c[2].id == "run-own-100" for c in r_p20b_own_start.calls if c[0] == "homeassistant.turn_on"), r_p20b_own_start.calls
    assert sends(r_p20b_own_start, FAN_A, "homeassistant.turn_on") == 2 and r_p20b_own_start.finals[FAN_A] == "on", (
        r_p20b_own_start.calls, r_p20b_own_start.finals,
    )
    assert set(r_p20b_own_start.record["f"]) == {FAN_A, FAN_B} and r_p20b_own_start.logs == [], (
        r_p20b_own_start.record, r_p20b_own_start.logs,
    )
    ok("CV-P20b: exact context.id match across fan_change/stop guard/reversals; child parent_id treated as foreign; own writes still ours")

    # 25. CV-P20a: fresh check per retry immediately before each re-send (start, stop, pending-off)
    def late_confirm_and_flip_during_a_retry(target_confirm, target_flip=None):
        async def _hook(service, target_e, cnt, hass, call):
            if target_e == FAN_A and cnt == 2:
                # While FAN_A retries, FAN_B confirms late with our own context, optionally followed by person flip
                hass.states.async_set(FAN_B, target_confirm, {}, context=call.context, timestamp=fake_now().timestamp())
                if target_flip is not None:
                    hass.states.async_set(FAN_B, target_flip, {}, context=Context(), timestamp=fake_now().timestamp() + 0.001)
        return _hook

    both_fail_first = lambda e, n, k: e in (FAN_A, FAN_B) and n == 1

    # 25a. Stop: both fail initial turn_off; during A's retry, B confirms off late then person turns B back on -> B not retried, dropped, warns
    r_p20a_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=both_fail_first,
        on_call=late_confirm_and_flip_during_a_retry("off", "on"),
    )
    assert sends(r_p20a_stop, FAN_A, "homeassistant.turn_off") == 2, r_p20a_stop.calls
    assert sends(r_p20a_stop, FAN_B, "homeassistant.turn_off") == 1, r_p20a_stop.calls
    assert r_p20a_stop.finals[FAN_A] == "off" and r_p20a_stop.finals[FAN_B] == "on", r_p20a_stop.finals
    assert r_p20a_stop.record["o"] == [] and len(r_p20a_stop.logs) == 1, (r_p20a_stop.record, r_p20a_stop.logs)
    assert FAN_B in r_p20a_stop.logs[0]["message"] and "left on: changed outside this automation during stop" in r_p20a_stop.logs[0]["message"], (
        r_p20a_stop.logs,
    )

    # Stop late confirm stays off during A's retry -> B not retried, no warning
    r_p20a_stop_ok = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=both_fail_first,
        on_call=late_confirm_and_flip_during_a_retry("off", None),
    )
    assert sends(r_p20a_stop_ok, FAN_B, "homeassistant.turn_off") == 1 and r_p20a_stop_ok.logs == [], (
        r_p20a_stop_ok.calls, r_p20a_stop_ok.logs,
    )

    # 25b. Start: both fail initial turn_on; during A's retry, B confirms on late then person turns B back off -> B not retried, dropped from f
    r_p20a_start = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=both_fail_first,
        on_call=late_confirm_and_flip_during_a_retry("on", "off"),
    )
    assert sends(r_p20a_start, FAN_A, "homeassistant.turn_on") == 2, r_p20a_start.calls
    assert sends(r_p20a_start, FAN_B, "homeassistant.turn_on") == 1, r_p20a_start.calls
    assert r_p20a_start.finals[FAN_A] == "on" and r_p20a_start.finals[FAN_B] == "off", r_p20a_start.finals
    assert r_p20a_start.record["f"] == [FAN_A] and r_p20a_start.logs == [], (r_p20a_start.record, r_p20a_start.logs)

    # Start late confirm stays on during A's retry -> B not retried, stays in f
    r_p20a_start_ok = await run(
        text,
        full_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off"),
        drop=both_fail_first,
        on_call=late_confirm_and_flip_during_a_retry("on", None),
    )
    assert sends(r_p20a_start_ok, FAN_B, "homeassistant.turn_on") == 1 and set(r_p20a_start_ok.record["f"]) == {FAN_A, FAN_B}, (
        r_p20a_start_ok.calls, r_p20a_start_ok.record,
    )

    # 25c. Pending-off (ha_start): both fail initial turn_off; during A's retry, B confirms off late then person turns B back on -> B not retried, dropped from o, warns
    r_p20a_po = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_po_p19, fan_ts=rec_po_p19["s"]),
        drop=both_fail_first,
        on_call=late_confirm_and_flip_during_a_retry("off", "on"),
    )
    assert sends(r_p20a_po, FAN_A, "homeassistant.turn_off") == 2, r_p20a_po.calls
    assert sends(r_p20a_po, FAN_B, "homeassistant.turn_off") == 1, r_p20a_po.calls
    assert r_p20a_po.finals[FAN_A] == "off" and r_p20a_po.finals[FAN_B] == "on", r_p20a_po.finals
    assert r_p20a_po.record["o"] == [] and len(r_p20a_po.logs) == 1, (r_p20a_po.record, r_p20a_po.logs)
    assert FAN_B in r_p20a_po.logs[0]["message"] and "left on: changed outside this automation during pending-off" in r_p20a_po.logs[0]["message"], (
        r_p20a_po.logs,
    )
    ok("CV-P20a: fresh per-retry check skips late-confirmed and mid-retry-reversed fans on start, stop, and pending-off")

    # 26. CV-P20c: sticky reversal set per run — reversed fan stays out of f/o even if it later goes unavailable
    async def reverse_a_then_unavail_during_b_retry(rev_state):
        async def _hook(service, target_e, cnt, hass, call):
            if target_e == FAN_A and cnt == 1:
                hass.states.async_set(FAN_A, rev_state, {}, context=Context(), timestamp=fake_now().timestamp() + 0.001)
            elif target_e == FAN_B and cnt == 2:
                hass.states.async_set(FAN_A, "unavailable", {}, context=Context(), timestamp=fake_now().timestamp() + 0.002)
        return _hook

    # 26a. Stop: A reverses during initial verify, B fails 1st turn_off, A goes unavailable during B's retry -> A stays out of o
    r_p20c_stop = await run(
        text,
        full_inputs(in_window=True),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_stop_p19, fan_ts=rec_stop_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=await reverse_a_then_unavail_during_b_retry("on"),
    )
    assert sends(r_p20c_stop, FAN_A, "homeassistant.turn_off") == 1, r_p20c_stop.calls
    assert sends(r_p20c_stop, FAN_B, "homeassistant.turn_off") == 2, r_p20c_stop.calls
    assert r_p20c_stop.finals[FAN_A] == "unavailable" and r_p20c_stop.finals[FAN_B] == "off", r_p20c_stop.finals
    assert r_p20c_stop.record["f"] == [] and r_p20c_stop.record["o"] == [], r_p20c_stop.record
    assert len(r_p20c_stop.logs) == 1 and FAN_A in r_p20c_stop.logs[0]["message"] and "left on: changed outside this automation during stop" in r_p20c_stop.logs[0]["message"], (
        r_p20c_stop.logs,
    )

    # 26b. Stop (3 fans): B reverses during A's retry (caught by per-retry check), then B goes unavailable during C's retry -> B stays out of o
    async def stop_mid_retry_rev_then_unavail(service, target_e, cnt, hass, call):
        if target_e == FAN_A and cnt == 2:
            hass.states.async_set(FAN_B, "off", {}, context=call.context, timestamp=fake_now().timestamp())
            hass.states.async_set(FAN_B, "on", {}, context=Context(), timestamp=fake_now().timestamp() + 0.001)
        elif target_e == FAN_C and cnt == 2:
            hass.states.async_set(FAN_B, "unavailable", {}, context=Context(), timestamp=fake_now().timestamp() + 0.002)

    rec_stop_3 = {"f": [FAN_A, FAN_B, FAN_C], "o": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_p20c_stop3 = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A, FAN_B, FAN_C]),
        trig("run_end"),
        states=base_states(fan_a="on", fan_b="on", fan_c="on", run_state=rec_stop_3, fan_ts=rec_stop_3["s"]),
        drop=lambda e, n, k: e in (FAN_A, FAN_B, FAN_C) and n == 1,
        on_call=stop_mid_retry_rev_then_unavail,
    )
    assert sends(r_p20c_stop3, FAN_B, "homeassistant.turn_off") == 1, r_p20c_stop3.calls
    assert r_p20c_stop3.record["o"] == [] and len(r_p20c_stop3.logs) == 1 and FAN_B in r_p20c_stop3.logs[0]["message"], (
        r_p20c_stop3.record, r_p20c_stop3.logs,
    )

    # 26c. Pending-off (ha_start): A reverses during initial verify, B fails 1st turn_off, A goes unavailable during B's retry -> A stays out of o
    r_p20c_po = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="on", run_state=rec_po_p19, fan_ts=rec_po_p19["s"]),
        drop=dropped(FAN_B, 1),
        on_call=await reverse_a_then_unavail_during_b_retry("on"),
    )
    assert sends(r_p20c_po, FAN_A, "homeassistant.turn_off") == 1 and sends(r_p20c_po, FAN_B, "homeassistant.turn_off") == 2, (
        r_p20c_po.calls,
    )
    assert r_p20c_po.record["o"] == [] and len(r_p20c_po.logs) == 1, (r_p20c_po.record, r_p20c_po.logs)
    assert FAN_A in r_p20c_po.logs[0]["message"] and "left on: changed outside this automation during pending-off" in r_p20c_po.logs[0]["message"], (
        r_p20c_po.logs,
    )

    # 26d. Start (3 fans): B reverses during A's retry, then B goes unavailable during C's retry -> B stays out of f, no failed_on warning
    async def start_mid_retry_rev_then_unavail(service, target_e, cnt, hass, call):
        if target_e == FAN_A and cnt == 2:
            hass.states.async_set(FAN_B, "on", {}, context=call.context, timestamp=fake_now().timestamp())
            hass.states.async_set(FAN_B, "off", {}, context=Context(), timestamp=fake_now().timestamp() + 0.001)
        elif target_e == FAN_C and cnt == 2:
            hass.states.async_set(FAN_B, "unavailable", {}, context=Context(), timestamp=fake_now().timestamp() + 0.002)

    r_p20c_start = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A, FAN_B, FAN_C]),
        trig("co2_high", CO2),
        states=base_states(co2="1100", fan_a="off", fan_b="off", fan_c="off"),
        drop=lambda e, n, k: e in (FAN_A, FAN_B, FAN_C) and n == 1,
        on_call=start_mid_retry_rev_then_unavail,
    )
    assert sends(r_p20c_start, FAN_B, "homeassistant.turn_on") == 1, r_p20c_start.calls
    assert set(r_p20c_start.record["f"]) == {FAN_A, FAN_C} and FAN_B not in r_p20c_start.record["f"], r_p20c_start.record
    assert r_p20c_start.logs == [], r_p20c_start.logs
    assert len(r_p20c_start.logbook) == 1 and f"dropped (external): {FAN_B}" in r_p20c_start.logbook[0]["message"], r_p20c_start.logbook
    ok("CV-P20c: sticky reversal set keeps reversed fans out of f/o even if they later go unavailable")

    # 27. CV-P21a: stale fan_change 'off' never drops current ownership (queued Script race + timestamp guard)
    # 27a. Queued regression reproducing Codex's sequence with HA's queued Script runtime and real fan_change trigger:
    #      During a stop (run_end), schedule queues after FAN_A turns off; FAN_B's own 'off' event then passes the
    #      fan_change context filter because `this.context` belongs to the schedule run; schedule starts both fans,
    #      then the queued stale 'off' event executes -> both fans stay owned and both turn off at the next deadline.
    async def test_queued_stop_then_schedule(delay_b_confirm=False):
        bp_text = text.replace("verify_settle_s: 5", "verify_settle_s: 0.05")
        base_dt = _real_now(dt_util.UTC).replace(microsecond=100_000)
        sec_ts = int(base_dt.timestamp())
        _clock[0] = (base_dt, 0.0, time.monotonic())
        with tempfile.TemporaryDirectory(prefix="co2-queued-") as config:
            hass = core.HomeAssistant(config)
            core._hass.hass = hass
            hass.config.time_zone = "UTC"
            loader.async_setup(hass)
            await trigger_helper.async_setup(hass)

            t0 = sec_ts - 1805
            init_rec = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": t0, "a": t0, "u": t0 + 1800, "n": 0}
            init_states = base_states(co2="750", fan_a="on", fan_b="on", run_state=init_rec, fan_ts=t0)
            for entity_id, entry in init_states.items():
                state, attrs, ctx = entry[:3]
                ts = entry[3] if len(entry) > 3 and entry[3] is not None else fake_now().timestamp()
                hass.states.async_set(entity_id, state, attrs, context=ctx, timestamp=ts)
            hass.states.async_set(THIS, "on", {"id": SLUG}, context=Context(id="init-ctx"), timestamp=fake_now().timestamp())
            await hass.async_block_till_done()

            valid = expand(bp_text, full_inputs(in_window=True))
            actions = await async_validate_actions_config(hass, valid["actions"])
            conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
            triggers = await async_validate_trigger_config(hass, valid["triggers"])
            trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
            cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, None, "co2-queued")
            script = Script(hass, actions, "co2-queued", "automation", script_mode=valid["mode"], max_runs=valid["max"])

            run_order = []
            sched_tasks = []

            async def dispatch(run_variables, context=None):
                trigger_ctx = Context(parent_id=context.id if context is not None else None)
                this_st = hass.states.get(THIS)
                vars_rendered = valid["variables"].async_render(hass, {**trigger_vars, "this": this_st, **run_variables})
                if not cond_fn(vars_rendered):
                    return None
                # Mirror AutomationEntity._async_trigger: set `this` context and clear script_stack_cv before queueing on script.async_run.
                hass.states.async_set(THIS, "on", {"id": SLUG}, context=trigger_ctx, timestamp=fake_now().timestamp())
                script_mod.script_stack_cv.set([])
                t = vars_rendered.get("trigger", {})
                run_order.append(("queued", t.get("id"), t.get("entity_id")))
                res = await script.async_run(vars_rendered, trigger_ctx)
                run_order.append(("ran", t.get("id"), t.get("entity_id")))
                return res

            async def on_call(service, entity, cnt, hass_ref, call):
                if service == "turn_off" and entity == FAN_A and cnt == 1:
                    # Queue schedule right after A turns off, before B turns off.
                    sched_tasks.append(hass_ref.async_create_task(dispatch({"trigger": trig("schedule")})))
                    await asyncio.sleep(0)
                elif service == "turn_off" and entity == FAN_B and cnt == 1:
                    # Yield so the real fan_change trigger for B's 'off' evaluates with `this.context` == schedule's ctx and queues after schedule.
                    await asyncio.sleep(0)
                    await asyncio.sleep(0)

            drop_fn = (lambda e, n, k: e == FAN_B and k == "turn_on") if delay_b_confirm else (lambda *a: False)
            rig = Rig(hass, drop_fn, on_call=on_call)
            rig.register()

            async def on_ha_trigger(run_variables, context=None):
                t = run_variables.get("trigger", {})
                if t.get("id") == "fan_change":
                    sched_tasks.append(hass.async_create_task(dispatch(run_variables, context)))

            unsub = await async_initialize_triggers(
                hass, triggers, on_ha_trigger, "automation", "co2-queued", lambda *a, **kw: None, variables=trigger_vars,
            )
            try:
                await dispatch({"trigger": trig("run_end")})
                if sched_tasks:
                    await asyncio.gather(*sched_tasks)
                await hass.async_block_till_done()

                # Verify the queued race actually happened in order: run_end queued -> schedule queued -> fan_change queued -> ran in order
                assert ("queued", "fan_change", FAN_B) in run_order, f"expected fan_change for {FAN_B} to pass condition and queue: {run_order}"
                assert run_order.index(("ran", "schedule", None)) < run_order.index(("ran", "fan_change", FAN_B)), run_order

                rec_after_sched = json.loads(hass.states.get(RUN_STATE).state)
                assert set(rec_after_sched["f"]) == {FAN_A, FAN_B} and rec_after_sched["r"] == "sched", rec_after_sched
                assert rec_after_sched["a"] >= sec_ts + 1, (sec_ts, rec_after_sched)

                if delay_b_confirm:
                    assert hass.states.get(FAN_A).state == "on" and hass.states.get(FAN_B).state == "off", (
                        hass.states.get(FAN_A).state, hass.states.get(FAN_B).state,
                    )
                    # Delayed turn_on confirmation for FAN_B arrives after schedule and queued stale fan_change finished.
                    b_turn_on_ctx = rig.res.sends(FAN_B, "homeassistant.turn_on")[0][2]
                    hass.states.async_set(FAN_B, "on", {}, context=b_turn_on_ctx, timestamp=fake_now().timestamp())
                    await hass.async_block_till_done()

                assert hass.states.get(FAN_A).state == "on" and hass.states.get(FAN_B).state == "on", (
                    hass.states.get(FAN_A).state, hass.states.get(FAN_B).state,
                )

                # Advance clock past the schedule deadline u and fire run_end -> both fans turn off cleanly
                _clock[0] = (base_dt, 1805.0, time.monotonic())
                await dispatch({"trigger": trig("run_end")})
                await hass.async_block_till_done()

                assert hass.states.get(FAN_A).state == "off" and hass.states.get(FAN_B).state == "off", (
                    hass.states.get(FAN_A).state, hass.states.get(FAN_B).state,
                )
                rec_after_end = json.loads(hass.states.get(RUN_STATE).state)
                assert rec_after_end["f"] == [] and rec_after_end["o"] == [], rec_after_end
            finally:
                if unsub:
                    unsub()
                _clock[0] = None
                await script.async_stop()
                await hass.async_stop()

    await test_queued_stop_then_schedule(delay_b_confirm=False)

    # 27b. Stale 'off' event does NOT drop from f or o even when fan is currently 'off' if to_state.last_changed <= a (and fallback s)
    stale_rec_f = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 100, "a": now_ts, "u": now_ts + 1800, "n": 0}
    r_p21_stale_f = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=now_ts - 1),
        states=base_states(fan_a="off", fan_b="on", run_state=stale_rec_f),
    )
    assert r_p21_stale_f.calls == [] and set(r_p21_stale_f.record["f"]) == {FAN_A, FAN_B}, (
        r_p21_stale_f.calls, r_p21_stale_f.record,
    )

    # Fallback to `s` when `a` is absent: to_state.last_changed <= s must NOT drop
    stale_rec_s = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts, "u": now_ts + 1800, "n": 0}
    r_p21_stale_s = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=now_ts),
        states=base_states(fan_a="off", run_state=stale_rec_s),
    )
    assert r_p21_stale_s.calls == [] and r_p21_stale_s.record["f"] == [FAN_A], (
        r_p21_stale_s.calls, r_p21_stale_s.record,
    )

    # Stale 'off' event for pending-off `o`: current state 'on' OR to_state.last_changed <= a must NOT drop from o
    stale_rec_o = {"f": [], "o": [FAN_A], "r": "co2", "s": now_ts - 100, "a": now_ts, "u": now_ts - 5, "n": now_ts + 1800}
    r_p21_stale_o_on = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=now_ts + 5),
        states=base_states(fan_a="on", run_state=stale_rec_o),
    )
    assert r_p21_stale_o_on.calls == [] and r_p21_stale_o_on.record["o"] == [FAN_A], (
        r_p21_stale_o_on.calls, r_p21_stale_o_on.record,
    )
    r_p21_stale_o_ts = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=now_ts - 1),
        states=base_states(fan_a="off", run_state=stale_rec_o),
    )
    assert r_p21_stale_o_ts.calls == [] and r_p21_stale_o_ts.record["o"] == [FAN_A], (
        r_p21_stale_o_ts.calls, r_p21_stale_o_ts.record,
    )

    # 27c. Real external 'off' AFTER last actuation `a` (and fallback `s`) STILL drops from f and from o
    live_rec_f = {"f": [FAN_A, FAN_B], "o": [], "r": "sched", "s": now_ts - 100, "a": now_ts - 5, "u": now_ts + 1700, "n": 0}
    r_p21_ext_f = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=now_ts - 1),
        states=base_states(fan_a="off", fan_b="on", run_state=live_rec_f),
    )
    assert r_p21_ext_f.record["f"] == [FAN_B], r_p21_ext_f.record

    live_rec_o = {"f": [], "o": [FAN_A], "r": "co2", "s": now_ts - 100, "a": now_ts - 5, "u": now_ts - 10, "n": now_ts + 1700}
    r_p21_ext_o = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=now_ts - 1),
        states=base_states(fan_a="off", run_state=live_rec_o),
    )
    assert r_p21_ext_o.record["o"] == [], r_p21_ext_o.record
    ok("CV-P21a: stale fan_change 'off' never drops current ownership; real external off after a still drops from f and o")

    # 28. CV-P22a: every write of `a` rounds UP to the next whole second (ceil) so same-second stale 'off' never drops unconfirmed fans
    # 28a. Sub-second stale 'off' later in the same wall-clock second as `a`'s write (with B still off) keeps B in `f`
    #      Tested across all 3 `a`-writing paths: start/extend, owned-fan unavailable->on recovery, and ha_start refresh.
    def subsec_offset():
        # Shift the fake clock so an `a` write lands mid-second. The anchor
        # second itself is read back from each run's own record below, so HA
        # setup time no longer eats into a pre-run budget.
        snap = _real_now(dt_util.UTC)
        return 0.2 - (snap.microsecond / 1_000_000.0)

    a_writes = []

    async def note_a_write(kind, entity, cnt, hass, call):
        if kind == "set_value" and entity == RUN_STATE:
            a_writes.append(fake_now().timestamp())

    def assert_ceiled(label, a_val):
        # `a` is ceil() of the render instant; the first run_state write lands
        # just after it. Tolerate only a render straddling a whole second.
        assert a_writes, (label, "no run_state write observed")
        w = a_writes[0]
        if a_val == math.floor(w) and w - math.floor(w) < 0.05:
            return
        assert a_val == math.ceil(w), (label, a_val, w)

    r_p22_start = await run(
        text,
        full_inputs(in_window=True),
        trig("schedule"),
        states=base_states(co2="750", fan_a="off", fan_b="off"),
        drop=dropped(FAN_B),
        offset_s=subsec_offset(),
    )
    s0 = r_p22_start.record["s"]
    assert r_p22_start.record["a"] == s0 + 1, (s0, r_p22_start.record)
    assert set(r_p22_start.record["f"]) == {FAN_A, FAN_B}, r_p22_start.record

    r_p22_same_sec_off = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="on", to="off", to_ctx=Context(), to_ts=s0 + 0.4),
        states=base_states(fan_a="on", fan_b="off", run_state=r_p22_start.record),
    )
    assert r_p22_same_sec_off.calls == [] and set(r_p22_same_sec_off.record["f"]) == {FAN_A, FAN_B}, (
        r_p22_same_sec_off.calls, r_p22_same_sec_off.record,
    )

    # Real external 'off' >= 1 s after `a` still drops FAN_B from `f`
    r_p22_real_off = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="on", to="off", to_ctx=Context(), to_ts=r_p22_start.record["a"] + 1.0),
        states=base_states(fan_a="on", fan_b="off", run_state=r_p22_start.record),
    )
    assert r_p22_real_off.record["f"] == [FAN_A], r_p22_real_off.record

    # Owned-fan recovery (unavailable -> on) rounds `a` up -> same-second stale 'off' for unconfirmed FAN_B keeps FAN_B in `f`
    now_recov = int(_real_now().timestamp())
    rec_before_recov = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_recov - 600, "a": now_recov - 600, "u": now_recov + 1200, "n": 0}
    del a_writes[:]
    r_p22_recov = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_A, frm="unavailable", to="on", to_ctx=Context()),
        states=base_states(fan_a="on", fan_b="off", run_state=rec_before_recov),
        offset_s=subsec_offset(),
        on_call=note_a_write,
    )
    assert r_p22_recov.record["a"] > rec_before_recov["a"], (rec_before_recov, r_p22_recov.record)
    assert_ceiled("recov", r_p22_recov.record["a"])
    r_p22_recov_stale = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="on", to="off", to_ctx=Context(), to_ts=r_p22_recov.record["a"] - 0.6),
        states=base_states(fan_a="on", fan_b="off", run_state=r_p22_recov.record),
    )
    assert r_p22_recov_stale.calls == [] and set(r_p22_recov_stale.record["f"]) == {FAN_A, FAN_B}, (
        r_p22_recov_stale.calls, r_p22_recov_stale.record,
    )

    # ha_start refresh rounds `a` up -> same-second stale 'off' for unconfirmed FAN_B keeps FAN_B in `f`
    now_ha = int(_real_now().timestamp())
    rec_before_ha = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ha - 600, "a": now_ha - 600, "u": now_ha + 1200, "n": 0}
    del a_writes[:]
    r_p22_ha = await run(
        text,
        full_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(fan_a="on", fan_b="off", run_state=rec_before_ha, fan_ts=now_ha),
        offset_s=subsec_offset(),
        on_call=note_a_write,
    )
    assert r_p22_ha.record["a"] > rec_before_ha["a"], (rec_before_ha, r_p22_ha.record)
    assert_ceiled("ha_start", r_p22_ha.record["a"])
    r_p22_ha_stale = await run(
        text,
        full_inputs(in_window=True),
        trig("fan_change", FAN_B, frm="on", to="off", to_ctx=Context(), to_ts=r_p22_ha.record["a"] - 0.6),
        states=base_states(fan_a="on", fan_b="off", run_state=r_p22_ha.record),
    )
    assert r_p22_ha_stale.calls == [] and set(r_p22_ha_stale.record["f"]) == {FAN_A, FAN_B}, (
        r_p22_ha_stale.calls, r_p22_ha_stale.record,
    )

    # 28b. 27a queued stop+schedule sequence with B's turn_on confirmation delayed past the schedule run and stale fan_change
    await test_queued_stop_then_schedule(delay_b_confirm=True)
    ok("CV-P22a: ceil(now) on all `a` writes blocks same-second stale 'off' (incl. delayed B confirm in queued 27a) while external off >= 1 s after `a` still drops")

    # 29. CV-H18 / CV-H19: HVAC-only start & extend: only off_mode owned, already on_mode & third mode untouched, HVAC mode/setpoints preserved
    hvac_cfg3 = hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A, CLIMATE_B, CLIMATE_C])
    hvac_start_states = base_states(
        co2="1100",
        **{
            CLIMATE_A: climate_state("heat", "auto", current_temperature=68, temperature=70),
            CLIMATE_B: climate_state("heat", "on", current_temperature=68, temperature=70),
            CLIMATE_C: climate_state("cool", "circulate", current_temperature=74, temperature=72),
        },
    )
    r_hvac_start = await run(text, hvac_cfg3, trig("co2_high", CO2), states=hvac_start_states)
    assert sends(r_hvac_start, CLIMATE_A, "climate.set_fan_mode") == 1, r_hvac_start.calls
    assert r_hvac_start.sends(CLIMATE_A, "climate.set_fan_mode")[0][2] == "on", r_hvac_start.calls
    assert sends(r_hvac_start, CLIMATE_B) == 0 and sends(r_hvac_start, CLIMATE_C) == 0, r_hvac_start.calls
    assert r_hvac_start.final_attrs[CLIMATE_A]["fan_mode"] == "on", r_hvac_start.final_attrs
    assert r_hvac_start.finals[CLIMATE_A] == "heat" and r_hvac_start.final_attrs[CLIMATE_A]["temperature"] == 70, (
        r_hvac_start.finals, r_hvac_start.final_attrs,
    )
    assert r_hvac_start.record["h"] == [CLIMATE_A] and r_hvac_start.record["ho"] == [] and r_hvac_start.record["f"] == [], r_hvac_start.record
    assert len(r_hvac_start.logbook) == 1 and CLIMATE_A in r_hvac_start.logbook[0]["message"] and "on" in r_hvac_start.logbook[0]["message"], (
        r_hvac_start.logbook,
    )

    # hvac_mode="off" with fan_mode="auto" is available and eligible; custom on_mode/off_mode supported
    custom_hvac_cfg = hvac_inputs(
        in_window=True,
        hvac_fans=[CLIMATE_A, CLIMATE_B],
        hvac_fan_on_mode="circulate",
        hvac_fan_off_mode="auto",
    )
    r_hvac_custom = await run(
        text,
        custom_hvac_cfg,
        trig("window_start"),
        states=base_states(
            co2="1150",
            **{
                CLIMATE_A: climate_state("off", "auto"),
                CLIMATE_B: climate_state("heat", "circulate"),
            },
        ),
    )
    assert r_hvac_custom.sends(CLIMATE_A, "climate.set_fan_mode")[0][2] == "circulate", r_hvac_custom.calls
    assert sends(r_hvac_custom, CLIMATE_B) == 0 and r_hvac_custom.record["h"] == [CLIMATE_A], (r_hvac_custom.calls, r_hvac_custom.record)

    # Schedule extend on HVAC-only CO2 run adds newly eligible CLIMATE_B
    rec_hvac_co2 = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 300, "n": 0}
    r_hvac_ext = await run(
        text,
        hvac_inputs(in_window=True),
        trig("schedule"),
        states=base_states(
            co2="900",
            run_state=rec_hvac_co2,
            **{
                CLIMATE_A: climate_state("heat", "on"),
                CLIMATE_B: climate_state("heat", "auto"),
            },
        ),
    )
    assert sends(r_hvac_ext, CLIMATE_A) == 0 and sends(r_hvac_ext, CLIMATE_B, "climate.set_fan_mode") == 1, r_hvac_ext.calls
    assert set(r_hvac_ext.record["h"]) == {CLIMATE_A, CLIMATE_B} and r_hvac_ext.record["r"] == "sched", r_hvac_ext.record
    ok("CV-H18/H19: HVAC-only start & extend own only off_mode, skip already on_mode & third mode, preserve hvac_mode/setpoints")

    # 30. CV-H19: HVAC-only stop (run_end, co2_low, window_end) resets only owned thermostats still at on_mode
    stop_hvac_states = base_states(
        co2="1100",
        run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
        **{
            CLIMATE_A: climate_state("heat", "on", current_temperature=67, temperature=70),
            CLIMATE_B: climate_state("heat", "on"),
            CLIMATE_C: climate_state("cool", "circulate"),
        },
    )
    r_hvac_stop = await run(text, hvac_cfg3, trig("run_end"), states=stop_hvac_states)
    assert sends(r_hvac_stop, CLIMATE_A, "climate.set_fan_mode") == 1, r_hvac_stop.calls
    assert r_hvac_stop.sends(CLIMATE_A, "climate.set_fan_mode")[0][2] == "auto", r_hvac_stop.calls
    assert sends(r_hvac_stop, CLIMATE_B) == 0 and sends(r_hvac_stop, CLIMATE_C) == 0, r_hvac_stop.calls
    assert r_hvac_stop.final_attrs[CLIMATE_A]["fan_mode"] == "auto", r_hvac_stop.final_attrs
    assert r_hvac_stop.finals[CLIMATE_A] == "heat" and r_hvac_stop.final_attrs[CLIMATE_A]["temperature"] == 70, (
        r_hvac_stop.finals, r_hvac_stop.final_attrs,
    )
    assert r_hvac_stop.final_attrs[CLIMATE_B]["fan_mode"] == "on", r_hvac_stop.final_attrs
    assert r_hvac_stop.record["h"] == [] and r_hvac_stop.record["ho"] == [] and r_hvac_stop.record["n"] >= now_ts + 1790, r_hvac_stop.record
    assert len(r_hvac_stop.logbook) == 1 and CLIMATE_A in r_hvac_stop.logbook[0]["message"] and "auto" in r_hvac_stop.logbook[0]["message"], (
        r_hvac_stop.logbook,
    )

    # Owned thermostat already changed externally to non-on_mode before stop -> dropped without commanding
    r_hvac_stop_other = await run(
        text,
        hvac_inputs(in_window=True),
        trig("co2_low", CO2),
        states=base_states(
            co2="700",
            run_state={"f": [], "o": [], "h": [CLIMATE_A, CLIMATE_B], "ho": [], "r": "co2", "s": now_ts - 700, "a": now_ts - 700, "u": now_ts + 1100, "n": 0},
            **{
                CLIMATE_A: climate_state("heat", "circulate"),
                CLIMATE_B: climate_state("heat", "on"),
            },
        ),
    )
    assert sends(r_hvac_stop_other, CLIMATE_A) == 0 and sends(r_hvac_stop_other, CLIMATE_B, "climate.set_fan_mode") == 1, (
        r_hvac_stop_other.calls,
    )
    assert r_hvac_stop_other.final_attrs[CLIMATE_A]["fan_mode"] == "circulate" and r_hvac_stop_other.final_attrs[CLIMATE_B]["fan_mode"] == "auto", (
        r_hvac_stop_other.final_attrs,
    )
    assert r_hvac_stop_other.record["h"] == [] and r_hvac_stop_other.record["ho"] == [], r_hvac_stop_other.record
    ok("CV-H19: HVAC stop resets only owned thermostats still at on_mode, drops non-on without commanding")

    # 31. CV-H19: HVAC start verify (re-send once on off_mode, third mode drops, unavailable/persistent fail retains h, write-before-actuate)
    # 31a. CLIMATE_B drops 1st set_fan_mode (still at off_mode) -> re-sent once and succeeds
    r_hvac_retry = await run(
        text,
        hvac_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "auto")}),
        drop=dropped(CLIMATE_B, 1),
    )
    assert sends(r_hvac_retry, CLIMATE_A, "climate.set_fan_mode") == 1 and sends(r_hvac_retry, CLIMATE_B, "climate.set_fan_mode") == 2, (
        r_hvac_retry.calls,
    )
    assert set(r_hvac_retry.record["h"]) == {CLIMATE_A, CLIMATE_B} and r_hvac_retry.logs == [], (
        r_hvac_retry.record, r_hvac_retry.logs,
    )

    # 31b. CLIMATE_B drops both attempts -> ownership retained in h (CV-P12), warning logged naming thermostat & modes
    r_hvac_fail_on = await run(
        text,
        hvac_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "auto")}),
        drop=dropped(CLIMATE_B),
    )
    assert sends(r_hvac_fail_on, CLIMATE_B, "climate.set_fan_mode") == 2, r_hvac_fail_on.calls
    assert set(r_hvac_fail_on.record["h"]) == {CLIMATE_A, CLIMATE_B} and len(r_hvac_fail_on.logs) == 1, (
        r_hvac_fail_on.record, r_hvac_fail_on.logs,
    )
    assert CLIMATE_B in r_hvac_fail_on.logs[0]["message"] and "on" in r_hvac_fail_on.logs[0]["message"], r_hvac_fail_on.logs

    # 31c. During start verify, CLIMATE_A changes to a third mode ("circulate") -> NOT re-sent, dropped from h
    def hvac_set_mode_during_verify(entity, fan_mode, delay=0.01, hvac_mode="heat"):
        async def _hook(service, target_e, cnt, hass, call):
            if target_e == entity and cnt == 1:
                async def _flip():
                    if delay > 0:
                        await asyncio.sleep(delay)
                    st = hass.states.get(entity)
                    attrs = dict(st.attributes) if st else {}
                    attrs["fan_mode"] = fan_mode
                    hass.states.async_set(entity, hvac_mode if st is None else st.state, attrs, context=Context(), timestamp=fake_now().timestamp())
                if delay <= 0:
                    await _flip()
                else:
                    hass.async_create_task(_flip())
        return _hook

    r_hvac_third_verify = await run(
        text,
        hvac_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "auto")}),
        drop=dropped(CLIMATE_B, 1),
        on_call=hvac_set_mode_during_verify(CLIMATE_A, "circulate", delay=0.01),
    )
    assert sends(r_hvac_third_verify, CLIMATE_A, "climate.set_fan_mode") == 1, r_hvac_third_verify.calls
    assert sends(r_hvac_third_verify, CLIMATE_B, "climate.set_fan_mode") == 2, r_hvac_third_verify.calls
    assert r_hvac_third_verify.record["h"] == [CLIMATE_B] and CLIMATE_A not in r_hvac_third_verify.record["h"], (
        r_hvac_third_verify.record,
    )

    # 31d. Thermostat becomes unavailable during start verify -> NOT dropped (CV-P12), NOT re-sent, warning logged
    async def hvac_unavail_during_verify(service, target_e, cnt, hass, call):
        if target_e == CLIMATE_A and cnt == 1:
            async def _drop():
                await asyncio.sleep(0.01)
                hass.states.async_set(CLIMATE_A, "unavailable", {}, context=Context(), timestamp=fake_now().timestamp())
            hass.async_create_task(_drop())

    r_hvac_unav_verify = await run(
        text,
        hvac_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "auto")}),
        drop=dropped(CLIMATE_B, 1),
        on_call=hvac_unavail_during_verify,
    )
    assert sends(r_hvac_unav_verify, CLIMATE_A, "climate.set_fan_mode") == 1, r_hvac_unav_verify.calls
    assert set(r_hvac_unav_verify.record["h"]) == {CLIMATE_A, CLIMATE_B} and len(r_hvac_unav_verify.logs) == 1, (
        r_hvac_unav_verify.record, r_hvac_unav_verify.logs,
    )

    # 31e. Write-before-actuate failure on HVAC start -> zero climate.set_fan_mode calls
    r_hvac_rs_fail = await run(
        text,
        hvac_inputs(in_window=True),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{CLIMATE_A: climate_state("heat", "auto")}),
        drop=dropped(RUN_STATE),
    )
    assert sends(r_hvac_rs_fail, CLIMATE_A) == 0 and sends(r_hvac_rs_fail, RUN_STATE, "input_text.set_value") == 2, (
        r_hvac_rs_fail.calls,
    )
    assert r_hvac_rs_fail.record is None and len(r_hvac_rs_fail.logs) == 1, (r_hvac_rs_fail.record, r_hvac_rs_fail.logs)
    ok("CV-H19: HVAC start verify retries on off_mode, drops on third mode, retains on unavailable/fail, writes before actuate")

    # 32. CV-H19 / CV-H23: hvac_fan_change drops on current non-on_mode, later person on_mode not reset, stale queued on_mode no drop
    rec_hvac_two = {"f": [], "o": [], "h": [CLIMATE_A, CLIMATE_B], "ho": [], "r": "co2", "s": now_ts - 100, "a": now_ts - 100, "u": now_ts + 1700, "n": 0}

    # 32a. Person sets CLIMATE_A to auto mid-run -> dropped from h; CLIMATE_B stays in h, n unchanged
    r_hfc_drop1 = await run(
        text,
        hvac_inputs(in_window=True),
        trig("hvac_fan_change", CLIMATE_A, frm="heat", to="heat", frm_attrs={"fan_mode": "on"}, to_attrs={"fan_mode": "auto"}),
        states=base_states(
            run_state=rec_hvac_two,
            **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert r_hfc_drop1.record["h"] == [CLIMATE_B] and r_hfc_drop1.record["n"] == 0, r_hfc_drop1.record

    # Drop last thermostat CLIMATE_B -> h=[], n set, logbook written
    r_hfc_drop2 = await run(
        text,
        hvac_inputs(in_window=True),
        trig("hvac_fan_change", CLIMATE_B, frm="heat", to="heat", frm_attrs={"fan_mode": "on"}, to_attrs={"fan_mode": "auto"}),
        states=base_states(
            run_state=r_hfc_drop1.record,
            **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "auto")},
        ),
    )
    assert r_hfc_drop2.record["h"] == [] and r_hfc_drop2.record["n"] >= now_ts + 1790, r_hfc_drop2.record
    assert len(r_hfc_drop2.logbook) == 1 and CLIMATE_B in r_hfc_drop2.logbook[0]["message"], r_hfc_drop2.logbook

    # Later person turns CLIMATE_A back to on_mode -> at run_end (if CLIMATE_B still owned), CLIMATE_A is NOT reset!
    r_hfc_later_person = await run(
        text,
        hvac_inputs(in_window=True),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_B], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert sends(r_hfc_later_person, CLIMATE_A) == 0 and r_hfc_later_person.final_attrs[CLIMATE_A]["fan_mode"] == "on", (
        r_hfc_later_person.calls, r_hfc_later_person.final_attrs,
    )
    assert sends(r_hfc_later_person, CLIMATE_B, "climate.set_fan_mode") == 1 and r_hfc_later_person.final_attrs[CLIMATE_B]["fan_mode"] == "auto", (
        r_hfc_later_person.calls, r_hfc_later_person.final_attrs,
    )

    # 32b. Stale queued hvac_fan_change (trigger to_state says fan_mode="auto") when CURRENT fan_mode is "on" -> NO drop!
    r_hfc_stale_on = await run(
        text,
        hvac_inputs(in_window=True),
        trig("hvac_fan_change", CLIMATE_A, frm="heat", to="heat", frm_attrs={"fan_mode": "on"}, to_attrs={"fan_mode": "auto"}),
        states=base_states(
            run_state=rec_hvac_two,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert r_hfc_stale_on.calls == [] and set(r_hfc_stale_on.record["h"]) == {CLIMATE_A, CLIMATE_B}, (
        r_hfc_stale_on.calls, r_hfc_stale_on.record,
    )

    # 32c. Unavailable dropout on thermostat in `h` must NOT drop ownership
    r_hfc_unav = await run(
        text,
        hvac_inputs(in_window=True),
        trig("hvac_fan_change", CLIMATE_A, frm="heat", to="unavailable", frm_attrs={"fan_mode": "on"}, to_attrs={}),
        states=base_states(
            run_state=rec_hvac_two,
            **{CLIMATE_A: climate_state("unavailable"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert r_hfc_unav.calls == [] and set(r_hfc_unav.record["h"]) == {CLIMATE_A, CLIMATE_B}, (
        r_hfc_unav.calls, r_hfc_unav.record,
    )
    ok("CV-H19/H23: hvac_fan_change drops on current non-on_mode, ignores stale queued on_mode and unavailable dropouts")

    # 33. CV-H19 / CV-H23: Pending reset `ho` lifecycle (unavailable/fail at stop -> ho, reset on recovery at on_mode, drop on non-on)
    # 33a. Unavailable at stop -> moved to ho + warning; stop retry on still-on thermostat
    r_hvac_stop_unav = await run(
        text,
        hvac_inputs(in_window=True),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A, CLIMATE_B], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("unavailable"), CLIMATE_B: climate_state("heat", "on")},
        ),
        drop=dropped(CLIMATE_B, 1),
    )
    assert sends(r_hvac_stop_unav, CLIMATE_A) == 0 and sends(r_hvac_stop_unav, CLIMATE_B, "climate.set_fan_mode") == 2, (
        r_hvac_stop_unav.calls,
    )
    assert r_hvac_stop_unav.final_attrs[CLIMATE_B]["fan_mode"] == "auto", r_hvac_stop_unav.final_attrs
    assert r_hvac_stop_unav.record["h"] == [] and r_hvac_stop_unav.record["ho"] == [CLIMATE_A], r_hvac_stop_unav.record
    assert len(r_hvac_stop_unav.logs) == 1 and CLIMATE_A in r_hvac_stop_unav.logs[0]["message"] and "auto" in r_hvac_stop_unav.logs[0]["message"], (
        r_hvac_stop_unav.logs,
    )

    # Stop fails both attempts on CLIMATE_B -> kept in ho + warning
    r_hvac_stop_fail = await run(
        text,
        hvac_inputs(in_window=True),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_B], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{CLIMATE_B: climate_state("heat", "on")},
        ),
        drop=dropped(CLIMATE_B),
    )
    assert sends(r_hvac_stop_fail, CLIMATE_B, "climate.set_fan_mode") == 2 and r_hvac_stop_fail.record["ho"] == [CLIMATE_B], (
        r_hvac_stop_fail.calls, r_hvac_stop_fail.record,
    )
    assert len(r_hvac_stop_fail.logs) == 1 and CLIMATE_B in r_hvac_stop_fail.logs[0]["message"], r_hvac_stop_fail.logs

    # 33b. CLIMATE_A in ho comes back at on_mode -> hvac_fan_change resets to off_mode (with retry) and removes from ho
    r_ho_recov_on = await run(
        text,
        hvac_inputs(in_window=True),
        trig("hvac_fan_change", CLIMATE_A, frm="unavailable", to="heat", frm_attrs={}, to_attrs={"fan_mode": "on"}),
        states=base_states(
            run_state=r_hvac_stop_unav.record,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "auto")},
        ),
        drop=dropped(CLIMATE_A, 1),
    )
    assert sends(r_ho_recov_on, CLIMATE_A, "climate.set_fan_mode") == 2 and r_ho_recov_on.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_ho_recov_on.calls, r_ho_recov_on.final_attrs,
    )
    assert r_ho_recov_on.record["ho"] == [] and len(r_ho_recov_on.logbook) == 1 and CLIMATE_A in r_ho_recov_on.logbook[0]["message"], (
        r_ho_recov_on.record, r_ho_recov_on.logbook,
    )

    # 33c. CLIMATE_A in ho seen at non-on mode ("auto" or "circulate") -> leaves ho without commanding
    r_ho_recov_auto = await run(
        text,
        hvac_inputs(in_window=True),
        trig("hvac_fan_change", CLIMATE_A, frm="unavailable", to="heat", frm_attrs={}, to_attrs={"fan_mode": "auto"}),
        states=base_states(
            run_state=r_hvac_stop_unav.record,
            **{CLIMATE_A: climate_state("heat", "auto")},
        ),
    )
    assert sends(r_ho_recov_auto, CLIMATE_A) == 0 and r_ho_recov_auto.record["ho"] == [], (
        r_ho_recov_auto.calls, r_ho_recov_auto.record,
    )

    # 33d. ha_start resolves ho: resets on_mode, drops auto, keeps unavailable with warning
    rec_ho_ha = {"f": [], "o": [], "h": [], "ho": [CLIMATE_A, CLIMATE_B, CLIMATE_C], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}
    r_ho_ha = await run(
        text,
        hvac_cfg3,
        trig("ha_start"),
        states=base_states(
            run_state=rec_ho_ha,
            **{
                CLIMATE_A: climate_state("heat", "on"),
                CLIMATE_B: climate_state("heat", "auto"),
                CLIMATE_C: climate_state("unavailable"),
            },
        ),
    )
    assert sends(r_ho_ha, CLIMATE_A, "climate.set_fan_mode") == 1 and sends(r_ho_ha, CLIMATE_B) == 0 and sends(r_ho_ha, CLIMATE_C) == 0, (
        r_ho_ha.calls,
    )
    assert r_ho_ha.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_ho_ha.record["ho"] == [CLIMATE_C], (
        r_ho_ha.final_attrs, r_ho_ha.record,
    )
    assert len(r_ho_ha.logs) == 1 and CLIMATE_C in r_ho_ha.logs[0]["message"], r_ho_ha.logs
    ok("CV-H19/H23: pending reset ho handles unavailable at stop, recovery on_mode reset, non-on drop, and ha_start resolution")

    # 34. CV-H23: real HA triggers: temperature/hvac_mode/action updates do NOT fire hvac_fan_change; fan_mode & h run_end DO fire
    # Refresh `now_ts`: the run_end re-arm below needs its initial `u` in the
    # future, and the earlier cases burned ~100 s of wall-clock.
    now_ts = int(_real_now().timestamp())
    fired_hvac = await run_triggers(
        text,
        hvac_inputs(in_window=True),
        states=base_states(
            co2="900",
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1800, "a": now_ts - 1800, "u": now_ts + 100, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on", current_temperature=68, temperature=70)},
        ),
        steps=[
            # Temperature report only -> must NOT fire hvac_fan_change
            ("set", CLIMATE_A, "heat", {"fan_mode": "on", "current_temperature": 69, "temperature": 70}),
            ("sleep", 0.02),
            # HVAC mode / setpoint change while fan_mode stays "on" -> must NOT fire hvac_fan_change
            ("set", CLIMATE_A, "cool", {"fan_mode": "on", "current_temperature": 71, "temperature": 72}),
            ("sleep", 0.02),
            # fan_mode change -> DOES fire hvac_fan_change
            ("set", CLIMATE_A, "cool", {"fan_mode": "auto", "current_temperature": 71, "temperature": 72}),
            ("sleep", 0.02),
            # run_end template trigger fires when f=[] and h non-empty and u <= now()
            ("set", RUN_STATE, json.dumps({"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1900, "u": now_ts - 1, "n": 0}), {}),
            ("sleep", 0.02),
        ],
    )
    assert fired_hvac == [
        ("hvac_fan_change", CLIMATE_A, "fan_mode"),
        ("run_end", RUN_STATE, None),
    ], f"unexpected HVAC fired triggers: {fired_hvac}"

    # Trigger schema & attachment validation when BOTH fans and hvac_fans are empty
    fired_empty = await run_triggers(
        text,
        full_inputs(in_window=True, fans=[], hvac_fans=[]),
        states=base_states(co2="900"),
        steps=[("fire", "automation_reloaded", {}), ("sleep", 0.02)],
    )
    assert fired_empty == [("ha_start", None, None)], fired_empty
    ok("CV-H23: real HA triggers ignore temperature/hvac_mode updates, fire hvac_fan_change on fan_mode and run_end on h")

    # 35. CV-H23: mixed instance (fans + hvac_fans): start, partial external drop, extend, ha_start refresh, stop
    mix_cfg = full_inputs(in_window=True, fans=[FAN_A, FAN_B], hvac_fans=[CLIMATE_A, CLIMATE_B])
    r_mix_start = await run(
        text,
        mix_cfg,
        trig("co2_high", CO2),
        states=base_states(
            co2="1100",
            fan_a="off",
            fan_b="on",
            **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert r_mix_start.finals[FAN_A] == "on" and r_mix_start.final_attrs[CLIMATE_A]["fan_mode"] == "on", (
        r_mix_start.finals, r_mix_start.final_attrs,
    )
    assert sends(r_mix_start, FAN_B) == 0 and sends(r_mix_start, CLIMATE_B) == 0, r_mix_start.calls
    assert r_mix_start.record["f"] == [FAN_A] and r_mix_start.record["h"] == [CLIMATE_A], r_mix_start.record

    # Partial drop: FAN_A turns off externally while CLIMATE_A stays in h -> run stays active (n still 0, no Stopped logbook)
    r_mix_part = await run(
        text,
        mix_cfg,
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context(), to_ts=r_mix_start.record["a"] + 1.0),
        states=base_states(
            fan_a="off",
            fan_b="on",
            run_state=r_mix_start.record,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert r_mix_part.record["f"] == [] and r_mix_part.record["h"] == [CLIMATE_A] and r_mix_part.record["n"] == 0, r_mix_part.record
    assert r_mix_part.logbook == [], r_mix_part.logbook

    # Now CLIMATE_A also turns to auto externally -> last owned device dropped -> n set and Stopped logbook written
    r_mix_part2 = await run(
        text,
        mix_cfg,
        trig("hvac_fan_change", CLIMATE_A, frm="heat", to="heat", frm_attrs={"fan_mode": "on"}, to_attrs={"fan_mode": "auto"}),
        states=base_states(
            fan_a="off",
            fan_b="on",
            run_state=r_mix_part.record,
            **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert r_mix_part2.record["f"] == [] and r_mix_part2.record["h"] == [] and r_mix_part2.record["n"] >= now_ts + 1790, r_mix_part2.record
    assert len(r_mix_part2.logbook) == 1 and CLIMATE_A in r_mix_part2.logbook[0]["message"], r_mix_part2.logbook

    # Mixed ha_start mid-run refreshes `a` for f while preserving h and ho
    mix_mid_rec = {"f": [FAN_A], "o": [], "h": [CLIMATE_A], "ho": [CLIMATE_B], "r": "co2", "s": now_ts, "a": now_ts, "u": now_ts + 1800, "n": 0}
    r_mix_ha = await run(
        text,
        mix_cfg,
        trig("ha_start"),
        states=base_states(
            fan_a="on",
            run_state=mix_mid_rec,
            fan_ts=now_ts + 600,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("unavailable")},
        ),
        offset_s=600,
    )
    assert r_mix_ha.record["f"] == [FAN_A] and r_mix_ha.record["h"] == [CLIMATE_A] and r_mix_ha.record["ho"] == [CLIMATE_B], (
        r_mix_ha.record,
    )
    assert r_mix_ha.record["a"] >= now_ts + 600, r_mix_ha.record

    # Mixed stop turns off FAN_A and resets CLIMATE_A to auto
    r_mix_stop = await run(
        text,
        mix_cfg,
        trig("run_end"),
        states=base_states(
            fan_a="on",
            fan_b="on",
            run_state=r_mix_start.record,
            fan_ts=r_mix_start.record["s"],
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on")},
        ),
        offset_s=1805,
    )
    assert r_mix_stop.finals[FAN_A] == "off" and r_mix_stop.finals[FAN_B] == "on", r_mix_stop.finals
    assert r_mix_stop.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_mix_stop.final_attrs[CLIMATE_B]["fan_mode"] == "on", (
        r_mix_stop.final_attrs,
    )
    assert r_mix_stop.record["f"] == [] and r_mix_stop.record["h"] == [], r_mix_stop.record
    ok("CV-H23: mixed instance (fans + hvac_fans) start, partial drop, ha_start preserve, and stop")

    # 36. CV-H18 / CV-H23: both fans and hvac_fans empty -> no-op + one system_log warning
    empty_cfg = full_inputs(in_window=True, fans=[], hvac_fans=[])
    for empty_trig, is_man in (
        (trig("co2_high", CO2), False),
        (trig("schedule"), False),
        (trig("ha_start"), False),
        (None, True),
    ):
        r_empty = await run(
            text,
            empty_cfg,
            empty_trig,
            states=base_states(co2="1200"),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_empty.calls == [] and r_empty.logbook == [], (empty_trig, r_empty.calls, r_empty.logbook)
        assert len(r_empty.logs) == 1 and r_empty.logs[0]["level"] == "warning" and THIS in r_empty.logs[0]["message"], (
            empty_trig, r_empty.logs,
        )
    ok("CV-H18/H23: both fans and hvac_fans empty -> no-op and one warning across triggers & manual")

    # 37. CV-H19 / CV-H23: record length with h/ho and ID validation against hvac_fans
    # 37a. Over helper max on HVAC start -> starts nothing + warning
    hvac_over_states = base_states(
        co2="1100",
        **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "auto")},
    )
    hvac_over_states[RUN_STATE] = ("", {"max": 100}, None)
    r_hvac_over = await run(text, hvac_inputs(in_window=True), trig("co2_high", CO2), states=hvac_over_states)
    assert r_hvac_over.calls == [] and len(r_hvac_over.logs) == 1 and "100-char" in r_hvac_over.logs[0]["message"], (
        r_hvac_over.calls, r_hvac_over.logs,
    )

    # Pre-check includes pending-reset `ho`: h=[CLIMATE_A] fits max=145 (~123 chars),
    # but with ho=[CLIMATE_B, CLIMATE_C] (~185 chars) > 145 -> starts nothing and logs warning
    ho_limit_states = base_states(
        co2="1100",
        run_state={"f": [], "o": [], "h": [], "ho": [CLIMATE_B, CLIMATE_C], "r": "co2", "s": now_ts - 3600, "a": now_ts - 3600, "u": now_ts - 1800, "n": 0},
        **{
            CLIMATE_A: climate_state("heat", "auto"),
            CLIMATE_B: climate_state("unavailable"),
            CLIMATE_C: climate_state("unavailable"),
        },
    )
    ho_limit_states[RUN_STATE] = (ho_limit_states[RUN_STATE][0], {"max": 145}, None)
    r_ho_limit = await run(text, hvac_cfg3, trig("co2_high", CO2), states=ho_limit_states)
    assert r_ho_limit.calls == [] and r_ho_limit.final_attrs[CLIMATE_A]["fan_mode"] == "auto", r_ho_limit.calls
    assert len(r_ho_limit.logs) == 1 and "145-char" in r_ho_limit.logs[0]["message"], r_ho_limit.logs

    # 37b. Extend with hvac_fans where only CLIMATE_B fits (max=170) and CLIMATE_C is skipped with warning
    hvac_fit_states = base_states(
        co2="900",
        run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 300, "n": 0},
        **{
            CLIMATE_A: climate_state("heat", "on"),
            CLIMATE_B: climate_state("heat", "auto"),
            CLIMATE_C: climate_state("heat", "auto"),
        },
    )
    hvac_fit_states[RUN_STATE] = (hvac_fit_states[RUN_STATE][0], {"max": 170}, None)
    r_hvac_fit = await run(text, hvac_cfg3, trig("schedule"), states=hvac_fit_states)
    assert sends(r_hvac_fit, CLIMATE_B, "climate.set_fan_mode") == 1 and sends(r_hvac_fit, CLIMATE_C) == 0, r_hvac_fit.calls
    assert set(r_hvac_fit.record["h"]) == {CLIMATE_A, CLIMATE_B} and len(r_hvac_fit.logs) == 1 and CLIMATE_C in r_hvac_fit.logs[0]["message"], (
        r_hvac_fit.record, r_hvac_fit.logs,
    )

    # 37c. 2 x 50-char thermostats record length sanity check <= 255
    clim50_1 = "climate." + "a" * 42
    clim50_2 = "climate." + "b" * 42
    assert len(clim50_1) == 50 and len(clim50_2) == 50
    r_hvac_50 = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[clim50_1, clim50_2]),
        trig("co2_high", CO2),
        states=base_states(co2="1100", **{clim50_1: climate_state("heat", "auto"), clim50_2: climate_state("heat", "auto")}),
    )
    rec_hvac_50_raw = json.dumps(r_hvac_50.record, separators=(",", ":"))
    assert len(rec_hvac_50_raw) <= 255 and set(r_hvac_50.record["h"]) == {clim50_1, clim50_2}, (
        len(rec_hvac_50_raw), r_hvac_50.record,
    )
    print(f"50-char 2-thermostat record length: {len(rec_hvac_50_raw)} chars", flush=True)

    # 37d. Stale/foreign/malformed IDs in h and ho discarded with warning and never commanded
    bad_hvac_rec = {
        "f": [],
        "o": [],
        "h": [EXTRA_BOOL, 99, "climate.stale_removed_thermostat", CLIMATE_A],
        "ho": [OVERRIDE, None, CLIMATE_B],
        "r": "co2",
        "s": now_ts - 1805,
        "a": now_ts - 1805,
        "u": now_ts - 5,
        "n": 0,
    }
    r_hvac_bad_ids = await run(
        text,
        hvac_inputs(in_window=True),
        trig("run_end"),
        states=base_states(
            extra="on",
            override="on",
            run_state=bad_hvac_rec,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert sends(r_hvac_bad_ids, EXTRA_BOOL) == 0 and sends(r_hvac_bad_ids, OVERRIDE) == 0 and sends(r_hvac_bad_ids, "climate.stale_removed_thermostat") == 0, (
        r_hvac_bad_ids.calls,
    )
    assert r_hvac_bad_ids.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_hvac_bad_ids.final_attrs[CLIMATE_B]["fan_mode"] == "auto", (
        r_hvac_bad_ids.final_attrs,
    )
    assert r_hvac_bad_ids.record["h"] == [] and r_hvac_bad_ids.record["ho"] == [], r_hvac_bad_ids.record
    assert len(r_hvac_bad_ids.logs) == 1 and "h=" in r_hvac_bad_ids.logs[0]["message"] and "ho=" in r_hvac_bad_ids.logs[0]["message"], (
        r_hvac_bad_ids.logs,
    )
    ok("CV-H19/H23: record length pre-checks and CV-P15 ID validation work for h and ho")

    # 38. CV-H19 / CV-H23: ha_start / automation_reloaded for HVAC-only: mid-run (no `a` refresh) & expired (resets to off_mode)
    rec_hvac_live = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts, "a": now_ts, "u": now_ts + 1800, "n": 0}
    for rt_trig in (trig("ha_start"), {"platform": "event", "id": "ha_start", "event": {"event_type": "automation_reloaded"}}):
        r_hvac_live_ha = await run(
            text,
            hvac_inputs(in_window=True),
            rt_trig,
            states=base_states(run_state=rec_hvac_live, **{CLIMATE_A: climate_state("heat", "on", ts=now_ts + 600)}),
            offset_s=600,
        )
        assert r_hvac_live_ha.calls == [] and r_hvac_live_ha.record["h"] == [CLIMATE_A] and r_hvac_live_ha.logs == [], (
            r_hvac_live_ha.calls, r_hvac_live_ha.record, r_hvac_live_ha.logs,
        )

    # Subsequent run_end resets CLIMATE_A even though state was recreated > 120s after start (no last_changed guard on h)
    r_hvac_after_restart = await run(
        text,
        hvac_inputs(in_window=True),
        trig("run_end"),
        states=base_states(run_state=rec_hvac_live, **{CLIMATE_A: climate_state("heat", "on", ts=now_ts + 600)}),
        offset_s=1805,
    )
    assert sends(r_hvac_after_restart, CLIMATE_A, "climate.set_fan_mode") == 1 and r_hvac_after_restart.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_hvac_after_restart.calls, r_hvac_after_restart.final_attrs,
    )
    assert r_hvac_after_restart.record["h"] == [], r_hvac_after_restart.record

    # Expired HVAC run on ha_start -> resets CLIMATE_A to off_mode, clears h, sets n
    rec_hvac_exp = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_hvac_exp_ha = await run(
        text,
        hvac_inputs(in_window=True),
        trig("ha_start"),
        states=base_states(run_state=rec_hvac_exp, **{CLIMATE_A: climate_state("heat", "on", ts=now_ts)}),
    )
    assert sends(r_hvac_exp_ha, CLIMATE_A, "climate.set_fan_mode") == 1 and r_hvac_exp_ha.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_hvac_exp_ha.calls, r_hvac_exp_ha.final_attrs,
    )
    assert r_hvac_exp_ha.record["h"] == [] and r_hvac_exp_ha.record["n"] >= now_ts + 1790, r_hvac_exp_ha.record
    ok("CV-H19/H23: ha_start/reload mid-run skips a-refresh & keeps h, and expired run resets thermostat")

    # 39. CV-H19: queued HA Script regression: stop writes set_fan_mode(auto), hvac_fan_change queues behind stop, finds h=[] -> no-op
    async def test_queued_hvac_stop():
        bp_text = text.replace("verify_settle_s: 5", "verify_settle_s: 0.05")
        base_dt = _real_now(dt_util.UTC)
        sec_ts = int(base_dt.timestamp())
        _clock[0] = (base_dt, 0.0, time.monotonic())
        with tempfile.TemporaryDirectory(prefix="co2-hvac-q-") as config:
            hass = core.HomeAssistant(config)
            core._hass.hass = hass
            hass.config.time_zone = "UTC"
            loader.async_setup(hass)
            await trigger_helper.async_setup(hass)

            t0 = sec_ts - 1805
            init_rec = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": t0, "a": t0, "u": t0 + 1800, "n": 0}
            init_states = base_states(co2="750", run_state=init_rec, **{CLIMATE_A: climate_state("heat", "on", ts=t0)})
            for entity_id, entry in init_states.items():
                state, attrs, ctx = entry[:3]
                ts = entry[3] if len(entry) > 3 and entry[3] is not None else fake_now().timestamp()
                hass.states.async_set(entity_id, state, attrs, context=ctx, timestamp=ts)
            hass.states.async_set(THIS, "on", {"id": SLUG}, context=Context(id="hvac-q-init"), timestamp=fake_now().timestamp())
            await hass.async_block_till_done()

            valid = expand(bp_text, hvac_inputs(in_window=True))
            actions = await async_validate_actions_config(hass, valid["actions"])
            conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
            triggers = await async_validate_trigger_config(hass, valid["triggers"])
            trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
            cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, None, "co2-hvac-q")
            script = Script(hass, actions, "co2-hvac-q", "automation", script_mode=valid["mode"], max_runs=valid["max"])

            run_order = []
            queued_tasks = []

            async def dispatch(run_variables, context=None):
                trigger_ctx = Context(parent_id=context.id if context is not None else None)
                this_st = hass.states.get(THIS)
                vars_rendered = valid["variables"].async_render(hass, {**trigger_vars, "this": this_st, **run_variables})
                if not cond_fn(vars_rendered):
                    return None
                hass.states.async_set(THIS, "on", {"id": SLUG}, context=trigger_ctx, timestamp=fake_now().timestamp())
                script_mod.script_stack_cv.set([])
                t = vars_rendered.get("trigger", {})
                run_order.append(("queued", t.get("id"), t.get("entity_id")))
                res = await script.async_run(vars_rendered, trigger_ctx)
                run_order.append(("ran", t.get("id"), t.get("entity_id")))
                return res

            rig = Rig(hass, lambda *a: False)
            rig.register()

            async def on_ha_trigger(run_variables, context=None):
                t = run_variables.get("trigger", {})
                if t.get("id") == "hvac_fan_change":
                    queued_tasks.append(hass.async_create_task(dispatch(run_variables, context)))

            unsub = await async_initialize_triggers(
                hass, triggers, on_ha_trigger, "automation", "co2-hvac-q", lambda *a, **kw: None, variables=trigger_vars,
            )
            try:
                await dispatch({"trigger": trig("run_end")})
                if queued_tasks:
                    await asyncio.gather(*queued_tasks)
                await hass.async_block_till_done()

                assert ("queued", "hvac_fan_change", CLIMATE_A) in run_order, run_order
                assert run_order.index(("ran", "run_end", None)) < run_order.index(("ran", "hvac_fan_change", CLIMATE_A)), run_order
                assert sends(rig.res, RUN_STATE, "input_text.set_value") == 1, rig.res.calls
                rec_final = json.loads(hass.states.get(RUN_STATE).state)
                assert rec_final["h"] == [] and rec_final["ho"] == [], rec_final
            finally:
                if unsub:
                    unsub()
                _clock[0] = None
                await script.async_stop()
                await hass.async_stop()

    await test_queued_hvac_stop()
    ok("CV-H19: queued stop removes h before own hvac_fan_change runs (no extra drop write)")

    # 40. CV-W6 / CV-W11: 1.1.0 compatibility (`x` omitted when open_sensors is empty) and open_for / closed_for real HA triggers
    assert "x" not in r.record and "x" not in r_low.record and "x" not in r_hvac_start.record, (
        r.record, r_low.record, r_hvac_start.record,
    )
    fired_open_1 = await run_triggers(
        text,
        open_inputs(
            open_for={"seconds": 0.12},
            closed_for={"seconds": 0.12},
        ),
        states=base_states(**{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        steps=[
            # Short open (< open_for) then close -> no opened trigger, and no all_closed yet (< closed_for)
            ("set", WIN_A, "on", {}),
            ("sleep", 0.05),
            ("set", WIN_A, "off", {}),
            ("sleep", 0.05),
            # Re-open before closed_for completes, hold >= open_for -> fires opened
            ("set", WIN_A, "on", {}),
            ("sleep", 0.05),  # still < 0.12 s -> must NOT have fired yet
            ("sleep", 0.12),  # >= 0.12 s -> opened fires
            # Close WIN_A for < closed_for, then open WIN_B -> re-open during closed_for cancels all_closed
            ("set", WIN_A, "off", {}),
            ("sleep", 0.05),
            ("set", WIN_B, "on", {}),
            ("sleep", 0.16),  # fires opened for WIN_B, NO all_closed
            # Close WIN_B and leave both off >= closed_for -> fires all_closed
            ("set", WIN_B, "off", {}),
            ("sleep", 0.16),
        ],
    )
    assert fired_open_1 == [
        ("opened", WIN_A, None),
        ("opened", WIN_B, None),
        ("all_closed", WIN_B, None),
    ], f"unexpected open/closed triggers: {fired_open_1}"

    # 40b. Ensure opened does NOT fire before open_for elapses
    fired_too_short = await run_triggers(
        text,
        open_inputs(open_for={"seconds": 0.25}, closed_for={"seconds": 0.25}),
        states=base_states(**{WIN_A: ("off", {}, None)}),
        steps=[
            ("set", WIN_A, "on", {}),
            ("sleep", 0.08),
            ("set", WIN_A, "off", {}),
            ("sleep", 0.08),
        ],
    )
    assert fired_too_short == [], f"short open should not fire opened: {fired_too_short}"
    ok("CV-W6/W11: real HA open/closed triggers honor open_for, short open/close, re-open during closed_for, and all_closed; x omitted when open_sensors empty")

    # 41. CV-W7 / CV-W8 / CV-W10: open start (no co2_sensor), ignores window & cooldown, all_closed stop, logbook names open sensors
    now_ts = int(_real_now().timestamp())
    cd_open_rec = {"f": [], "o": [], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 900, "x": 0}
    r_open_start = await run(
        text,
        open_inputs(in_window=False),
        trig("opened", WIN_A),
        states=base_states(
            fan_a="off",
            fan_b="on",  # already on -> must NOT be owned
            run_state=cd_open_rec,
            **{WIN_A: ("on", {}, None, now_ts - 130)},
        ),
    )
    assert sends(r_open_start, FAN_A, "homeassistant.turn_on") == 1 and sends(r_open_start, FAN_B) == 0, r_open_start.calls
    assert r_open_start.finals[FAN_A] == "on" and r_open_start.finals[FAN_B] == "on", r_open_start.finals
    assert r_open_start.record["f"] == [FAN_A] and r_open_start.record["r"] == "open" and r_open_start.record["x"] == 0, r_open_start.record
    assert r_open_start.record["u"] == r_open_start.record["s"] + 7200, r_open_start.record
    assert r_open_start.logs == [], r_open_start.logs
    assert len(r_open_start.logbook) == 1 and f"open: {WIN_A}" in r_open_start.logbook[0]["message"], r_open_start.logbook
    assert "unknown" not in r_open_start.logbook[0]["message"], r_open_start.logbook

    # Second `opened` while `r == "open"` is already active must NOT extend `u`
    r_open_second = await run(
        text,
        open_inputs(in_window=False),
        trig("opened", WIN_B),
        states=base_states(
            fan_a="on",
            fan_b="off",
            run_state=r_open_start.record,
            **{WIN_A: ("on", {}, None, now_ts - 300), WIN_B: ("on", {}, None, now_ts - 125)},
        ),
        offset_s=300,
    )
    assert r_open_second.calls == [] and r_open_second.record["u"] == r_open_start.record["u"], (
        r_open_second.calls, r_open_second.record,
    )

    # Stale queued `all_closed` when WIN_A is currently "on" must NOT stop the run
    r_stale_closed = await run(
        text,
        open_inputs(in_window=False),
        trig("all_closed"),
        states=base_states(fan_a="on", run_state=r_open_start.record, **{WIN_A: ("on", {}, None)}),
    )
    assert r_stale_closed.calls == [] and r_stale_closed.finals[FAN_A] == "on", r_stale_closed.calls

    # Normal `all_closed` stop turns off owned FAN_A, leaves already-on FAN_B alone, clears x, logs reason
    r_open_stop = await run(
        text,
        open_inputs(in_window=False),
        trig("all_closed"),
        states=base_states(
            fan_a="on",
            fan_b="on",
            run_state=r_open_start.record,
            fan_ts=r_open_start.record["s"],
            **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)},
        ),
        offset_s=600,
    )
    assert sends(r_open_stop, FAN_A, "homeassistant.turn_off") == 1 and sends(r_open_stop, FAN_B) == 0, r_open_stop.calls
    assert r_open_stop.finals[FAN_A] == "off" and r_open_stop.finals[FAN_B] == "on", r_open_stop.finals
    assert r_open_stop.record["f"] == [] and r_open_stop.record["x"] == 0, r_open_stop.record
    assert len(r_open_stop.logbook) == 1 and "all_closed" in r_open_stop.logbook[0]["message"], r_open_stop.logbook
    ok("CV-W7/W8/W10/W11: open start ignores window & cooldown, respects already-on fans, logs open sensor(s), all_closed stops cleanly")

    # 42. CV-W8 / CV-W11: open run is NOT stopped by co2_low or window_end
    open_co2_cfg = open_inputs(in_window=False, with_co2_sensor=True, co2_enabled=True)
    rec_open_live = {"f": [FAN_A], "o": [], "r": "open", "s": now_ts - 900, "a": now_ts - 900, "u": now_ts + 6300, "n": 0, "x": 0}
    r_open_co2low = await run(
        text,
        open_co2_cfg,
        trig("co2_low", CO2),
        states=base_states(co2="600", fan_a="on", run_state=rec_open_live, **{WIN_A: ("on", {}, None)}),
    )
    assert r_open_co2low.calls == [] and r_open_co2low.finals[FAN_A] == "on", r_open_co2low.calls

    r_open_wend = await run(
        text,
        open_co2_cfg,
        trig("window_end"),
        states=base_states(co2="900", fan_a="on", run_state=rec_open_live, **{WIN_A: ("on", {}, None)}),
    )
    assert r_open_wend.calls == [] and r_open_wend.finals[FAN_A] == "on", r_open_wend.calls
    ok("CV-W8/W11: open run is not stopped by co2_low or window_end")

    # 43. CV-W9 / CV-W11: max run stops + sets spent x=1 when sensor still on; blocks re-start across restarts/reconciles; cleared by any all_closed
    rec_open_due = {"f": [FAN_A], "o": [], "r": "open", "s": now_ts - 7205, "a": now_ts - 7205, "u": now_ts - 5, "n": 0, "x": 0}
    r_open_max = await run(
        text,
        open_inputs(),
        trig("run_end"),
        states=base_states(fan_a="on", run_state=rec_open_due, fan_ts=rec_open_due["s"], **{WIN_A: ("on", {}, None)}),
    )
    assert r_open_max.finals[FAN_A] == "off" and r_open_max.record["f"] == [] and r_open_max.record["x"] == 1, (
        r_open_max.finals, r_open_max.record,
    )
    assert "run_end" in r_open_max.logbook[0]["message"], r_open_max.logbook

    # While spent (x=1), opened / ha_start / override_off / blocker_released / manual do NOT start
    for sp_trig, is_man in (
        (trig("opened", WIN_B), False),
        (trig("ha_start"), False),
        (trig("override_off", OVERRIDE, frm="on", to="off"), False),
        (trig("blocker_released", BLOCKER_A, frm="on", to="off"), False),
        (None, True),
    ):
        r_spent_blk = await run(
            text,
            open_inputs(),
            sp_trig,
            states=base_states(
                run_state=r_open_max.record,
                **{WIN_A: ("on", {}, None, now_ts - 7200), WIN_B: ("on", {}, None, now_ts - 200)},
            ),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_spent_blk.calls == [] and r_spent_blk.finals[FAN_A] == "off" and r_spent_blk.record["x"] == 1, (
            sp_trig, r_spent_blk.calls, r_spent_blk.record,
        )

    # CV-W17: ha_start when all open sensors are currently not "on" (even < closed_for) clears x=0 immediately
    r_spent_short_off = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(
            run_state=r_open_max.record,
            **{WIN_A: ("off", {}, None, now_ts - 60), WIN_B: ("off", {}, None, now_ts - 60)},
        ),
    )
    assert sends(r_spent_short_off, FAN_A) == 0 and r_spent_short_off.record["x"] == 0, (
        r_spent_short_off.calls, r_spent_short_off.record,
    )

    # all_closed while idle clears x=0 -> then re-open starts
    r_spent_clear = await run(
        text,
        open_inputs(),
        trig("all_closed"),
        states=base_states(run_state=r_open_max.record, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert sends(r_spent_clear, FAN_A) == 0 and r_spent_clear.record["x"] == 0, (
        r_spent_clear.calls, r_spent_clear.record,
    )
    r_reopen = await run(
        text,
        open_inputs(),
        trig("opened", WIN_A),
        states=base_states(run_state=r_spent_clear.record, **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_reopen.finals[FAN_A] == "on" and r_reopen.record["r"] == "open" and r_reopen.record["x"] == 0, (
        r_reopen.finals, r_reopen.record,
    )

    # all_closed during an active CO2 run clears x=0 WITHOUT stopping the CO2 run
    co2_while_spent = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 200, "a": now_ts - 200, "u": now_ts + 1600, "n": 0, "x": 1}
    r_clear_during_co2 = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        trig("all_closed"),
        states=base_states(co2="1100", fan_a="on", run_state=co2_while_spent, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert sends(r_clear_during_co2, FAN_A) == 0 and r_clear_during_co2.finals[FAN_A] == "on", r_clear_during_co2.calls
    assert r_clear_during_co2.record["f"] == [FAN_A] and r_clear_during_co2.record["r"] == "co2" and r_clear_during_co2.record["x"] == 0, (
        r_clear_during_co2.record,
    )

    # run_end when all sensors are already off does NOT set x=1
    r_end_closed = await run(
        text,
        open_inputs(),
        trig("run_end"),
        states=base_states(fan_a="on", run_state=rec_open_due, fan_ts=rec_open_due["s"], **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert r_end_closed.finals[FAN_A] == "off" and r_end_closed.record["x"] == 0, r_end_closed.record
    ok("CV-W9/W11: max run sets x=1 when open, blocks restarts across ha_start/reconciles, cleared by any all_closed (idle or during co2)")

    # 44. CV-W7 / CV-W11: override/blocker block open start, never block stop; reconcile on override_off, blocker_released, ha_start, reload, manual
    now_ts = int(_real_now().timestamp())
    r_ov_open_blk = await run(
        text,
        open_inputs(),
        trig("opened", WIN_A),
        states=base_states(override="on", **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_ov_open_blk.cond_passed is False and r_ov_open_blk.calls == [], (r_ov_open_blk.cond_passed, r_ov_open_blk.calls)

    # Override ON does NOT block all_closed stop
    r_ov_all_closed = await run(
        text,
        open_inputs(),
        trig("all_closed"),
        states=base_states(
            fan_a="on",
            override="on",
            run_state=rec_open_live,
            fan_ts=rec_open_live["s"],
            **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)},
        ),
    )
    assert r_ov_all_closed.cond_passed is True and r_ov_all_closed.finals[FAN_A] == "off", r_ov_all_closed.finals

    # Blocker partial clear blocked; last blocker clear reconciles when open >= open_for (and NOT when < open_for)
    r_blk_open_part = await run(
        text,
        open_inputs(),
        trig("blocker_released", BLOCKER_A, frm="on", to="off"),
        states=base_states(blocker_a="off", blocker_b="on", **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_blk_open_part.cond_passed is False and r_blk_open_part.calls == [], r_blk_open_part.calls

    r_blk_open_short = await run(
        text,
        open_inputs(),
        trig("blocker_released", BLOCKER_B, frm="on", to="off"),
        states=base_states(blocker_a="off", blocker_b="off", **{WIN_A: ("on", {}, None, now_ts - 60)}),
    )
    assert r_blk_open_short.calls == [] and r_blk_open_short.finals[FAN_A] == "off", r_blk_open_short.calls

    r_blk_open_ok = await run(
        text,
        open_inputs(),
        trig("blocker_released", BLOCKER_B, frm="on", to="off"),
        states=base_states(blocker_a="off", blocker_b="off", **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_blk_open_ok.finals[FAN_A] == "on" and r_blk_open_ok.record["r"] == "open", r_blk_open_ok.record

    r_ov_open_off = await run(
        text,
        open_inputs(),
        trig("override_off", OVERRIDE, frm="on", to="off"),
        states=base_states(override="off", **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_ov_open_off.finals[FAN_A] == "on" and r_ov_open_off.record["r"] == "open", r_ov_open_off.record

    # ha_start / automation_reloaded / manual: >= open_for starts, < open_for does not
    for rec_trig, is_man in (
        (trig("ha_start"), False),
        ({"platform": "event", "id": "ha_start", "event": {"event_type": "automation_reloaded"}}, False),
        (None, True),
    ):
        r_rec_short = await run(
            text,
            open_inputs(),
            rec_trig,
            states=base_states(**{WIN_A: ("on", {}, None, now_ts - 60)}),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_rec_short.calls == [], (rec_trig, r_rec_short.calls)

        r_rec_ok = await run(
            text,
            open_inputs(),
            rec_trig,
            states=base_states(**{WIN_A: ("on", {}, None, now_ts - 130)}),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_rec_ok.finals[FAN_A] == "on" and r_rec_ok.record["r"] == "open", (rec_trig, r_rec_ok.record)

    # ha_start mid-run preserves r="open", refreshes `a`, and ha_start when all open sensors are closed stops as all_closed
    r_ha_open_mid = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(fan_a="on", run_state=rec_open_live, fan_ts=now_ts, **{WIN_A: ("on", {}, None, now_ts - 900)}),
    )
    assert sends(r_ha_open_mid, FAN_A) == 0 and r_ha_open_mid.record["r"] == "open" and r_ha_open_mid.record["a"] >= now_ts, (
        r_ha_open_mid.calls, r_ha_open_mid.record,
    )
    r_ha_open_closed = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(
            fan_a="on",
            run_state=rec_open_live,
            fan_ts=rec_open_live["s"],
            **{WIN_A: ("off", {}, None, now_ts - 350), WIN_B: ("off", {}, None, now_ts - 350)},
        ),
    )
    assert r_ha_open_closed.finals[FAN_A] == "off" and r_ha_open_closed.record["f"] == [] and r_ha_open_closed.record["x"] == 0, (
        r_ha_open_closed.finals, r_ha_open_closed.record,
    )
    assert "all_closed" in r_ha_open_closed.logbook[0]["message"], r_ha_open_closed.logbook
    ok("CV-W7/W11: override/blocker gating and reconciles on override_off, blocker_released, ha_start, reload, and manual")

    # 45. CV-W7 / CV-W11: extend active co2/sched run by open start (`u = max(u, now + open_max_run)`, reason -> open, adds fans)
    co2_short_for_open = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 1200, "n": 0, "x": 0}
    r_open_ext = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        trig("opened", WIN_A),
        states=base_states(
            co2="950",
            fan_a="on",
            fan_b="off",
            run_state=co2_short_for_open,
            fan_ts=co2_short_for_open["s"],
            **{WIN_A: ("on", {}, None, now_ts - 130)},
        ),
    )
    assert sends(r_open_ext, FAN_A) == 0 and sends(r_open_ext, FAN_B, "homeassistant.turn_on") == 1, r_open_ext.calls
    assert r_open_ext.record["r"] == "open" and set(r_open_ext.record["f"]) == {FAN_A, FAN_B}, r_open_ext.record
    assert r_open_ext.record["u"] >= now_ts + 7190 and r_open_ext.record["s"] == co2_short_for_open["s"], r_open_ext.record
    assert f"Extended (open: {WIN_A}" in r_open_ext.logbook[0]["message"], r_open_ext.logbook

    # Extend active sched run (with longer sched u > open_max_run) preserves max(u, now + open_max_run) and switches r -> open
    sched_long_rec = {"f": [FAN_A], "o": [], "r": "sched", "s": now_ts - 300, "a": now_ts - 300, "u": now_ts + 9000, "n": 0, "x": 0}
    r_open_ext_sched = await run(
        text,
        open_inputs(in_window=False),
        trig("opened", WIN_A),
        states=base_states(fan_a="on", fan_b="on", run_state=sched_long_rec, **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_open_ext_sched.record["r"] == "open" and r_open_ext_sched.record["u"] == sched_long_rec["u"], r_open_ext_sched.record
    ok("CV-W7/W11: open start extends active co2/sched run, switches reason to open, preserves max u, and adds eligible fans")

    # 46. CV-W6 / CV-W11: co2_sensor empty + co2_enabled warning path (warns once per trigger, skips CO2, still runs open/sched)
    no_sensor_co2_on_cfg = full_inputs(in_window=True, open_sensors=[WIN_A])
    no_sensor_co2_on_cfg.pop("co2_sensor", None)
    for w_trig, is_man in (
        (trig("window_start"), False),
        (trig("ha_start"), False),
        (None, True),
    ):
        r_nosens = await run(
            text,
            no_sensor_co2_on_cfg,
            w_trig,
            states=base_states(**{WIN_A: ("off", {}, None)}),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert sends(r_nosens, FAN_A) == 0 and len(r_nosens.logs) == 1 and r_nosens.logs[0]["level"] == "warning", (
            w_trig, r_nosens.calls, r_nosens.logs,
        )
        assert "co2_sensor" in r_nosens.logs[0]["message"], r_nosens.logs

    # With co2_enabled=True and no co2_sensor, `opened` still starts open ventilation while logging 1 warning
    r_nosens_open = await run(
        text,
        no_sensor_co2_on_cfg,
        trig("opened", WIN_A),
        states=base_states(**{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_nosens_open.finals[FAN_A] == "on" and r_nosens_open.record["r"] == "open" and len(r_nosens_open.logs) == 1, (
        r_nosens_open.finals, r_nosens_open.record, r_nosens_open.logs,
    )

    # Real triggers with co2_sensor omitted and co2_enabled=False validate and fire cleanly with zero warnings
    fired_nosens = await run_triggers(
        text,
        open_inputs(open_for={"seconds": 0.08}, closed_for={"seconds": 0.08}),
        states=base_states(**{WIN_A: ("off", {}, None)}),
        steps=[("set", WIN_A, "on", {}), ("sleep", 0.12), ("set", WIN_A, "off", {}), ("sleep", 0.12)],
    )
    assert fired_nosens == [("opened", WIN_A, None), ("all_closed", WIN_A, None)], fired_nosens
    ok("CV-W6/W11: empty co2_sensor with co2_enabled logs one warning per trigger and skips CO2 while open/sched still work")

    # 47. CV-W8 / CV-W11: unavailable/unknown open sensors cannot start, do not block all_closed, and do not set x
    for bad_win in ("unavailable", "unknown"):
        r_win_bad_open = await run(
            text,
            open_inputs(),
            trig("opened", WIN_A),
            states=base_states(**{WIN_A: (bad_win, {}, None), WIN_B: ("off", {}, None)}),
        )
        assert r_win_bad_open.calls == [] and r_win_bad_open.finals[FAN_A] == "off", (bad_win, r_win_bad_open.calls)

        r_win_bad_ha = await run(
            text,
            open_inputs(),
            trig("ha_start"),
            states=base_states(**{WIN_A: (bad_win, {}, None, now_ts - 500), WIN_B: ("off", {}, None)}),
        )
        assert r_win_bad_ha.calls == [], (bad_win, r_win_bad_ha.calls)

        r_win_bad_close = await run(
            text,
            open_inputs(),
            trig("all_closed"),
            states=base_states(
                fan_a="on",
                run_state=rec_open_live,
                fan_ts=rec_open_live["s"],
                **{WIN_A: (bad_win, {}, None), WIN_B: ("off", {}, None)},
            ),
        )
        assert r_win_bad_close.finals[FAN_A] == "off" and r_win_bad_close.record["x"] == 0, (
            bad_win, r_win_bad_close.finals, r_win_bad_close.record,
        )

    r_win_unav_end = await run(
        text,
        open_inputs(),
        trig("run_end"),
        states=base_states(
            fan_a="on",
            run_state=rec_open_due,
            fan_ts=rec_open_due["s"],
            **{WIN_A: ("unavailable", {}, None), WIN_B: ("unknown", {}, None)},
        ),
    )
    assert r_win_unav_end.finals[FAN_A] == "off" and r_win_unav_end.record["x"] == 0, r_win_unav_end.record

    fired_unav_close = await run_triggers(
        text,
        open_inputs(open_for={"seconds": 0.08}, closed_for={"seconds": 0.08}),
        states=base_states(**{WIN_A: ("on", {}, None), WIN_B: ("unavailable", {}, None)}),
        steps=[("set", WIN_A, "off", {}), ("sleep", 0.12)],
    )
    assert fired_unav_close == [("all_closed", WIN_A, None)], fired_unav_close
    ok("CV-W8/W11: unavailable/unknown open sensors cannot start, do not block all_closed, and do not set x")

    # 48. CV-W9 / CV-W11: record length with `x` (start & extend pre-check, plus 50-char 2-fan record with x)
    # Without open_sensors, [FAN_A, FAN_B] record fits max=115 (~112 chars); adding "x":0 makes ~118 chars > 115 -> blocked!
    x_tight_cfg = open_inputs()
    no_x_states = base_states(co2="1100", fan_a="off", fan_b="off")
    no_x_states[RUN_STATE] = ("", {"max": 115}, None)
    r_no_x_fit = await run(text, full_inputs(in_window=True), trig("co2_high", CO2), states=no_x_states)
    assert set(r_no_x_fit.record["f"]) == {FAN_A, FAN_B} and "x" not in r_no_x_fit.record, r_no_x_fit.record

    x_tight_states = base_states(fan_a="off", fan_b="off", **{WIN_A: ("on", {}, None, now_ts - 130)})
    x_tight_states[RUN_STATE] = ("", {"max": 115}, None)
    r_x_over = await run(text, x_tight_cfg, trig("opened", WIN_A), states=x_tight_states)
    assert r_x_over.calls == [] and len(r_x_over.logs) == 1 and "115-char" in r_x_over.logs[0]["message"], (
        r_x_over.calls, r_x_over.logs,
    )

    # Extend pre-check also counts `x`: FAN_A fits, FAN_B skipped because adding FAN_B + `"x":0` exceeds max=120
    ext_x_states = base_states(
        fan_a="on",
        fan_b="off",
        run_state={"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 300, "n": 0, "x": 0},
        **{WIN_A: ("on", {}, None, now_ts - 130)},
    )
    ext_x_states[RUN_STATE] = (ext_x_states[RUN_STATE][0], {"max": 120}, None)
    r_x_ext_fit = await run(text, open_inputs(), trig("opened", WIN_A), states=ext_x_states)
    assert sends(r_x_ext_fit, FAN_B) == 0 and r_x_ext_fit.record["f"] == [FAN_A] and r_x_ext_fit.record["r"] == "open", (
        r_x_ext_fit.calls, r_x_ext_fit.record,
    )
    assert len(r_x_ext_fit.logs) == 1 and FAN_B in r_x_ext_fit.logs[0]["message"], r_x_ext_fit.logs

    # 2 x 50-char exhaust fans with x=0 fits <= 255
    r_50_x = await run(
        text,
        open_inputs(fans=[fan50_1, fan50_2]),
        trig("opened", WIN_A),
        states=base_states(**{fan50_1: ("off", {}, None), fan50_2: ("off", {}, None), WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    rec50_x_raw = json.dumps(r_50_x.record, separators=(",", ":"))
    assert len(rec50_x_raw) <= 255 and r_50_x.record["x"] == 0, (len(rec50_x_raw), r_50_x.record)
    print(f"50-char 2-fan open record length (with x): {len(rec50_x_raw)} chars", flush=True)
    ok("CV-W9/W11: record length pre-check counts x on start & extend; 2x50-char open record fits <= 255")

    # 49. CV-W15: CO2 floor start gate (below floor blocked, == and > floor start, real triggers, co2_floor_low stop without x, co2_floor_high restart)
    now_ts = int(_real_now().timestamp())
    floor_cfg = open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_for={"seconds": 0.12})
    for fl_trig, is_man in (
        (trig("opened", WIN_A), False),
        (trig("ha_start"), False),
        (trig("override_off", OVERRIDE, frm="on", to="off"), False),
        (trig("blocker_released", BLOCKER_A, frm="on", to="off"), False),
        (None, True),
    ):
        r_below_fl = await run(
            text,
            floor_cfg,
            fl_trig,
            states=base_states(co2="450", **{WIN_A: ("on", {}, None, now_ts - 130)}),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_below_fl.calls == [] and r_below_fl.finals[FAN_A] == "off", (fl_trig, r_below_fl.calls)

    # Boundary == 500 and > 500 start
    for ok_ppm in ("500", "550"):
        r_above_fl = await run(
            text,
            floor_cfg,
            trig("opened", WIN_A),
            states=base_states(co2=ok_ppm, **{WIN_A: ("on", {}, None, now_ts - 130)}),
        )
        assert r_above_fl.finals[FAN_A] == "on" and r_above_fl.record["r"] == "open", (ok_ppm, r_above_fl.record)

    # co2_floor_low stops an open run with window still open and does NOT set spent x=1
    r_fl_low = await run(
        text,
        floor_cfg,
        trig("co2_floor_low", CO2),
        states=base_states(
            co2="450",
            fan_a="on",
            run_state=rec_open_live,
            fan_ts=rec_open_live["s"],
            **{WIN_A: ("on", {}, None, now_ts - 900)},
        ),
    )
    assert r_fl_low.finals[FAN_A] == "off" and r_fl_low.record["f"] == [] and r_fl_low.record["x"] == 0, (
        r_fl_low.finals, r_fl_low.record,
    )
    assert "co2_floor_low" in r_fl_low.logbook[0]["message"], r_fl_low.logbook

    # co2_floor_high restarts when idle, x=0, WIN_A >= open_for, co2 >= floor
    r_fl_high = await run(
        text,
        floor_cfg,
        trig("co2_floor_high", CO2),
        states=base_states(co2="500", run_state=r_fl_low.record, **{WIN_A: ("on", {}, None, now_ts - 1000)}),
    )
    assert r_fl_high.finals[FAN_A] == "on" and r_fl_high.record["r"] == "open", (r_fl_high.finals, r_fl_high.record)

    # co2_floor_high must NOT start if WIN_A < open_for, if x == 1, or if a run is already active
    r_fl_high_short = await run(
        text,
        floor_cfg,
        trig("co2_floor_high", CO2),
        states=base_states(co2="550", **{WIN_A: ("on", {}, None, now_ts - 60)}),
    )
    assert r_fl_high_short.calls == [], r_fl_high_short.calls

    r_fl_high_spent = await run(
        text,
        floor_cfg,
        trig("co2_floor_high", CO2),
        states=base_states(co2="550", run_state=r_open_max.record, **{WIN_A: ("on", {}, None, now_ts - 7200)}),
    )
    assert r_fl_high_spent.calls == [], r_fl_high_spent.calls

    r_fl_high_act = await run(
        text,
        floor_cfg,
        trig("co2_floor_high", CO2),
        states=base_states(co2="1050", fan_a="on", run_state=co2_short_for_open, **{WIN_A: ("on", {}, None, now_ts - 200)}),
    )
    assert r_fl_high_act.calls == [] and r_fl_high_act.record["r"] == "co2", (r_fl_high_act.calls, r_fl_high_act.record)

    # Real HA triggers for co2_floor_low and co2_floor_high (incl. 450 -> 500 -> 520 step inside hold)
    fired_floor = await run_triggers(
        text,
        floor_cfg,
        states=base_states(co2="550", **{WIN_A: ("on", {}, None)}),
        steps=[
            ("set", CO2, "450", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.16),
            ("set", CO2, "500", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.05),
            ("set", CO2, "520", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.12),
        ],
    )
    assert fired_floor == [("co2_floor_low", CO2, None), ("co2_floor_high", CO2, None)], f"unexpected floor triggers: {fired_floor}"
    ok("CV-W15: CO2 floor gates start, co2_floor_low stops open without spent, co2_floor_high restarts with real HA hysteresis")

    # 50. CV-W15: floor ignores co2/sched runs; floor 0 disabled; floor without sensor warns & ignores; unavailable co2 fails open
    rec_co2_with_open = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 300, "a": now_ts - 300, "u": now_ts + 1500, "n": 0, "x": 0}
    r_fl_ignores_co2 = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True, open_co2_floor=500),
        trig("co2_floor_low", CO2),
        states=base_states(co2="400", fan_a="on", run_state=rec_co2_with_open, **{WIN_A: ("on", {}, None)}),
    )
    assert r_fl_ignores_co2.calls == [] and r_fl_ignores_co2.finals[FAN_A] == "on", r_fl_ignores_co2.calls

    # Floor 0 disabled: CO2 at 350 still starts, and co2_floor triggers stay disabled
    r_fl_zero = await run(
        text,
        open_inputs(with_co2_sensor=True, open_co2_floor=0, open_co2_floor_for={"seconds": 0.08}),
        trig("opened", WIN_A),
        states=base_states(co2="350", **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_fl_zero.finals[FAN_A] == "on" and r_fl_zero.record["r"] == "open", r_fl_zero.record
    fired_fl_zero = await run_triggers(
        text,
        open_inputs(with_co2_sensor=True, open_co2_floor=0, open_co2_floor_for={"seconds": 0.08}),
        states=base_states(co2="550", **{WIN_A: ("on", {}, None)}),
        steps=[
            ("set", CO2, "400", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.12),
            ("set", CO2, "600", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.12),
        ],
    )
    assert fired_fl_zero == [], fired_fl_zero

    # Floor > 0 without co2_sensor -> logs 1 warning per trigger, ignores floor (open starts)
    floor_no_sensor_cfg = open_inputs(open_co2_floor=500)
    r_fl_nosens = await run(
        text,
        floor_no_sensor_cfg,
        trig("opened", WIN_A),
        states=base_states(**{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_fl_nosens.finals[FAN_A] == "on" and r_fl_nosens.record["r"] == "open", r_fl_nosens.record
    assert len(r_fl_nosens.logs) == 1 and "open_co2_floor" in r_fl_nosens.logs[0]["message"], r_fl_nosens.logs

    # Both co2_enabled=True AND open_co2_floor > 0 with no co2_sensor -> 1 combined warning, open still starts
    both_nosens_cfg = open_inputs(co2_enabled=True, open_co2_floor=500)
    r_both_nosens = await run(
        text,
        both_nosens_cfg,
        trig("opened", WIN_A),
        states=base_states(**{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_both_nosens.finals[FAN_A] == "on" and len(r_both_nosens.logs) == 1, (r_both_nosens.finals, r_both_nosens.logs)

    # Unavailable / unknown co2_sensor fails open on start (and does NOT stop on co2_floor_low)
    for bad_co2 in ("unavailable", "unknown"):
        r_fl_failopen = await run(
            text,
            floor_cfg,
            trig("opened", WIN_A),
            states=base_states(co2=bad_co2, **{WIN_A: ("on", {}, None, now_ts - 130)}),
        )
        assert r_fl_failopen.finals[FAN_A] == "on" and r_fl_failopen.record["r"] == "open" and r_fl_failopen.logs == [], (
            bad_co2, r_fl_failopen.finals, r_fl_failopen.logs,
        )
        r_fl_unav_stop = await run(
            text,
            floor_cfg,
            trig("co2_floor_low", CO2),
            states=base_states(co2=bad_co2, fan_a="on", run_state=rec_open_live, **{WIN_A: ("on", {}, None)}),
        )
        assert r_fl_unav_stop.calls == [] and r_fl_unav_stop.finals[FAN_A] == "on", (bad_co2, r_fl_unav_stop.calls)
    ok("CV-W15: floor ignores co2 runs, floor 0 disables, missing co2_sensor warns & ignores, unavailable co2_sensor fails open")

    # 51. CV-W7 / CV-W9: open-sensor flow with HVAC fans & fan_change preserving x
    hvac_open_cfg = open_inputs(fans=[], hvac_fans=[CLIMATE_A, CLIMATE_B])
    r_hvac_open = await run(
        text,
        hvac_open_cfg,
        trig("opened", WIN_A),
        states=base_states(**{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "on"), WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_hvac_open.record["h"] == [CLIMATE_A] and r_hvac_open.record["r"] == "open" and r_hvac_open.record["x"] == 0, r_hvac_open.record

    r_hvac_open_end = await run(
        text,
        hvac_open_cfg,
        trig("run_end"),
        states=base_states(
            run_state={**r_hvac_open.record, "u": now_ts - 5},
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on"), WIN_A: ("on", {}, None)},
        ),
    )
    assert r_hvac_open_end.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_hvac_open_end.record["x"] == 1, r_hvac_open_end.record

    # fan_change drop during an active run preserves x
    rec_fc_x = {"f": [FAN_A, FAN_B], "o": [], "r": "co2", "s": now_ts - 100, "a": now_ts - 100, "u": now_ts + 1700, "n": 0, "x": 1}
    r_fc_keep_x = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        trig("fan_change", FAN_A, frm="on", to="off", to_ctx=Context()),
        states=base_states(fan_a="off", fan_b="on", run_state=rec_fc_x, **{WIN_A: ("on", {}, None)}),
        this_ctx=Context(id="open-fc-ctx"),
    )
    assert r_fc_keep_x.record["f"] == [FAN_B] and r_fc_keep_x.record["x"] == 1, r_fc_keep_x.record
    ok("CV-W7/W9: open-sensor runs work with hvac_fans and fan_change preserves x")

    # 52. CV-W17: restart / reload / manual reconcile when all open sensors are not "on" vs any sensor "on"
    now_ts = int(_real_now().timestamp())

    async def run_e2e_open(bp_inputs, init_states, scenario_fn):
        bp_text = text.replace("verify_settle_s: 5", "verify_settle_s: 0.05")
        base_dt = _real_now(dt_util.UTC)
        _clock[0] = (base_dt, 0.0, time.monotonic())
        with tempfile.TemporaryDirectory(prefix="co2-w17-") as config:
            hass = core.HomeAssistant(config)
            core._hass.hass = hass
            hass.config.time_zone = "UTC"
            loader.async_setup(hass)
            await trigger_helper.async_setup(hass)
            boot_ts = fake_now().timestamp()
            for entity_id, entry in init_states.items():
                state, attrs, ctx = entry[:3]
                ts = entry[3] if len(entry) > 3 and entry[3] is not None else boot_ts
                hass.states.async_set(entity_id, state, attrs, context=ctx, timestamp=ts)
            hass.states.async_set(THIS, "on", {"id": SLUG}, context=Context(id="w17-init"), timestamp=boot_ts)
            await hass.async_block_till_done()

            valid = expand(bp_text, bp_inputs)
            actions = await async_validate_actions_config(hass, valid["actions"])
            conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
            triggers = await async_validate_trigger_config(hass, valid["triggers"])
            trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
            cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, None, "co2-w17")
            script = Script(hass, actions, "co2-w17", "automation", script_mode=valid["mode"], max_runs=valid["max"])

            rig = Rig(hass, lambda *a: False)
            rig.register()
            fired = []
            tasks = []

            async def dispatch(run_variables, context=None):
                trigger_ctx = Context(parent_id=context.id if context is not None else None)
                this_st = hass.states.get(THIS)
                vars_rendered = valid["variables"].async_render(hass, {**trigger_vars, "this": this_st, **run_variables})
                if not cond_fn(vars_rendered):
                    return None
                hass.states.async_set(THIS, "on", {"id": SLUG}, context=trigger_ctx, timestamp=fake_now().timestamp())
                script_mod.script_stack_cv.set([])
                return await script.async_run(vars_rendered, trigger_ctx)

            async def on_ha_trigger(run_variables, context=None):
                t = run_variables.get("trigger", {})
                fired.append((t.get("id"), t.get("entity_id")))
                tasks.append(hass.async_create_task(dispatch(run_variables, context)))

            async def drain():
                while tasks:
                    batch = list(tasks)
                    tasks.clear()
                    await asyncio.gather(*batch)
                await hass.async_block_till_done()

            unsub = await async_initialize_triggers(
                hass, triggers, on_ha_trigger, "automation", "co2-w17", lambda *a, **kw: None, variables=trigger_vars,
            )
            try:
                await scenario_fn(hass, rig, fired, drain)
            finally:
                if unsub:
                    unsub()
                _clock[0] = None
                await script.async_stop()
                await hass.async_stop()

    # 52a. Cold restart (last_changed = boot) with all sensors closed -> active open run stopped immediately + x cleared
    boot_open_rec = {"f": [FAN_A], "o": [], "r": "open", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 6600, "n": 0, "x": 1}
    r_boot_open_stop = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(
            fan_a="on",  # default fan_ts=None -> last_changed = boot (now_ts), empty Context
            fan_b="on",  # unowned -> must stay on
            run_state=boot_open_rec,
            **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)},  # last_changed = boot
        ),
    )
    assert sends(r_boot_open_stop, FAN_A, "homeassistant.turn_off") == 1 and sends(r_boot_open_stop, FAN_B) == 0, r_boot_open_stop.calls
    assert r_boot_open_stop.finals[FAN_A] == "off" and r_boot_open_stop.finals[FAN_B] == "on", r_boot_open_stop.finals
    assert r_boot_open_stop.record["f"] == [] and r_boot_open_stop.record["x"] == 0, r_boot_open_stop.record
    assert len(r_boot_open_stop.logbook) == 1 and "all_closed" in r_boot_open_stop.logbook[0]["message"], r_boot_open_stop.logbook

    # Cold restart with active HVAC open run + all closed (last_changed = boot) -> resets thermostat and clears x
    boot_hvac_open = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "open", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 6600, "n": 0, "x": 0}
    r_boot_hvac_stop = await run(
        text,
        open_inputs(fans=[], hvac_fans=[CLIMATE_A, CLIMATE_B]),
        trig("ha_start"),
        states=base_states(
            run_state=boot_hvac_open,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on"), WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)},
        ),
    )
    assert r_boot_hvac_stop.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_boot_hvac_stop.final_attrs[CLIMATE_B]["fan_mode"] == "on", r_boot_hvac_stop.final_attrs
    assert r_boot_hvac_stop.record["h"] == [] and r_boot_hvac_stop.record["x"] == 0, r_boot_hvac_stop.record

    # 52b. E2E cold restart (EVENT_HOMEASSISTANT_STARTED): all_closed template does not fire at setup,
    # ha_start clears x=1 when all sensors closed (last_changed = boot), and next opening after open_for starts
    async def scenario_boot_x_clear_and_reopen(hass, rig, fired, drain):
        await asyncio.sleep(0.05)
        await drain()
        assert fired == [], f"all_closed template trigger should not fire when already closed at boot: {fired}"
        assert json.loads(hass.states.get(RUN_STATE).state)["x"] == 1

        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await drain()
        rec_after_boot = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and rec_after_boot["x"] == 0, (fired, rec_after_boot)
        assert hass.states.get(FAN_A).state == "off" and rig.res.calls == [("input_text.set_value", RUN_STATE, json.dumps(rec_after_boot, separators=(",", ":")))], (
            rig.res.calls,
        )

        # Next opening: must wait for open_for (0.12 s), then start
        hass.states.async_set(WIN_A, "on", {}, timestamp=fake_now().timestamp())
        await asyncio.sleep(0.05)
        await drain()
        assert hass.states.get(FAN_A).state == "off", "must not start before open_for"
        await asyncio.sleep(0.12)
        await drain()
        rec_restarted = json.loads(hass.states.get(RUN_STATE).state)
        assert ("opened", WIN_A) in fired and hass.states.get(FAN_A).state == "on" and hass.states.get(FAN_B).state == "on", (
            fired, hass.states.get(FAN_A).state, hass.states.get(FAN_B).state,
        )
        assert set(rec_restarted["f"]) == {FAN_A, FAN_B} and rec_restarted["r"] == "open" and rec_restarted["x"] == 0, rec_restarted

    boot_spent_rec = {"f": [], "o": [], "r": "open", "s": now_ts - 7800, "a": now_ts - 7800, "u": now_ts - 600, "n": now_ts - 600, "x": 1}
    await run_e2e_open(
        open_inputs(open_for={"seconds": 0.12}, closed_for={"seconds": 300}),
        base_states(fan_a="off", run_state=boot_spent_rec, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        scenario_boot_x_clear_and_reopen,
    )

    # E2E cold restart (EVENT_HOMEASSISTANT_STARTED) with active open run and all sensors closed at boot -> stops run + clears x
    async def scenario_boot_active_stop(hass, rig, fired, drain):
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and hass.states.get(FAN_A).state == "off", (fired, hass.states.get(FAN_A).state)
        assert rec_final["f"] == [] and rec_final["x"] == 0, rec_final

    await run_e2e_open(
        open_inputs(open_for={"seconds": 0.12}, closed_for={"seconds": 300}),
        base_states(fan_a="on", run_state=boot_open_rec, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        scenario_boot_active_stop,
    )

    # 52c. Restart with a sensor still "on" (last_changed = boot) -> keeps x=1 and keeps active open/co2 runs
    r_boot_on_keep_open = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(fan_a="on", run_state=boot_open_rec, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert sends(r_boot_on_keep_open, FAN_A) == 0 and r_boot_on_keep_open.finals[FAN_A] == "on", r_boot_on_keep_open.calls
    assert r_boot_on_keep_open.record["f"] == [FAN_A] and r_boot_on_keep_open.record["r"] == "open", r_boot_on_keep_open.record
    assert r_boot_on_keep_open.record["x"] == 1 and r_boot_on_keep_open.record["a"] >= now_ts, r_boot_on_keep_open.record

    r_boot_on_keep_x = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(run_state=boot_spent_rec, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert r_boot_on_keep_x.calls == [] and r_boot_on_keep_x.record["x"] == 1, r_boot_on_keep_x.record

    # Active CO2 run with x=1 on ha_start: all closed clears x without stopping CO2; sensor "on" keeps x=1
    co2_boot_spent = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 200, "a": now_ts - 200, "u": now_ts + 1600, "n": 0, "x": 1}
    r_boot_co2_clr = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        trig("ha_start"),
        states=base_states(co2="1100", fan_a="on", run_state=co2_boot_spent, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert sends(r_boot_co2_clr, FAN_A) == 0 and r_boot_co2_clr.finals[FAN_A] == "on", r_boot_co2_clr.calls
    assert r_boot_co2_clr.record["f"] == [FAN_A] and r_boot_co2_clr.record["r"] == "co2" and r_boot_co2_clr.record["x"] == 0, r_boot_co2_clr.record

    r_boot_co2_keep = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        trig("ha_start"),
        states=base_states(co2="1100", fan_a="on", run_state=co2_boot_spent, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert sends(r_boot_co2_keep, FAN_A) == 0 and r_boot_co2_keep.record["x"] == 1 and r_boot_co2_keep.record["r"] == "co2", r_boot_co2_keep.record

    # 52d. E2E reload case (automation_reloaded event -> real HA trigger) + manual Run actions
    async def scenario_reload_stop_and_clear(hass, rig, fired, drain):
        hass.bus.async_fire("automation_reloaded", {})
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and hass.states.get(FAN_A).state == "off", (fired, hass.states.get(FAN_A).state)
        assert rec_final["f"] == [] and rec_final["x"] == 0, rec_final

    await run_e2e_open(
        open_inputs(closed_for={"seconds": 300}),
        base_states(fan_a="on", run_state=boot_open_rec, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        scenario_reload_stop_and_clear,
    )

    async def scenario_reload_clear_x(hass, rig, fired, drain):
        hass.bus.async_fire("automation_reloaded", {})
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and rec_final["x"] == 0, (fired, rec_final)

    await run_e2e_open(
        open_inputs(closed_for={"seconds": 300}),
        base_states(fan_a="off", run_state=boot_spent_rec, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        scenario_reload_clear_x,
    )

    async def scenario_reload_keep_on(hass, rig, fired, drain):
        hass.bus.async_fire("automation_reloaded", {})
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and hass.states.get(FAN_A).state == "on", (fired, hass.states.get(FAN_A).state)
        assert rec_final["f"] == [FAN_A] and rec_final["r"] == "open" and rec_final["x"] == 1, rec_final

    await run_e2e_open(
        open_inputs(closed_for={"seconds": 300}),
        base_states(fan_a="on", run_state=boot_open_rec, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        scenario_reload_keep_on,
    )

    async def scenario_reload_keep_x(hass, rig, fired, drain):
        hass.bus.async_fire("automation_reloaded", {})
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and rig.res.calls == [] and rec_final["x"] == 1, (fired, rig.res.calls, rec_final)

    await run_e2e_open(
        open_inputs(closed_for={"seconds": 300}),
        base_states(fan_a="off", run_state=boot_spent_rec, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        scenario_reload_keep_x,
    )

    # Manual Run actions: all closed stops active open run + clears x; sensor "on" keeps run + x
    r_man_stop = await run(
        text,
        open_inputs(),
        None,
        states=base_states(fan_a="on", run_state=boot_open_rec, fan_ts=boot_open_rec["s"], **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        manual=True,
        skip_conditions=True,
    )
    assert r_man_stop.finals[FAN_A] == "off" and r_man_stop.record["f"] == [] and r_man_stop.record["x"] == 0, r_man_stop.record

    r_man_clr_x = await run(
        text,
        open_inputs(),
        None,
        states=base_states(run_state=boot_spent_rec, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
        manual=True,
        skip_conditions=True,
    )
    assert r_man_clr_x.record["x"] == 0, r_man_clr_x.record

    r_man_keep = await run(
        text,
        open_inputs(),
        None,
        states=base_states(fan_a="on", run_state=boot_open_rec, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        manual=True,
        skip_conditions=True,
    )
    assert sends(r_man_keep, FAN_A) == 0 and r_man_keep.record["f"] == [FAN_A] and r_man_keep.record["x"] == 1, r_man_keep.record

    # 52e. Unavailable/unknown open sensors count as not "on" on ha_start -> stop open run and clear x
    r_boot_unav_stop = await run(
        text,
        open_inputs(),
        trig("ha_start"),
        states=base_states(fan_a="on", run_state=boot_open_rec, **{WIN_A: ("unavailable", {}, None), WIN_B: ("unknown", {}, None)}),
    )
    assert r_boot_unav_stop.finals[FAN_A] == "off" and r_boot_unav_stop.record["f"] == [] and r_boot_unav_stop.record["x"] == 0, r_boot_unav_stop.record
    ok("CV-W17: cold restart, reload, and manual reconcile clear x and stop open runs when all closed, and preserve when any sensor is on")

    # 53. CV-R4 / CV-R5: open_co2_floor_band hysteresis (opened uses floor; automatic starts/restarts use floor + band; band=0 = 1.2.0)
    now_ts = int(_real_now().timestamp())
    cold_start_trig = {"platform": "homeassistant", "event": "start", "id": "ha_start"}
    reload_trig = {"platform": "event", "id": "ha_start", "event": {"event_type": "automation_reloaded"}}
    band_cfg = open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50, open_co2_floor_for={"seconds": 0.12})

    # Fresh `opened` starts at >= floor (500 and 510), blocked at 499
    r_band_499 = await run(
        text,
        band_cfg,
        trig("opened", WIN_A),
        states=base_states(co2="499", **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_band_499.calls == [] and r_band_499.finals[FAN_A] == "off", r_band_499.calls

    for fresh_ppm in ("500", "510"):
        r_band_open = await run(
            text,
            band_cfg,
            trig("opened", WIN_A),
            states=base_states(co2=fresh_ppm, **{WIN_A: ("on", {}, None, now_ts - 130)}),
        )
        assert r_band_open.finals[FAN_A] == "on" and r_band_open.record["r"] == "open", (fresh_ppm, r_band_open.record)

    # Active open run stops via co2_floor_low below 500 (not below 550) and leaves x=0
    rec_band_open = {"f": [FAN_A], "o": [], "r": "open", "s": now_ts - 900, "a": now_ts - 900, "u": now_ts + 6300, "n": 0, "x": 0}
    r_band_no_stop = await run(
        text,
        band_cfg,
        trig("co2_floor_low", CO2),
        states=base_states(co2="510", fan_a="on", run_state=rec_band_open, **{WIN_A: ("on", {}, None, now_ts - 900)}),
    )
    assert r_band_no_stop.calls == [] and r_band_no_stop.finals[FAN_A] == "on", r_band_no_stop.calls

    r_band_stop = await run(
        text,
        band_cfg,
        trig("co2_floor_low", CO2),
        states=base_states(
            co2="490",
            fan_a="on",
            run_state=rec_band_open,
            fan_ts=rec_band_open["s"],
            **{WIN_A: ("on", {}, None, now_ts - 900)},
        ),
    )
    assert r_band_stop.finals[FAN_A] == "off" and r_band_stop.record["x"] == 0, r_band_stop.record

    # After floor stop, automatic open starts/restarts do NOT start at 520 (or 549), and DO start at 550 (and 560)
    for auto_trig, is_man in (
        (trig("co2_floor_high", CO2), False),
        (trig("override_off", OVERRIDE, frm="on", to="off"), False),
        (trig("blocker_released", BLOCKER_A, frm="on", to="off"), False),
        (reload_trig, False),
        (cold_start_trig, False),
        (None, True),
    ):
        for low_band_ppm in ("520", "549"):
            r_band_blk = await run(
                text,
                band_cfg,
                auto_trig,
                states=base_states(co2=low_band_ppm, run_state=r_band_stop.record, **{WIN_A: ("on", {}, None, now_ts - 1000)}),
                manual=is_man,
                skip_conditions=is_man,
            )
            assert r_band_blk.calls == [] and r_band_blk.finals[FAN_A] == "off", (auto_trig, low_band_ppm, r_band_blk.calls)

        for ok_band_ppm in ("550", "560"):
            r_band_ok = await run(
                text,
                band_cfg,
                auto_trig,
                states=base_states(co2=ok_band_ppm, run_state=r_band_stop.record, **{WIN_A: ("on", {}, None, now_ts - 1000)}),
                manual=is_man,
                skip_conditions=is_man,
            )
            assert r_band_ok.finals[FAN_A] == "on" and r_band_ok.record["r"] == "open", (auto_trig, ok_band_ppm, r_band_ok.record)

    # Active CO2 run at 520: override_off/reload do not extend to open, while fresh `opened` at 510 does
    co2_active_rec = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 300, "a": now_ts - 300, "u": now_ts + 1500, "n": 0, "x": 0}
    r_band_no_ext = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True, open_co2_floor=500, open_co2_floor_band=50),
        trig("override_off", OVERRIDE, frm="on", to="off"),
        states=base_states(co2="520", fan_a="on", run_state=co2_active_rec, **{WIN_A: ("on", {}, None, now_ts - 200)}),
    )
    assert r_band_no_ext.calls == [] and r_band_no_ext.record["r"] == "co2", r_band_no_ext.record

    r_band_opened_ext = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True, open_co2_floor=500, open_co2_floor_band=50),
        trig("opened", WIN_A),
        states=base_states(co2="510", fan_a="on", run_state=co2_active_rec, **{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_band_opened_ext.record["r"] == "open", r_band_opened_ext.record

    # Real HA triggers with band 50: drop below 500 fires co2_floor_low; 520 does NOT fire co2_floor_high; unavailable/non-numeric fail closed; 550 fires co2_floor_high
    fired_band = await run_triggers(
        text,
        band_cfg,
        states=base_states(co2="560", **{WIN_A: ("on", {}, None)}),
        steps=[
            ("set", CO2, "480", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.16),
            ("set", CO2, "520", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.18),
            ("set", CO2, "unavailable", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.16),
            ("set", CO2, "bad", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.16),
            ("set", CO2, "550", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.16),
        ],
    )
    assert fired_band == [("co2_floor_low", CO2, None), ("co2_floor_high", CO2, None)], f"unexpected band floor triggers: {fired_band}"

    # Band 0 behaves identically to 1.2.0: co2_floor_high fires and restarts at 500
    band0_cfg = open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=0, open_co2_floor_for={"seconds": 0.12})
    r_band0_restart = await run(
        text,
        band0_cfg,
        trig("co2_floor_high", CO2),
        states=base_states(co2="500", run_state=r_band_stop.record, **{WIN_A: ("on", {}, None, now_ts - 1000)}),
    )
    assert r_band0_restart.finals[FAN_A] == "on" and r_band0_restart.record["r"] == "open", r_band0_restart.record
    fired_band0 = await run_triggers(
        text,
        band0_cfg,
        states=base_states(co2="450", **{WIN_A: ("on", {}, None)}),
        steps=[
            ("set", CO2, "500", {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}),
            ("sleep", 0.16),
        ],
    )
    assert fired_band0 == [("co2_floor_high", CO2, None)], fired_band0

    # Floor 0 with band 50 stays disabled (350 starts, triggers disabled, no warning when co2_sensor omitted)
    r_fl0_band50 = await run(
        text,
        open_inputs(open_co2_floor=0, open_co2_floor_band=50),
        trig("opened", WIN_A),
        states=base_states(**{WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    assert r_fl0_band50.finals[FAN_A] == "on" and r_fl0_band50.logs == [], (r_fl0_band50.finals, r_fl0_band50.logs)

    # Record adds no keys for band: 2 x 50-char open record still <= 255
    r_50_band = await run(
        text,
        open_inputs(fans=[fan50_1, fan50_2], with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50),
        trig("opened", WIN_A),
        states=base_states(co2="510", **{fan50_1: ("off", {}, None), fan50_2: ("off", {}, None), WIN_A: ("on", {}, None, now_ts - 130)}),
    )
    rec50_band_raw = json.dumps(r_50_band.record, separators=(",", ":"))
    assert len(rec50_band_raw) <= 255 and set(r_50_band.record.keys()) == {"f", "o", "r", "s", "a", "u", "n", "x"}, (
        len(rec50_band_raw), r_50_band.record,
    )
    ok("CV-R4/R5: floor band 50 blocks auto restarts at 520 and restarts at 550, opened starts at 510, band 0 matches 1.2.0")

    # 54. CV-R1: on ha_start / reload / manual, active open run below open_co2_floor stops now with co2_floor_low (no wait, no x)
    now_ts = int(_real_now().timestamp())
    r1_cfg = open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50)
    rec_r1_open = {"f": [FAN_A], "o": [], "r": "open", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 6600, "n": 0, "x": 0}

    for r1_trig, is_man in ((cold_start_trig, False), (reload_trig, False), (None, True)):
        r_r1_stop = await run(
            text,
            r1_cfg,
            r1_trig,
            states=base_states(
                co2="450",
                fan_a="on",  # recreated state (last_changed = boot, empty context) on ha_start/reload
                fan_b="on",  # unowned -> stays on
                run_state=rec_r1_open,
                fan_ts=rec_r1_open["s"] if is_man else None,
                **{WIN_A: ("on", {}, None, now_ts - 600)},
            ),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert sends(r_r1_stop, FAN_A, "homeassistant.turn_off") == 1 and sends(r_r1_stop, FAN_B) == 0, (r1_trig, r_r1_stop.calls)
        assert r_r1_stop.finals[FAN_A] == "off" and r_r1_stop.finals[FAN_B] == "on", r_r1_stop.finals
        assert r_r1_stop.record["f"] == [] and r_r1_stop.record["x"] == 0 and r_r1_stop.record["n"] >= now_ts + 1790, r_r1_stop.record
        assert len(r_r1_stop.logbook) == 1 and "co2_floor_low" in r_r1_stop.logbook[0]["message"] and "450 ppm" in r_r1_stop.logbook[0]["message"], (
            r_r1_stop.logbook,
        )

    # CV-R1 with HVAC fan: resets owned thermostat to off_mode, keeps x=0
    rec_r1_hvac = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "open", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 6600, "n": 0, "x": 0}
    r_r1_hvac = await run(
        text,
        open_inputs(fans=[], hvac_fans=[CLIMATE_A, CLIMATE_B], with_co2_sensor=True, open_co2_floor=500),
        cold_start_trig,
        states=base_states(
            co2="480",
            run_state=rec_r1_hvac,
            **{CLIMATE_A: climate_state("heat", "on"), CLIMATE_B: climate_state("heat", "on"), WIN_A: ("on", {}, None)},
        ),
    )
    assert r_r1_hvac.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_r1_hvac.final_attrs[CLIMATE_B]["fan_mode"] == "on", r_r1_hvac.final_attrs
    assert r_r1_hvac.record["h"] == [] and r_r1_hvac.record["x"] == 0, r_r1_hvac.record

    # CV-R1 routes through normal stop path: unresolved fan goes to o, override ON does not block stop
    r_r1_unres = await run(
        text,
        r1_cfg,
        cold_start_trig,
        states=base_states(co2="450", fan_a="on", override="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None)}),
        drop=dropped(FAN_A),
    )
    assert r_r1_unres.record["f"] == [] and r_r1_unres.record["o"] == [FAN_A] and r_r1_unres.record["x"] == 0, r_r1_unres.record
    assert len(r_r1_unres.logs) == 1 and FAN_A in r_r1_unres.logs[0]["message"], r_r1_unres.logs

    # CV-R1 respects 120s own-context guard on manual run
    r_r1_guard = await run(
        text,
        r1_cfg,
        None,
        states=base_states(
            co2="450",
            fan_a="on",
            run_state=rec_r1_open,
            fan_ts=now_ts - 10,  # > a + 120 s with foreign context
            **{WIN_A: ("on", {}, None)},
        ),
        manual=True,
        skip_conditions=True,
    )
    assert sends(r_r1_guard, FAN_A) == 0 and r_r1_guard.finals[FAN_A] == "on" and r_r1_guard.record["f"] == [], (
        r_r1_guard.calls, r_r1_guard.record,
    )
    assert len(r_r1_guard.logs) == 1 and FAN_A in r_r1_guard.logs[0]["message"], r_r1_guard.logs

    # CV-R1 does NOT stop at == floor (500) or within band (520)
    for keep_ppm in ("500", "520"):
        r_r1_keep_lvl = await run(
            text,
            r1_cfg,
            cold_start_trig,
            states=base_states(co2=keep_ppm, fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None)}),
        )
        assert sends(r_r1_keep_lvl, FAN_A) == 0 and r_r1_keep_lvl.record["f"] == [FAN_A], (keep_ppm, r_r1_keep_lvl.record)

    # CV-R1 does NOT stop when co2_sensor is unavailable, unknown, or non-numeric
    for bad_r1 in ("unavailable", "unknown", "bad", "true"):
        r_r1_bad = await run(
            text,
            r1_cfg,
            cold_start_trig,
            states=base_states(co2=bad_r1, fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None)}),
        )
        assert sends(r_r1_bad, FAN_A) == 0 and r_r1_bad.record["f"] == [FAN_A] and r_r1_bad.record["a"] >= now_ts, (
            bad_r1, r_r1_bad.calls, r_r1_bad.record,
        )

    # CV-R1 does NOT stop when floor == 0 or when co2_sensor is unconfigured
    r_r1_fl0 = await run(
        text,
        open_inputs(with_co2_sensor=True, open_co2_floor=0),
        cold_start_trig,
        states=base_states(co2="300", fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None)}),
    )
    assert sends(r_r1_fl0, FAN_A) == 0 and r_r1_fl0.record["f"] == [FAN_A], r_r1_fl0.record

    r_r1_nosens = await run(
        text,
        open_inputs(with_co2_sensor=False, open_co2_floor=500),
        cold_start_trig,
        states=base_states(fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None)}),
    )
    assert sends(r_r1_nosens, FAN_A) == 0 and r_r1_nosens.record["f"] == [FAN_A] and len(r_r1_nosens.logs) == 1, (
        r_r1_nosens.calls, r_r1_nosens.record, r_r1_nosens.logs,
    )

    # Expired open run with sensor "on" and CO2 < floor -> run_end wins and sets x=1
    rec_r1_exp = {"f": [FAN_A], "o": [], "r": "open", "s": now_ts - 7205, "a": now_ts - 7205, "u": now_ts - 5, "n": 0, "x": 0}
    r_r1_exp = await run(
        text,
        r1_cfg,
        cold_start_trig,
        states=base_states(co2="450", fan_a="on", run_state=rec_r1_exp, **{WIN_A: ("on", {}, None)}),
    )
    assert r_r1_exp.finals[FAN_A] == "off" and r_r1_exp.record["x"] == 1 and "run_end" in r_r1_exp.logbook[0]["message"], (
        r_r1_exp.finals, r_r1_exp.record, r_r1_exp.logbook,
    )

    # All sensors closed and CO2 < floor -> all_closed wins and keeps x=0
    r_r1_closed = await run(
        text,
        r1_cfg,
        cold_start_trig,
        states=base_states(co2="450", fan_a="on", run_state=rec_r1_open, **{WIN_A: ("off", {}, None), WIN_B: ("off", {}, None)}),
    )
    assert r_r1_closed.finals[FAN_A] == "off" and r_r1_closed.record["x"] == 0 and "all_closed" in r_r1_closed.logbook[0]["message"], (
        r_r1_closed.finals, r_r1_closed.record, r_r1_closed.logbook,
    )

    # E2E cold start (EVENT_HOMEASSISTANT_STARTED) & reload with open_co2_floor_for=300s stops immediately below floor without wait or x
    async def scenario_r1_boot_stop(hass, rig, fired, drain):
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and hass.states.get(FAN_A).state == "off", (fired, hass.states.get(FAN_A).state)
        assert rec_final["f"] == [] and rec_final["x"] == 0, rec_final

    await run_e2e_open(
        open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_for={"seconds": 300}),
        base_states(co2="450", fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        scenario_r1_boot_stop,
    )

    async def scenario_r1_reload_stop(hass, rig, fired, drain):
        hass.bus.async_fire("automation_reloaded", {})
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and hass.states.get(FAN_A).state == "off", (fired, hass.states.get(FAN_A).state)
        assert rec_final["f"] == [] and rec_final["x"] == 0, rec_final

    await run_e2e_open(
        open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_for={"seconds": 300}),
        base_states(co2="450", fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        scenario_r1_reload_stop,
    )
    ok("CV-R1: restart/reload/manual stop open run below floor (co2_floor_low, no x), fail-open on unavail/non-numeric/floor=0")

    # 55. CV-R2: on ha_start / reload / manual, active co2 run past min_run below co2_off_threshold stops now with co2_low
    now_ts = int(_real_now().timestamp())
    rec_r2_old = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 700, "a": now_ts - 700, "u": now_ts + 1100, "n": 0}
    for r2_trig, is_man in ((cold_start_trig, False), (reload_trig, False), (None, True)):
        r_r2_stop = await run(
            text,
            full_inputs(in_window=True),
            r2_trig,
            states=base_states(
                co2="750",
                fan_a="on",  # recreated state on ha_start/reload
                fan_b="on",  # unowned -> stays on
                run_state=rec_r2_old,
                fan_ts=rec_r2_old["s"] if is_man else None,
            ),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert sends(r_r2_stop, FAN_A, "homeassistant.turn_off") == 1 and sends(r_r2_stop, FAN_B) == 0, (r2_trig, r_r2_stop.calls)
        assert r_r2_stop.finals[FAN_A] == "off" and r_r2_stop.finals[FAN_B] == "on", r_r2_stop.finals
        assert r_r2_stop.record["f"] == [] and r_r2_stop.record["n"] >= now_ts + 1790, r_r2_stop.record
        assert len(r_r2_stop.logbook) == 1 and "co2_low" in r_r2_stop.logbook[0]["message"] and "750 ppm" in r_r2_stop.logbook[0]["message"], (
            r_r2_stop.logbook,
        )

    # CV-R2 works with override/blocker ON, HVAC fans, and unresolved stop -> ho
    rec_r2_hvac = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 700, "a": now_ts - 700, "u": now_ts + 1100, "n": 0}
    r_r2_hvac = await run(
        text,
        hvac_inputs(in_window=True),
        cold_start_trig,
        states=base_states(co2="750", override="on", run_state=rec_r2_hvac, **{CLIMATE_A: climate_state("heat", "on")}),
    )
    assert r_r2_hvac.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_r2_hvac.record["h"] == [] and r_r2_hvac.record["n"] >= now_ts + 1790, (
        r_r2_hvac.final_attrs, r_r2_hvac.record,
    )

    # CV-R2 does NOT stop before min_run (300 s < 600 s)
    rec_r2_young = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 300, "a": now_ts - 300, "u": now_ts + 1500, "n": 0}
    r_r2_early = await run(
        text,
        full_inputs(in_window=True),
        cold_start_trig,
        states=base_states(co2="750", fan_a="on", run_state=rec_r2_young),
    )
    assert sends(r_r2_early, FAN_A) == 0 and r_r2_early.finals[FAN_A] == "on" and r_r2_early.record["f"] == [FAN_A], (
        r_r2_early.calls, r_r2_early.record,
    )

    # CV-R2 does NOT stop a `sched` run
    rec_r2_sched = {"f": [FAN_A], "o": [], "r": "sched", "s": now_ts - 700, "a": now_ts - 700, "u": now_ts + 1100, "n": 0}
    r_r2_sched = await run(
        text,
        full_inputs(in_window=True),
        cold_start_trig,
        states=base_states(co2="600", fan_a="on", run_state=rec_r2_sched),
    )
    assert sends(r_r2_sched, FAN_A) == 0 and r_r2_sched.finals[FAN_A] == "on" and r_r2_sched.record["r"] == "sched", (
        r_r2_sched.calls, r_r2_sched.record,
    )

    # CV-R2 does NOT stop when co2_enabled is false
    r_r2_disabled = await run(
        text,
        full_inputs(in_window=True, co2_enabled=False),
        cold_start_trig,
        states=base_states(co2="600", fan_a="on", run_state=rec_r2_old),
    )
    assert sends(r_r2_disabled, FAN_A) == 0 and r_r2_disabled.finals[FAN_A] == "on" and r_r2_disabled.record["f"] == [FAN_A], (
        r_r2_disabled.calls, r_r2_disabled.record,
    )

    # CV-R2 does NOT stop when sensor is unavailable/unknown/non-numeric or >= co2_off_threshold or off >= on
    for bad_r2 in ("unavailable", "unknown", "bad", "800"):
        r_r2_bad = await run(
            text,
            full_inputs(in_window=True),
            cold_start_trig,
            states=base_states(co2=bad_r2, fan_a="on", run_state=rec_r2_old),
        )
        assert sends(r_r2_bad, FAN_A) == 0 and r_r2_bad.record["f"] == [FAN_A], (bad_r2, r_r2_bad.calls)

    r_r2_bad_thresh = await run(
        text,
        full_inputs(in_window=True, co2_on_threshold=800, co2_off_threshold=900),
        cold_start_trig,
        states=base_states(co2="750", fan_a="on", run_state=rec_r2_old),
    )
    assert sends(r_r2_bad_thresh, FAN_A) == 0 and r_r2_bad_thresh.record["f"] == [FAN_A], r_r2_bad_thresh.calls

    # Precedence: expired CO2 run -> run_end wins; outside sleep window -> window_end wins
    rec_r2_exp = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0}
    r_r2_exp = await run(
        text,
        full_inputs(in_window=True),
        cold_start_trig,
        states=base_states(co2="750", fan_a="on", run_state=rec_r2_exp),
    )
    assert r_r2_exp.finals[FAN_A] == "off" and "run_end" in r_r2_exp.logbook[0]["message"], (r_r2_exp.finals, r_r2_exp.logbook)

    r_r2_wend = await run(
        text,
        full_inputs(in_window=False),
        cold_start_trig,
        states=base_states(co2="750", fan_a="on", run_state=rec_r2_old),
    )
    assert r_r2_wend.finals[FAN_A] == "off" and "window_end" in r_r2_wend.logbook[0]["message"], (r_r2_wend.finals, r_r2_wend.logbook)
    ok("CV-R2: restart/reload/manual stop co2 run past min_run below off threshold, skip before min_run / sched / co2_enabled=false")

    # 56. CV-R3: cold HA start (platform homeassistant, event start) starts open run when idle and sensor "on"; reload/manual require open_for; all gates apply
    now_ts = int(_real_now().timestamp())
    r3_cfg = open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50)

    # Cold start with WIN_A "on" at boot (last_changed = boot < open_for) and CO2 >= floor + band -> starts immediately
    r_r3_cold = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="550", **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_cold.finals[FAN_A] == "on" and r_r3_cold.finals[FAN_B] == "on" and r_r3_cold.record["r"] == "open", (
        r_r3_cold.finals, r_r3_cold.record,
    )
    assert f"open: {WIN_A}" in r_r3_cold.logbook[0]["message"], r_r3_cold.logbook

    # Cold start works with HVAC fans too
    r_r3_hvac = await run(
        text,
        open_inputs(fans=[], hvac_fans=[CLIMATE_A], with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50),
        cold_start_trig,
        states=base_states(co2="550", **{CLIMATE_A: climate_state("heat", "auto"), WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_hvac.final_attrs[CLIMATE_A]["fan_mode"] == "on" and r_r3_hvac.record["h"] == [CLIMATE_A] and r_r3_hvac.record["r"] == "open", (
        r_r3_hvac.final_attrs, r_r3_hvac.record,
    )

    # Reload (`automation_reloaded` shares id `ha_start`) and manual with WIN_A "on" < open_for (60 s < 120 s) must NOT start
    for non_cold_trig, is_man in ((reload_trig, False), (None, True)):
        r_r3_not_cold = await run(
            text,
            r3_cfg,
            non_cold_trig,
            states=base_states(co2="600", **{WIN_A: ("on", {}, None, now_ts - 60)}),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_r3_not_cold.calls == [] and r_r3_not_cold.finals[FAN_A] == "off", (non_cold_trig, r_r3_not_cold.calls)

        # Still starts when >= open_for (130 s >= 120 s) and CO2 >= floor + band
        r_r3_held_ok = await run(
            text,
            r3_cfg,
            non_cold_trig,
            states=base_states(co2="550", **{WIN_A: ("on", {}, None, now_ts - 130)}),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert r_r3_held_ok.finals[FAN_A] == "on" and r_r3_held_ok.record["r"] == "open", (non_cold_trig, r_r3_held_ok.record)

    # All gates still apply to cold start CV-R3: x=1, override, blocker, extra_conditions, floor+band (520 blocked, unavail fail-open), max-char, unavailable open sensor
    r_r3_spent = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(
            co2="600",
            run_state={"f": [], "o": [], "r": "open", "s": now_ts - 7800, "a": now_ts - 7800, "u": now_ts - 600, "n": now_ts - 600, "x": 1},
            **{WIN_A: ("on", {}, None, now_ts)},
        ),
    )
    assert r_r3_spent.calls == [] and r_r3_spent.record["x"] == 1, (r_r3_spent.calls, r_r3_spent.record)

    r_r3_ov = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="600", override="on", **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_ov.calls == [] and r_r3_ov.finals[FAN_A] == "off", r_r3_ov.calls

    r_r3_blk = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="600", blocker_a="on", **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_blk.calls == [] and r_r3_blk.finals[FAN_A] == "off", r_r3_blk.calls

    r_r3_extra = await run(
        text,
        open_inputs(
            with_co2_sensor=True,
            open_co2_floor=500,
            open_co2_floor_band=50,
            extra_conditions=[{"condition": "state", "entity_id": EXTRA_BOOL, "state": "on"}],
        ),
        cold_start_trig,
        states=base_states(co2="600", extra="off", **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_extra.calls == [] and r_r3_extra.finals[FAN_A] == "off", r_r3_extra.calls

    r_r3_floor_band_blk = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="520", **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_floor_band_blk.calls == [] and r_r3_floor_band_blk.finals[FAN_A] == "off", r_r3_floor_band_blk.calls

    r_r3_floor_unav = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="unavailable", **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_floor_unav.finals[FAN_A] == "on" and r_r3_floor_unav.record["r"] == "open", r_r3_floor_unav.record

    r3_max_states = base_states(co2="600", **{WIN_A: ("on", {}, None, now_ts)})
    r3_max_states[RUN_STATE] = ("", {"max": 100}, None)
    r_r3_over_max = await run(text, r3_cfg, cold_start_trig, states=r3_max_states)
    assert r_r3_over_max.calls == [] and len(r_r3_over_max.logs) == 1 and "100-char" in r_r3_over_max.logs[0]["message"], (
        r_r3_over_max.calls, r_r3_over_max.logs,
    )

    r_r3_unav_win = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="600", **{WIN_A: ("unavailable", {}, None, now_ts), WIN_B: ("unknown", {}, None, now_ts)}),
    )
    assert r_r3_unav_win.calls == [], r_r3_unav_win.calls

    # Stops first, then starts: CV-R1 stop (co2_floor_low) does not fall through to CV-R3; CV-R2 stop does not start open; live co2 run stays co2
    r_r3_after_r1 = await run(
        text,
        r3_cfg,
        cold_start_trig,
        states=base_states(co2="450", fan_a="on", run_state=rec_r1_open, **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_after_r1.finals[FAN_A] == "off" and r_r3_after_r1.record["f"] == [], r_r3_after_r1.record

    r_r3_after_r2 = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        cold_start_trig,
        states=base_states(co2="750", fan_a="on", run_state=rec_r2_old, **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert r_r3_after_r2.finals[FAN_A] == "off" and r_r3_after_r2.record["f"] == [] and r_r3_after_r2.record["r"] == "co2", (
        r_r3_after_r2.finals, r_r3_after_r2.record,
    )

    rec_r3_live_co2 = {"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 200, "a": now_ts - 200, "u": now_ts + 1600, "n": 0, "x": 0}
    r_r3_not_idle = await run(
        text,
        open_inputs(in_window=True, with_co2_sensor=True, co2_enabled=True),
        cold_start_trig,
        states=base_states(co2="1100", fan_a="on", run_state=rec_r3_live_co2, **{WIN_A: ("on", {}, None, now_ts)}),
    )
    assert sends(r_r3_not_idle, FAN_A) == 0 and r_r3_not_idle.record["r"] == "co2", (r_r3_not_idle.calls, r_r3_not_idle.record)

    # E2E cold start (EVENT_HOMEASSISTANT_STARTED) vs reload (`automation_reloaded`) when WIN_A is "on" at boot
    async def scenario_r3_e2e_cold_start(hass, rig, fired, drain):
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await drain()
        rec_final = json.loads(hass.states.get(RUN_STATE).state)
        assert ("ha_start", None) in fired and hass.states.get(FAN_A).state == "on" and hass.states.get(FAN_B).state == "on", (
            fired, hass.states.get(FAN_A).state, hass.states.get(FAN_B).state,
        )
        assert rec_final["r"] == "open" and set(rec_final["f"]) == {FAN_A, FAN_B}, rec_final

    await run_e2e_open(
        open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50, open_for={"seconds": 120}),
        base_states(co2="550", **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        scenario_r3_e2e_cold_start,
    )

    async def scenario_r3_e2e_reload_no_start(hass, rig, fired, drain):
        hass.bus.async_fire("automation_reloaded", {})
        await drain()
        assert ("ha_start", None) in fired and rig.res.calls == [] and hass.states.get(FAN_A).state == "off", (
            fired, rig.res.calls, hass.states.get(FAN_A).state,
        )

    await run_e2e_open(
        open_inputs(with_co2_sensor=True, open_co2_floor=500, open_co2_floor_band=50, open_for={"seconds": 120}),
        base_states(co2="600", **{WIN_A: ("on", {}, None), WIN_B: ("off", {}, None)}),
        scenario_r3_e2e_reload_no_start,
    )
    ok("CV-R3: cold HA start starts open run with sensor on (all gates enforced), while reload and manual require open_for")

    # 57. CV-S6 / CV-S7 / CV-S9: peer-owned on joins `h` without command; manual on stays untouched; own run_state ignored
    def peer_entry(rec):
        val = rec if isinstance(rec, str) else json.dumps(rec, separators=(",", ":"))
        return (val, {"max": 255}, None)

    now_ts = int(_real_now().timestamp())
    peer_cfg_one = hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A, PEER_B])
    peer_active_rec = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 300, "a": now_ts - 300, "u": now_ts + 1500, "n": 0}

    # 57a. Peer-owned on_mode joins h with zero climate.set_fan_mode calls across start & reconcile triggers
    for join_trig, is_man, extra_in in (
        (trig("co2_high", CO2), False, {}),
        (trig("window_start"), False, {}),
        (trig("schedule"), False, {"in_window": False}),
        (trig("override_off", OVERRIDE, frm="on", to="off"), False, {}),
        (trig("blocker_released", BLOCKER_A, frm="on", to="off"), False, {}),
        (trig("ha_start"), False, {}),
        (None, True, {}),
    ):
        r_join = await run(
            text,
            hvac_inputs(in_window=extra_in.get("in_window", True), hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A, PEER_B]),
            join_trig,
            states=base_states(
                co2="1100",
                **{
                    CLIMATE_A: climate_state("heat", "on"),
                    PEER_A: peer_entry(peer_active_rec),
                    PEER_B: peer_entry(""),
                },
            ),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert sends(r_join, CLIMATE_A) == 0 and sends(r_join, PEER_A) == 0 and sends(r_join, PEER_B) == 0, (join_trig, r_join.calls)
        assert r_join.record["h"] == [CLIMATE_A] and r_join.final_attrs[CLIMATE_A]["fan_mode"] == "on", (join_trig, r_join.record)
        assert r_join.logs == [] and len(r_join.logbook) == 1 and CLIMATE_A in r_join.logbook[0]["message"], (
            join_trig, r_join.logs, r_join.logbook,
        )

    # Open-sensor start also joins peer-owned on_mode without command
    r_open_join = await run(
        text,
        open_inputs(fans=[], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("opened", WIN_A),
        states=base_states(
            **{
                CLIMATE_A: climate_state("heat", "on"),
                PEER_A: peer_entry(peer_active_rec),
                WIN_A: ("on", {}, None, now_ts - 130),
            },
        ),
    )
    assert sends(r_open_join, CLIMATE_A) == 0 and r_open_join.record["h"] == [CLIMATE_A] and r_open_join.record["r"] == "open", (
        r_open_join.calls, r_open_join.record,
    )

    # 57b. Mixed start: CLIMATE_A peer-owned on (join, no cmd), CLIMATE_B auto (commanded on), CLIMATE_C manual on (untouched)
    peer_cfg_three = hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A, CLIMATE_B, CLIMATE_C], hvac_peer_states=[PEER_A, RUN_STATE])
    r_mix_join = await run(
        text,
        peer_cfg_three,
        trig("co2_high", CO2),
        states=base_states(
            co2="1150",
            **{
                CLIMATE_A: climate_state("heat", "on"),
                CLIMATE_B: climate_state("heat", "auto"),
                CLIMATE_C: climate_state("heat", "on"),
                PEER_A: peer_entry({"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 100, "a": now_ts - 100, "u": now_ts + 1700, "n": 0}),
            },
        ),
    )
    assert sends(r_mix_join, CLIMATE_A) == 0 and sends(r_mix_join, CLIMATE_C) == 0, r_mix_join.calls
    assert sends(r_mix_join, CLIMATE_B, "climate.set_fan_mode") == 1 and r_mix_join.final_attrs[CLIMATE_B]["fan_mode"] == "on", (
        r_mix_join.calls, r_mix_join.final_attrs,
    )
    assert set(r_mix_join.record["h"]) == {CLIMATE_A, CLIMATE_B} and CLIMATE_C not in r_mix_join.record["h"], r_mix_join.record

    # Extend active exhaust-fan CO2 run via schedule -> joins peer-owned CLIMATE_A without commanding
    rec_ext_fan = {"f": [FAN_A], "o": [], "h": [], "ho": [], "r": "co2", "s": now_ts - 300, "a": now_ts - 300, "u": now_ts + 600, "n": 0}
    r_ext_join = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("schedule"),
        states=base_states(
            co2="900",
            fan_a="on",
            run_state=rec_ext_fan,
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry(peer_active_rec)},
        ),
    )
    assert sends(r_ext_join, CLIMATE_A) == 0 and sends(r_ext_join, FAN_A) == 0 and r_ext_join.record["h"] == [CLIMATE_A], (
        r_ext_join.calls, r_ext_join.record,
    )
    assert len(r_ext_join.logbook) == 1 and "Extended" in r_ext_join.logbook[0]["message"] and CLIMATE_A in r_ext_join.logbook[0]["message"], (
        r_ext_join.logbook,
    )

    # 57c. Manual on with NO peer owner (empty, other thermostat, unparsable, unavailable, non-mapping, own run_state) -> untouched
    # (the ho-only variant moved to peer-join case N2: hb#131 joins it after a bounded confirm)
    for no_owner_peers, peer_val in (
        ([], ""),
        ([RUN_STATE], {"h": [CLIMATE_A]}),
        ([PEER_A], ""),
        ([PEER_A], "unavailable"),
        ([PEER_A], "unknown"),
        ([PEER_A], "{not-json"),
        ([PEER_A], "[1, 2]"),
        ([PEER_A], "123"),
        ([PEER_A], "true"),
        ([PEER_A], {"h": CLIMATE_A}),
        ([PEER_A], {"h": 42}),
    ):
        r_manual_on = await run(
            text,
            hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=no_owner_peers),
            trig("co2_high", CO2),
            states=base_states(
                co2="1150",
                **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry(peer_val)},
            ),
        )
        assert r_manual_on.calls == [] and r_manual_on.final_attrs[CLIMATE_A]["fan_mode"] == "on", (
            no_owner_peers, peer_val, r_manual_on.calls,
        )

    # 57d. Helper max pre-check counts peer-joined h on start and extend
    join_over_states = base_states(co2="1150", **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry(peer_active_rec)})
    join_over_states[RUN_STATE] = ("", {"max": 100}, None)
    r_join_over = await run(text, peer_cfg_one, trig("co2_high", CO2), states=join_over_states)
    assert r_join_over.calls == [] and len(r_join_over.logs) == 1 and "100-char" in r_join_over.logs[0]["message"], (
        r_join_over.calls, r_join_over.logs,
    )

    join_ext_over_states = base_states(
        co2="900",
        run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 300, "n": 0},
        **{
            CLIMATE_A: climate_state("heat", "on"),
            CLIMATE_B: climate_state("heat", "on"),
            PEER_A: peer_entry({"h": [CLIMATE_B]}),
        },
    )
    join_ext_over_states[RUN_STATE] = (join_ext_over_states[RUN_STATE][0], {"max": 140}, None)
    r_join_ext_over = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A, CLIMATE_B], hvac_peer_states=[PEER_A]),
        trig("schedule"),
        states=join_ext_over_states,
    )
    assert r_join_ext_over.record["h"] == [CLIMATE_A] and len(r_join_ext_over.logs) == 1 and CLIMATE_B in r_join_ext_over.logs[0]["message"], (
        r_join_ext_over.record, r_join_ext_over.logs,
    )
    ok("CV-S6/S7/S9: peer-owned on joins h without command, manual on untouched, unparsable/own-run_state ignored, 255-char checked")

    # 58. CV-S8 / CV-S9: stop with peer active skips reset; last stop resets; write-first-read-second; peer parse fail-safe toward reset
    now_ts = int(_real_now().timestamp())
    # 58a. Stop paths (run_end, co2_low, window_end, all_closed, co2_floor_low) skip reset when peer h still lists thermostat
    for stop_trig, rec_r, stop_extra in (
        (trig("run_end"), "co2", {"u_off": -5}),
        (trig("co2_low", CO2), "co2", {"co2": "700", "s_off": -700, "u_off": 1100}),
        (trig("window_end"), "co2", {"in_window": False, "u_off": 1100}),
        (trig("all_closed"), "open", {"u_off": 6000, "open_mode": True}),
        (trig("co2_floor_low", CO2), "open", {"co2": "450", "u_off": 6000, "open_mode": True, "win_a": "on"}),
    ):
        cfg = (
            open_inputs(fans=[], hvac_fans=[CLIMATE_A], with_co2_sensor=True, open_co2_floor=500, hvac_peer_states=[PEER_A])
            if stop_extra.get("open_mode")
            else hvac_inputs(in_window=stop_extra.get("in_window", True), hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A])
        )
        s_off = stop_extra.get("s_off", -1805)
        u_off = stop_extra.get("u_off", -5)
        st_rec = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": rec_r, "s": now_ts + s_off, "a": now_ts + s_off, "u": now_ts + u_off, "n": 0}
        if stop_extra.get("open_mode"):
            st_rec["x"] = 0
        r_stop_peer = await run(
            text,
            cfg,
            stop_trig,
            states=base_states(
                co2=stop_extra.get("co2", "1100"),
                run_state=st_rec,
                **{
                    CLIMATE_A: climate_state("heat", "on"),
                    PEER_A: peer_entry({"h": [CLIMATE_A]}),
                    WIN_A: (stop_extra.get("win_a", "off"), {}, None),
                },
            ),
        )
        assert sends(r_stop_peer, CLIMATE_A) == 0 and sends(r_stop_peer, PEER_A) == 0, (stop_trig, r_stop_peer.calls)
        assert r_stop_peer.final_attrs[CLIMATE_A]["fan_mode"] == "on" and r_stop_peer.record["h"] == [] and r_stop_peer.record["n"] >= now_ts + 1790, (
            stop_trig, r_stop_peer.final_attrs, r_stop_peer.record,
        )
        assert len(r_stop_peer.logs) == 1 and r_stop_peer.logs[0]["level"] == "info", (stop_trig, r_stop_peer.logs)
        assert len(r_stop_peer.logbook) == 1 and CLIMATE_A in r_stop_peer.logbook[0]["message"], (stop_trig, r_stop_peer.logbook)

    # 58b. Partial peer overlap: PEER_A owns CLIMATE_A + unrelated CLIMATE_C, NOT CLIMATE_B -> resets only CLIMATE_B
    r_stop_partial = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A, CLIMATE_B], hvac_peer_states=[PEER_A]),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A, CLIMATE_B], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{
                CLIMATE_A: climate_state("heat", "on"),
                CLIMATE_B: climate_state("heat", "on"),
                PEER_A: peer_entry({"h": [CLIMATE_A, CLIMATE_C]}),
            },
        ),
    )
    assert sends(r_stop_partial, CLIMATE_A) == 0 and sends(r_stop_partial, CLIMATE_B, "climate.set_fan_mode") == 1, r_stop_partial.calls
    assert r_stop_partial.final_attrs[CLIMATE_A]["fan_mode"] == "on" and r_stop_partial.final_attrs[CLIMATE_B]["fan_mode"] == "auto", (
        r_stop_partial.final_attrs,
    )
    assert r_stop_partial.record["h"] == [] and r_stop_partial.record["ho"] == [], r_stop_partial.record

    # 58c. Write-first-read-second verified via hook: peer clears h DURING our stop write -> re-read sees empty -> resets!
    write_seen_before_read = []

    async def clear_peer_on_own_stop_write(service, target_e, cnt, hass, call):
        if service == "set_value" and target_e == RUN_STATE:
            parsed = json.loads(str(call.data["value"]))
            write_seen_before_read.append((parsed["h"], parsed["ho"]))
            assert parsed["h"] == [], f"own h must be cleared before reading peers: {parsed}"
            if cnt == 1:
                hass.states.async_set(PEER_A, json.dumps({"h": []}), {"max": 255}, context=Context(), timestamp=fake_now().timestamp())

    r_write_first = await run(
        text,
        peer_cfg_one,
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{
                CLIMATE_A: climate_state("heat", "on"),
                PEER_A: peer_entry({"h": [CLIMATE_A]}),
                PEER_B: peer_entry({"h": []}),
            },
        ),
        on_call=clear_peer_on_own_stop_write,
    )
    assert write_seen_before_read == [([], [CLIMATE_A]), ([], [])], write_seen_before_read
    assert sends(r_write_first, CLIMATE_A, "climate.set_fan_mode") == 1 and r_write_first.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_write_first.calls, r_write_first.final_attrs,
    )
    assert r_write_first.logs == [] and r_write_first.record["h"] == [], (r_write_first.logs, r_write_first.record)

    # 58d. Unavailable, unparsable, non-mapping, ho-only peers, and own run_state in peer list ALL count as not owning -> reset!
    for bad_peer in (
        "unavailable",
        "unknown",
        "",
        "{corrupt",
        "[]",
        "42",
        '"str"',
        json.dumps({"h": CLIMATE_A}),
        json.dumps({"h": 123}),
        json.dumps({"h": [], "ho": [CLIMATE_A]}),
    ):
        r_bad_peer_stop = await run(
            text,
            hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[RUN_STATE, PEER_A]),
            trig("run_end"),
            states=base_states(
                run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
                **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry(bad_peer)},
            ),
        )
        assert sends(r_bad_peer_stop, CLIMATE_A, "climate.set_fan_mode") == 1 and r_bad_peer_stop.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
            bad_peer, r_bad_peer_stop.calls, r_bad_peer_stop.final_attrs,
        )
        assert r_bad_peer_stop.record["h"] == [] and r_bad_peer_stop.logs == [], (bad_peer, r_bad_peer_stop.record, r_bad_peer_stop.logs)

    # Own run_state in hvac_peer_states + pre-write failure -> fail toward reset (still resets CLIMATE_A)
    r_own_write_fail = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[RUN_STATE]),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on")},
        ),
        drop=dropped(RUN_STATE),
    )
    assert sends(r_own_write_fail, CLIMATE_A, "climate.set_fan_mode") == 1 and r_own_write_fail.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_own_write_fail.calls, r_own_write_fail.final_attrs,
    )

    # Mixed instance stop with peer active + failing exhaust fan -> skips thermostat reset, keeps FAN_A in `o`, clears f & h
    r_mix_peer_unres = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("run_end"),
        states=base_states(
            fan_a="on",
            fan_ts=now_ts - 60,
            run_state={"f": [FAN_A], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 60, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [CLIMATE_A]})},
        ),
        drop=dropped(FAN_A),
    )
    assert sends(r_mix_peer_unres, CLIMATE_A) == 0 and r_mix_peer_unres.final_attrs[CLIMATE_A]["fan_mode"] == "on", (
        r_mix_peer_unres.calls, r_mix_peer_unres.final_attrs,
    )
    assert r_mix_peer_unres.record["f"] == [] and r_mix_peer_unres.record["h"] == [] and r_mix_peer_unres.record["o"] == [FAN_A], (
        r_mix_peer_unres.record,
    )
    assert sends(r_mix_peer_unres, RUN_STATE, "input_text.set_value") == 2, r_mix_peer_unres.calls

    # 58e. Stop pre-write retains `f` and moves `h` into `ho` until final write; ha_start on intermediate record recovers safely
    intermediate_records = []

    async def check_intermediate_on_reset(service, target_e, cnt, hass_ref, call):
        if service == "set_fan_mode" and target_e == CLIMATE_A:
            mid = json.loads(hass_ref.states.get(RUN_STATE).state)
            assert mid["h"] == [] and mid["ho"] == [CLIMATE_A] and mid["f"] == [FAN_A], mid
            intermediate_records.append(mid)

    r_mid_stop = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("run_end"),
        states=base_states(
            fan_a="on",
            fan_ts=now_ts - 60,
            run_state={"f": [FAN_A], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 60, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": []})},
        ),
        on_call=check_intermediate_on_reset,
    )
    assert len(intermediate_records) == 1, intermediate_records
    assert r_mid_stop.finals[FAN_A] == "off" and r_mid_stop.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_mid_stop.finals, r_mid_stop.final_attrs,
    )
    assert r_mid_stop.record["f"] == [] and r_mid_stop.record["h"] == [] and r_mid_stop.record["ho"] == [], r_mid_stop.record

    # Simulate restart on that captured intermediate record: without peer owner resets; with peer owner drops without resetting
    mid_rec = intermediate_records[0]
    r_ha_mid_no_peer = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("ha_start"),
        states=base_states(
            fan_a="on",
            run_state=mid_rec,
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": []})},
        ),
    )
    assert sends(r_ha_mid_no_peer, CLIMATE_A, "climate.set_fan_mode") == 1 and r_ha_mid_no_peer.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_ha_mid_no_peer.calls, r_ha_mid_no_peer.final_attrs,
    )
    assert r_ha_mid_no_peer.finals[FAN_A] == "off" and r_ha_mid_no_peer.record["f"] == [] and r_ha_mid_no_peer.record["ho"] == [], (
        r_ha_mid_no_peer.finals, r_ha_mid_no_peer.record,
    )

    r_ha_mid_with_peer = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A], hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("ha_start"),
        states=base_states(
            fan_a="on",
            run_state=mid_rec,
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [CLIMATE_A]})},
        ),
    )
    assert sends(r_ha_mid_with_peer, CLIMATE_A) == 0 and r_ha_mid_with_peer.final_attrs[CLIMATE_A]["fan_mode"] == "on", (
        r_ha_mid_with_peer.calls, r_ha_mid_with_peer.final_attrs,
    )
    assert r_ha_mid_with_peer.finals[FAN_A] == "off" and r_ha_mid_with_peer.record["f"] == [] and r_ha_mid_with_peer.record["ho"] == [], (
        r_ha_mid_with_peer.finals, r_ha_mid_with_peer.record,
    )
    assert len(r_ha_mid_with_peer.logs) == 1 and r_ha_mid_with_peer.logs[0]["level"] == "info", r_ha_mid_with_peer.logs

    # 58f. Unconditional final stop write persists stop_rec even when pre-write failed twice and stop_rec == stop_pre_rec (F2),
    # and keeps unresolved thermostats in ho while reset/peer-skipped ones leave ho.
    r_f2_pre_fail = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A, CLIMATE_B, CLIMATE_C], hvac_peer_states=[PEER_A]),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A, CLIMATE_B, CLIMATE_C], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{
                CLIMATE_A: climate_state("heat", "on"),
                CLIMATE_B: climate_state("unavailable"),
                CLIMATE_C: climate_state("heat", "on"),
                PEER_A: peer_entry({"h": [CLIMATE_C]}),
            },
        ),
        drop=dropped(RUN_STATE, 1, 2),
    )
    assert sends(r_f2_pre_fail, RUN_STATE, "input_text.set_value") == 3, r_f2_pre_fail.calls
    assert r_f2_pre_fail.final_attrs[CLIMATE_A]["fan_mode"] == "auto" and r_f2_pre_fail.final_attrs[CLIMATE_C]["fan_mode"] == "on", (
        r_f2_pre_fail.final_attrs,
    )
    assert r_f2_pre_fail.record["h"] == [] and r_f2_pre_fail.record["ho"] == [CLIMATE_B], r_f2_pre_fail.record
    assert len(r_f2_pre_fail.logs) == 3 and "failed to persist stop state" in r_f2_pre_fail.logs[0]["message"], (
        r_f2_pre_fail.logs,
    )

    r_f2_same_rec = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("unavailable"), PEER_A: peer_entry({"h": []})},
        ),
        drop=dropped(RUN_STATE, 1, 2),
    )
    assert sends(r_f2_same_rec, RUN_STATE, "input_text.set_value") == 3, r_f2_same_rec.calls
    assert r_f2_same_rec.record["h"] == [] and r_f2_same_rec.record["ho"] == [CLIMATE_A], r_f2_same_rec.record
    ok("CV-S8/S9: peer stop skips reset (info log), partial/last stop resets, write-first-read-second & bad peer fail-toward-reset verified")

    # 59. CV-S8: true E2E simultaneous stops of two blueprint instances -> at least one resets, neither leaves fan stuck on
    async def test_simultaneous_peer_stops(mode):
        bp_text = text.replace("verify_settle_s: 5", "verify_settle_s: 0.05")
        base_dt = _real_now(dt_util.UTC)
        sec_ts = int(base_dt.timestamp())
        _clock[0] = (base_dt, 0.0, time.monotonic())
        with tempfile.TemporaryDirectory(prefix="co2-sim-") as config:
            hass = core.HomeAssistant(config)
            core._hass.hass = hass
            hass.config.time_zone = "UTC"
            loader.async_setup(hass)
            await trigger_helper.async_setup(hass)

            t0 = sec_ts - 1805
            init_rec = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": t0, "a": t0, "u": t0 + 1800, "n": 0}
            init_states = base_states(
                co2="900",
                run_state=init_rec,
                **{
                    PEER_A: peer_entry(init_rec),
                    CLIMATE_A: climate_state("heat", "on", ts=t0),
                },
            )
            for entity_id, entry in init_states.items():
                state, attrs, ctx = entry[:3]
                ts = entry[3] if len(entry) > 3 and entry[3] is not None else fake_now().timestamp()
                hass.states.async_set(entity_id, state, attrs, context=ctx, timestamp=ts)
            hass.states.async_set(THIS, "on", {"id": SLUG}, context=Context(id="sim-1"), timestamp=fake_now().timestamp())
            hass.states.async_set("automation.example_peer_a", "on", {"id": "peer_a"}, context=Context(id="sim-2"), timestamp=fake_now().timestamp())
            await hass.async_block_till_done()

            cfg1 = hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A])
            cfg2 = hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], run_state=PEER_A, hvac_peer_states=[RUN_STATE])

            async def build_instance(cfg, name, this_e):
                bp = Blueprint(parse_yaml(bp_text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
                bp.validate()
                inst = {"id": name, "alias": name, "use_blueprint": {"path": "test.yaml", "input": cfg}}
                bound = BlueprintInputs(bp, inst)
                bound.validate()
                valid = PLATFORM_SCHEMA(bound.async_substitute())
                actions = await async_validate_actions_config(hass, valid["actions"])
                trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
                script = Script(hass, actions, name, "automation", script_mode=valid["mode"], max_runs=valid["max"])
                return valid, trigger_vars, script, this_e

            v1, tv1, s1, e1 = await build_instance(cfg1, "sim_inst_1", THIS)
            v2, tv2, s2, e2 = await build_instance(cfg2, "sim_inst_2", "automation.example_peer_a")

            async def on_call(service, target_e, cnt, hass_ref, call):
                if mode == "yield_inst1" and service == "set_value" and target_e == RUN_STATE:
                    await asyncio.sleep(0.02)

            rig = Rig(hass, lambda *a: False, on_call=on_call)
            rig.register()

            async def fire_stop(valid, tv, script, this_e):
                ctx = Context()
                vars_r = valid["variables"].async_render(hass, {**tv, "this": hass.states.get(this_e), "trigger": trig("run_end")})
                await script.async_run(vars_r, ctx)

            try:
                if mode == "skewed":
                    await fire_stop(v1, tv1, s1, e1)
                    await fire_stop(v2, tv2, s2, e2)
                else:
                    await asyncio.gather(fire_stop(v1, tv1, s1, e1), fire_stop(v2, tv2, s2, e2))
                await hass.async_block_till_done()

                assert hass.states.get(CLIMATE_A).attributes["fan_mode"] == "auto", hass.states.get(CLIMATE_A).attributes
                expected_resets = 1 if mode == "skewed" else 1
                assert sends(rig.res, CLIMATE_A, "climate.set_fan_mode") >= expected_resets, rig.res.calls
                if mode == "skewed":
                    assert sends(rig.res, CLIMATE_A, "climate.set_fan_mode") == 1, rig.res.calls
                    assert any(log["level"] == "info" for log in rig.res.logs), rig.res.logs
                r1 = json.loads(hass.states.get(RUN_STATE).state)
                r2 = json.loads(hass.states.get(PEER_A).state)
                assert r1["h"] == [] and r1["ho"] == [] and r2["h"] == [] and r2["ho"] == [], (r1, r2)
                assert all(log["level"] != "warning" for log in rig.res.logs), rig.res.logs
            finally:
                _clock[0] = None
                await s1.async_stop()
                await s2.async_stop()
                await hass.async_stop()

    await test_simultaneous_peer_stops("concurrent")
    await test_simultaneous_peer_stops("yield_inst1")
    await test_simultaneous_peer_stops("skewed")
    ok("CV-S8: simultaneous stops of two shared instances always reset thermostat (at least one resets, both h=[]/ho=[])")

    # 60. CV-S10 / CV-S11: external change drops own h; ho pending-reset & CV-R1/R2 restart-stop paths honor peer h
    now_ts = int(_real_now().timestamp())
    # 60a. CV-S10: external fan_mode=auto drops own h even while peer h still lists CLIMATE_A
    r_s10_drop = await run(
        text,
        peer_cfg_one,
        trig("hvac_fan_change", CLIMATE_A, frm="heat", to="heat", frm_attrs={"fan_mode": "on"}, to_attrs={"fan_mode": "auto"}),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 100, "a": now_ts - 100, "u": now_ts + 1700, "n": 0},
            **{CLIMATE_A: climate_state("heat", "auto"), PEER_A: peer_entry({"h": [CLIMATE_A]}), PEER_B: peer_entry("")},
        ),
    )
    assert sends(r_s10_drop, CLIMATE_A) == 0 and r_s10_drop.record["h"] == [] and r_s10_drop.record["n"] >= now_ts + 1790, (
        r_s10_drop.calls, r_s10_drop.record,
    )

    # 60b. CV-S11: ho resolution via hvac_fan_change drops when peer h lists thermostat (no reset, info log)
    rec_ho_only = {"f": [], "o": [], "h": [], "ho": [CLIMATE_A], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}
    r_ho_hfc_peer = await run(
        text,
        peer_cfg_one,
        trig("hvac_fan_change", CLIMATE_A, frm="unavailable", to="heat", frm_attrs={}, to_attrs={"fan_mode": "on"}),
        states=base_states(
            run_state=rec_ho_only,
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [CLIMATE_A]}), PEER_B: peer_entry("")},
        ),
    )
    assert sends(r_ho_hfc_peer, CLIMATE_A) == 0 and sends(r_ho_hfc_peer, PEER_A) == 0, r_ho_hfc_peer.calls
    assert r_ho_hfc_peer.final_attrs[CLIMATE_A]["fan_mode"] == "on" and r_ho_hfc_peer.record["ho"] == [], (
        r_ho_hfc_peer.final_attrs, r_ho_hfc_peer.record,
    )
    assert len(r_ho_hfc_peer.logs) == 1 and r_ho_hfc_peer.logs[0]["level"] == "info" and len(r_ho_hfc_peer.logbook) == 1, (
        r_ho_hfc_peer.logs, r_ho_hfc_peer.logbook,
    )

    # Peer ho-only or unparsable does NOT protect our ho -> hvac_fan_change resets CLIMATE_A to auto
    r_ho_hfc_reset = await run(
        text,
        peer_cfg_one,
        trig("hvac_fan_change", CLIMATE_A, frm="unavailable", to="heat", frm_attrs={}, to_attrs={"fan_mode": "on"}),
        states=base_states(
            run_state=rec_ho_only,
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [], "ho": [CLIMATE_A]}), PEER_B: peer_entry("bad-json")},
        ),
    )
    assert sends(r_ho_hfc_reset, CLIMATE_A, "climate.set_fan_mode") == 1 and r_ho_hfc_reset.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_ho_hfc_reset.calls, r_ho_hfc_reset.final_attrs,
    )
    assert r_ho_hfc_reset.record["ho"] == [] and r_ho_hfc_reset.logs == [], (r_ho_hfc_reset.record, r_ho_hfc_reset.logs)

    # 60c. CV-S11: ho resolution via ha_start & manual: peer-owned (on or unavailable) dropped without reset; unowned reset
    rec_ho_two = {"f": [], "o": [], "h": [], "ho": [CLIMATE_A, CLIMATE_B], "r": "co2", "s": now_ts - 2000, "a": now_ts - 2000, "u": now_ts - 200, "n": now_ts + 1600}
    for ho_trig, is_man in ((trig("ha_start"), False), (None, True)):
        r_ho_ha_peer = await run(
            text,
            hvac_inputs(in_window=False, hvac_fans=[CLIMATE_A, CLIMATE_B], hvac_peer_states=[PEER_A]),
            ho_trig,
            states=base_states(
                co2="700",
                run_state=rec_ho_two,
                **{
                    CLIMATE_A: climate_state("heat", "on"),
                    CLIMATE_B: climate_state("heat", "on"),
                    PEER_A: peer_entry({"h": [CLIMATE_A]}),
                },
            ),
            manual=is_man,
            skip_conditions=is_man,
        )
        assert sends(r_ho_ha_peer, CLIMATE_A) == 0 and sends(r_ho_ha_peer, CLIMATE_B, "climate.set_fan_mode") == 1, (
            ho_trig, r_ho_ha_peer.calls,
        )
        assert r_ho_ha_peer.final_attrs[CLIMATE_A]["fan_mode"] == "on" and r_ho_ha_peer.final_attrs[CLIMATE_B]["fan_mode"] == "auto", (
            r_ho_ha_peer.final_attrs,
        )
        assert r_ho_ha_peer.record["ho"] == [] and len(r_ho_ha_peer.logs) == 1 and r_ho_ha_peer.logs[0]["level"] == "info", (
            r_ho_ha_peer.record, r_ho_ha_peer.logs,
        )

    # Unavailable thermostat in ho that is listed in peer h is also dropped from ho cleanly
    r_ho_unav_peer = await run(
        text,
        hvac_inputs(in_window=False, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("ha_start"),
        states=base_states(
            co2="700",
            run_state=rec_ho_only,
            **{CLIMATE_A: climate_state("unavailable"), PEER_A: peer_entry({"h": [CLIMATE_A]})},
        ),
    )
    assert r_ho_unav_peer.record["ho"] == [] and len(r_ho_unav_peer.logs) == 1 and r_ho_unav_peer.logs[0]["level"] == "info", (
        r_ho_unav_peer.record, r_ho_unav_peer.logs,
    )

    # ha_start with ho=[CLIMATE_A] (peer-owned, on_mode) AND CO2 high -> drops ho AND joins h in same run!
    r_ho_then_join = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        trig("ha_start"),
        states=base_states(
            co2="1150",
            run_state={"f": [], "o": [], "h": [], "ho": [CLIMATE_A], "r": "co2", "s": now_ts - 4000, "a": now_ts - 4000, "u": now_ts - 2200, "n": now_ts - 400},
            **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [CLIMATE_A]})},
        ),
    )
    assert sends(r_ho_then_join, CLIMATE_A) == 0 and r_ho_then_join.record["ho"] == [] and r_ho_then_join.record["h"] == [CLIMATE_A], (
        r_ho_then_join.calls, r_ho_then_join.record,
    )

    # 60d. CV-S11: CV-R1 & CV-R2 restart-stop paths use CV-S8 (skip reset if peer h lists it, reset if not)
    r1_peer_cfg = open_inputs(fans=[], hvac_fans=[CLIMATE_A], with_co2_sensor=True, open_co2_floor=500, hvac_peer_states=[PEER_A])
    rec_r1_shared = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "open", "s": now_ts - 600, "a": now_ts - 600, "u": now_ts + 6600, "n": 0, "x": 0}
    r_r1_peer_skip = await run(
        text,
        r1_peer_cfg,
        cold_start_trig,
        states=base_states(co2="450", run_state=rec_r1_shared, **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [CLIMATE_A]}), WIN_A: ("on", {}, None)}),
    )
    assert sends(r_r1_peer_skip, CLIMATE_A) == 0 and r_r1_peer_skip.final_attrs[CLIMATE_A]["fan_mode"] == "on", r_r1_peer_skip.calls
    assert r_r1_peer_skip.record["h"] == [] and r_r1_peer_skip.record["x"] == 0 and r_r1_peer_skip.logs[0]["level"] == "info", (
        r_r1_peer_skip.record, r_r1_peer_skip.logs,
    )

    r_r1_peer_reset = await run(
        text,
        r1_peer_cfg,
        cold_start_trig,
        states=base_states(co2="450", run_state=rec_r1_shared, **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": []}), WIN_A: ("on", {}, None)}),
    )
    assert sends(r_r1_peer_reset, CLIMATE_A, "climate.set_fan_mode") == 1 and r_r1_peer_reset.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_r1_peer_reset.calls, r_r1_peer_reset.final_attrs,
    )

    rec_r2_shared = {"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 700, "a": now_ts - 700, "u": now_ts + 1100, "n": 0}
    r_r2_peer_skip = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        reload_trig,
        states=base_states(co2="750", run_state=rec_r2_shared, **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry({"h": [CLIMATE_A]})}),
    )
    assert sends(r_r2_peer_skip, CLIMATE_A) == 0 and r_r2_peer_skip.record["h"] == [] and r_r2_peer_skip.logs[0]["level"] == "info", (
        r_r2_peer_skip.calls, r_r2_peer_skip.record, r_r2_peer_skip.logs,
    )

    r_r2_peer_reset = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[PEER_A]),
        None,
        states=base_states(co2="750", run_state=rec_r2_shared, **{CLIMATE_A: climate_state("heat", "on"), PEER_A: peer_entry("unavailable")}),
        manual=True,
        skip_conditions=True,
    )
    assert sends(r_r2_peer_reset, CLIMATE_A, "climate.set_fan_mode") == 1 and r_r2_peer_reset.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_r2_peer_reset.calls, r_r2_peer_reset.final_attrs,
    )
    ok("CV-S10/S11: hvac_fan_change drop unchanged, ho resolution & CV-R1/R2 restart stops skip reset when peer owns thermostat")

    # 61. CV-S6 / CV-S12: hvac_peer_states: [] leaves 1.3.0 behaviour & record keys unchanged; 2x50-char record <= 255
    now_ts = int(_real_now().timestamp())
    r_empty_peers_start = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A, CLIMATE_B], hvac_peer_states=[]),
        trig("co2_high", CO2),
        states=base_states(
            co2="1100",
            **{CLIMATE_A: climate_state("heat", "auto"), CLIMATE_B: climate_state("heat", "on")},
        ),
    )
    assert sends(r_empty_peers_start, CLIMATE_A, "climate.set_fan_mode") == 1 and sends(r_empty_peers_start, CLIMATE_B) == 0, (
        r_empty_peers_start.calls,
    )
    assert r_empty_peers_start.record["h"] == [CLIMATE_A] and set(r_empty_peers_start.record.keys()) == {"f", "o", "h", "ho", "r", "s", "a", "u", "n"}, (
        r_empty_peers_start.record,
    )

    # Empty hvac_peer_states stop uses exact 1.3.0 single set_value write path
    r_empty_peers_stop = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[]),
        trig("run_end"),
        states=base_states(
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1805, "a": now_ts - 1805, "u": now_ts - 5, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on")},
        ),
    )
    assert sends(r_empty_peers_stop, RUN_STATE, "input_text.set_value") == 1 and r_empty_peers_stop.final_attrs[CLIMATE_A]["fan_mode"] == "auto", (
        r_empty_peers_stop.calls, r_empty_peers_stop.final_attrs,
    )

    # 2 x 50-char thermostats joined via hvac_peer_states still fit <= 255 with unchanged keys
    r_peer_50 = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[clim50_1, clim50_2], hvac_peer_states=[PEER_A, PEER_B]),
        trig("co2_high", CO2),
        states=base_states(
            co2="1100",
            **{
                clim50_1: climate_state("heat", "on"),
                clim50_2: climate_state("heat", "on"),
                PEER_A: peer_entry({"h": [clim50_1, clim50_2]}),
                PEER_B: peer_entry(""),
            },
        ),
    )
    raw_peer_50 = json.dumps(r_peer_50.record, separators=(",", ":"))
    assert len(raw_peer_50) <= 255 and set(r_peer_50.record["h"]) == {clim50_1, clim50_2}, (len(raw_peer_50), r_peer_50.record)
    assert set(r_peer_50.record.keys()) == {"f", "o", "h", "ho", "r", "s", "a", "u", "n"}, r_peer_50.record

    # Extend-only runs (all owned devices already on) still log Extended (sched...) and extend u
    r_hvac_ext_only = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[CLIMATE_A], hvac_peer_states=[]),
        trig("schedule"),
        states=base_states(
            co2="900",
            run_state={"f": [], "o": [], "h": [CLIMATE_A], "ho": [], "r": "co2", "s": now_ts - 1500, "a": now_ts - 1500, "u": now_ts + 300, "n": 0},
            **{CLIMATE_A: climate_state("heat", "on")},
        ),
    )
    assert [c for c in r_hvac_ext_only.calls if c[0] != "input_text.set_value"] == [], r_hvac_ext_only.calls
    assert r_hvac_ext_only.record["u"] >= now_ts + 1790 and r_hvac_ext_only.record["r"] == "sched", r_hvac_ext_only.record
    assert len(r_hvac_ext_only.logbook) == 1 and r_hvac_ext_only.logbook[0]["message"].startswith("Extended (sched"), (
        r_hvac_ext_only.logbook,
    )
    assert r_hvac_ext_only.logbook[0]["message"] == f"Extended (sched, CO2 900 ppm): HVAC fan_mode=on: {CLIMATE_A}", (
        r_hvac_ext_only.logbook,
    )
    assert r_hvac_ext_only.stop == "{{ 'Extended' if rec_active else 'Started' }} ventilation ({{ start_reason }}).", r_hvac_ext_only.stop

    r_fan_ext_only = await run(
        text,
        full_inputs(in_window=True, fans=[FAN_A]),
        trig("schedule"),
        states=base_states(
            co2="900",
            fan_a="on",
            run_state={"f": [FAN_A], "o": [], "r": "co2", "s": now_ts - 1500, "a": now_ts - 1500, "u": now_ts + 300, "n": 0},
        ),
    )
    assert [c for c in r_fan_ext_only.calls if c[0] != "input_text.set_value"] == [], r_fan_ext_only.calls
    assert r_fan_ext_only.record["u"] >= now_ts + 1790 and r_fan_ext_only.record["r"] == "sched", r_fan_ext_only.record
    assert len(r_fan_ext_only.logbook) == 1 and r_fan_ext_only.logbook[0]["message"].startswith("Extended (sched"), (
        r_fan_ext_only.logbook,
    )
    assert r_fan_ext_only.logbook[0]["message"] == f"Extended (sched, CO2 900 ppm): {FAN_A}", (
        r_fan_ext_only.logbook,
    )
    assert r_fan_ext_only.stop == "{{ 'Extended' if rec_active else 'Started' }} ventilation ({{ start_reason }}).", r_fan_ext_only.stop
    ok("CV-S6/S12: empty hvac_peer_states preserves 1.3.0 behavior & record keys, and 2x50-char shared record <= 255")

    await peer_join_cases(text, ok)

    await day_profile_cases(text, now_ts, ok)

    print(f"{count} scenario groups passed")


async def _day_only():
    text = (ROOT / SOURCE).read_text()
    print(f"Home Assistant {HA_VERSION} (day-profile cases only)", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    await day_profile_cases(text, int(_real_now().timestamp()), ok)
    print(f"{count} scenario groups passed")


# 61. hb#131 / hb#132: shared-HVAC peer-join race + cooldown-0 guard.
#
# N-instance rig: every instance shares one thermostat (PJ_T); ordering comes
# from asyncio.Event hooks in the service handlers, never sleeps. Each case is
# its own async function so --peer-join-only can run them one by one against
# any blueprint file. Fresh now per case. All entities are placeholders.
PJ_RS_A = RUN_STATE
PJ_RS_B = PEER_A
PJ_RS_C = PEER_B
PJ_THIS_A = THIS
PJ_THIS_B = "automation.example_peer_a"
PJ_THIS_C = "automation.example_peer_b"
PJ_CO2_A = CO2
PJ_CO2_B = "sensor.example_co2_b"
PJ_CO2_C = "sensor.example_co2_c"
PJ_T = CLIMATE_A


def pj_cfg(rs, peer_rss, co2, *, in_window=True, day=False, fans=(), hvac_fans=None, **extra):
    kw = dict(fans=list(fans), run_state=rs, hvac_peer_states=list(peer_rss), co2_sensor=co2)
    if day:
        kw.update(
            co2_on_threshold=900,
            co2_off_threshold=700,
            day_profile_enabled=True,
            day_co2_on_threshold=1000,
            day_co2_on_for={"hours": 0, "minutes": 10, "seconds": 0},
            day_co2_off_threshold=800,
            day_co2_off_for={"hours": 0, "minutes": 5, "seconds": 0},
            day_min_run={"hours": 0, "minutes": 10, "seconds": 0},
            day_max_run={"hours": 0, "minutes": 30, "seconds": 0},
            day_cooldown={"hours": 0, "minutes": 30, "seconds": 0},
        )
    kw.update(extra)
    return full_inputs(in_window, hvac_fans=[PJ_T] if hvac_fans is None else hvac_fans, **kw)


def pj_rec(*, h=(), ho=(), f=(), o=(), r="co2", s=0, a=0, u=0, n=0):
    return {"f": list(f), "o": list(o), "h": list(h), "ho": list(ho), "r": r, "s": s, "a": a, "u": u, "n": n}


def pj_is_prewrite(rs_stop, e, val):
    try:
        d = json.loads(val)
    except ValueError:
        return False
    return e == rs_stop and d.get("h") == [] and PJ_T in (d.get("ho") or [])


def pj_is_claim(starter_rss, e, val):
    try:
        d = json.loads(val)
    except ValueError:
        return False
    return e in starter_rss and PJ_T in (d.get("h") or [])


def pj_ev(env, name):
    return env["events"].setdefault(name, asyncio.Event())


async def pj_first_of(*aws):
    tasks = [asyncio.ensure_future(a) for a in aws]
    done, pend = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for p in pend:
        p.cancel()


def pj_hook_order(rs_stop, starters, hold_reset=False, extra=None):
    """Starters render after the stopper's pre-write; claims land after its peer read.

    starters: list of (key, rs, trig_id). Claims are held until the stopper
    attempts its first reset (seen in the before-hook, so a skipped apply
    still releases them). With hold_reset, the reset itself is held until every
    starter reached its claim, so it lands while the joiner is waiting;
    extra(env) runs just before the reset is applied.
    """
    starter_rss = [rs for _, rs, _ in starters]

    def hook(kind, e, n, val, env):
        if kind == "set_value_after" and pj_is_prewrite(rs_stop, e, val):
            for key, rs, tid in starters:
                env["spawn"](key, tid)
            new_tasks = env["tasks"][-len(starters):]
            env["pj_order_tasks"] = new_tasks

            async def release():
                async def one(rs, task):
                    await pj_first_of(pj_ev(env, "pj_claim_" + rs).wait(), asyncio.shield(task))

                await asyncio.gather(*[one(rs, t) for (_, rs, _), t in zip(starters, new_tasks)])

            return release()
        if kind == "set_value_before" and pj_is_claim(starter_rss, e, val):
            pj_ev(env, "pj_claim_" + e).set()
            return pj_ev(env, "a_reset_seen").wait()
        if kind == "set_fan_mode_before" and val == "auto":
            seen_ev = pj_ev(env, "a_reset_seen")
            first = not seen_ev.is_set()
            seen_ev.set()
            if hold_reset and first:

                async def wait_then():
                    tasks = env.get("pj_order_tasks", [])
                    names = ["pj_claim_" + rs for _, rs, _ in starters]
                    await pj_first_of(*([pj_ev(env, nm).wait() for nm in names] + [asyncio.shield(t) for t in tasks]))
                    for _ in range(20):
                        await asyncio.sleep(0)
                    if extra:
                        extra(env)

                return wait_then()
        if kind == "set_value_after" and pj_is_claim(starter_rss, e, val):
            pj_ev(env, "pj_claimed_" + e).set()
        return None

    return hook


def pj_hook_order_y(rs_stop, starters):
    """Starters render after the stopper's pre-write; the stopper is released
    only after every starter's claim has landed, so it sees the claims and
    skips its reset."""
    starter_rss = [rs for _, rs, _ in starters]

    def hook(kind, e, n, val, env):
        if kind == "set_value_after" and pj_is_prewrite(rs_stop, e, val):
            for key, rs, tid in starters:
                env["spawn"](key, tid)
            new_tasks = env["tasks"][-len(starters):]

            async def release():
                async def one(rs, task):
                    await pj_first_of(pj_ev(env, "pj_claimed_" + rs).wait(), asyncio.shield(task))

                await asyncio.gather(*[one(rs, t) for (_, rs, _), t in zip(starters, new_tasks)])

            return release()
        if kind == "set_value_after" and pj_is_claim(starter_rss, e, val):
            pj_ev(env, "pj_claimed_" + e).set()
        return None

    return hook


def pj_hook_stale(rs_b, trig_a):
    """Starter renders before the stopper's pre-write; its claim lands only
    after the stopper fully finished."""

    def hook(kind, e, n, val, env):
        if kind == "set_value_before" and e == rs_b and n == 1:
            return env["dispatch"]("A", {"trigger": trig(trig_a)})
        return None

    return hook


def pj_hook_p6b():
    """P6b: two concurrent stoppers (A, C) + one starter (B), ordered by events.

    Forced order (recorded in env["order"]):
      pre_A -> spawn_C -> pre_C -> spawn_B -> attempt_1/attempt_2
      -> claim_B -> release_1/release_2 -> resets apply.
    - C is spawned from A's pre-write after-hook; B from the second
      pre-write after-hook. Neither stopper reads a peer that is still
      active (A and C list only B as peer, and B is idle until its claim),
      so both reads deterministically decide "reset".
    - Each stopper's first reset is applied only after B's claim write
      lands (fixed blueprint) or B's run finishes claimless (1.5.0).
    - B's claim write is held until both stoppers attempted their first
      reset. The attempt follows the peer read in the same action run with
      no awaits in between, so the claim lands after both reads. The
      snapshot at claim time (fan still on, both ho listing the
      thermostat) therefore matches what B's join check rendered: no
      reset was applied before B rendered, because resets stay blocked
      until the claim lands or B finishes.
    No sleeps order anything; every wait is an asyncio.Event or a task.
    The wait_for guards (30 s) only turn a real hang into a failure.
    """

    def hook(kind, e, n, val, env):
        order = env.setdefault("order", [])
        if kind == "set_value_after" and (
            pj_is_prewrite(PJ_RS_A, e, val) or pj_is_prewrite(PJ_RS_C, e, val)
        ):
            if pj_is_prewrite(PJ_RS_A, e, val) and "pre_A" not in order:
                order.append("pre_A")
            if pj_is_prewrite(PJ_RS_C, e, val) and "pre_C" not in order:
                order.append("pre_C")
            # Record each spawn BEFORE calling env["spawn"]: the mock starts a
            # spawned task eagerly inside that call, so a nested hook execution
            # runs before this one resumes and must see the spawn as done.
            if "pre_A" in order and "spawn_C" not in order:
                order.append("spawn_C")
                env["spawn"]("C", "run_end")
            if "pre_A" in order and "pre_C" in order and "spawn_B" not in order:
                order.append("spawn_B")
                before = len(env["tasks"])
                env["spawn"]("B", "cooldown_end")
                env["pj_b_task"] = env["tasks"][before]
                pj_ev(env, "b_spawned").set()
            return None
        if kind == "set_value_before" and pj_is_claim([PJ_RS_B], e, val):
            if env.get("claim_gated"):
                return None
            env["claim_gated"] = True

            async def wait_attempts():
                await asyncio.wait_for(pj_ev(env, "attempt_1").wait(), 30)
                await asyncio.wait_for(pj_ev(env, "attempt_2").wait(), 30)
                env["claim_fan"] = env["hass"].states.get(PJ_T).attributes.get("fan_mode")
                env["claim_ho"] = {
                    rs: env["hass"].states.get(rs).state for rs in (PJ_RS_A, PJ_RS_C)
                }
                order.append("claim_before_B")

            return wait_attempts()
        if kind == "set_value_after" and pj_is_claim([PJ_RS_B], e, val):
            pj_ev(env, "claim_seen").set()
            if "claim_after_B" not in order:
                order.append("claim_after_B")
            return None
        if kind == "set_fan_mode_before" and val == "auto":
            tag = len([o for o in order if o.startswith("attempt_")]) + 1
            order.append(f"attempt_{tag}")
            pj_ev(env, f"attempt_{tag}").set()

            async def wait_release(tag=tag):
                await asyncio.wait_for(pj_ev(env, "b_spawned").wait(), 30)
                await pj_first_of(
                    pj_ev(env, "claim_seen").wait(),
                    asyncio.shield(env["pj_b_task"]),
                )
                order.append(f"release_{tag}")

            return wait_release()
        return None

    return hook


def pj_extra_override(env):
    env["hass"].states.async_set(OVERRIDE, "on", {})


def pj_extra_blocker(env):
    env["hass"].states.async_set(BLOCKER_A, "on", {})


def pj_extra_circulate(env):
    hass = env["hass"]
    attrs = dict(hass.states.get(PJ_T).attributes)
    attrs["fan_mode"] = "circulate"
    hass.states.async_set(PJ_T, "heat", attrs)
    env["skip_apply"] = True


async def pj_world(text, *, instances, fan_mode="on", extra_states=None, first, second=None, rest=(), hook=None, settle=0.05):
    """Run N blueprint instances sharing PJ_T with event-ordered hooks.

    instances: list of dicts with key/cfg/rs/co2/co2val/this/rec.
    Returns fan_mode, per-key records, service calls, logs, logbook and a
    context-id -> instance-key owner map.
    """
    text = text.replace("verify_settle_s: 5", f"verify_settle_s: {settle}")
    _clock[0] = (_real_now(dt_util.UTC), 0.0, time.monotonic())
    with tempfile.TemporaryDirectory(prefix="co2-pj-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)
        now = fake_now().timestamp()
        st = base_states(co2="0")
        st.pop(RUN_STATE)
        st[PJ_T] = climate_state("heat", fan_mode)
        for inst in instances:
            st[inst["rs"]] = (json.dumps(inst["rec"], separators=(",", ":")), {"max": 255}, None)
            st[inst["co2"]] = (str(inst["co2val"]), {"device_class": "carbon_dioxide", "unit_of_measurement": "ppm"}, None)
            st[inst["this"]] = ("on", {"id": inst["key"]}, None)
        for e, entry in (extra_states or {}).items():
            st[e] = entry
        for e, entry in st.items():
            s, attrs, ctx = entry[:3]
            ts = entry[3] if len(entry) > 3 and entry[3] is not None else now
            hass.states.async_set(e, s, attrs, context=ctx, timestamp=ts)
        await hass.async_block_till_done()

        insts = {}
        for inst in instances:
            valid = expand(text, inst["cfg"])
            actions = await async_validate_actions_config(hass, valid["actions"])
            conds = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
            insts[inst["key"]] = dict(
                valid=valid,
                tv=valid["trigger_variables"].async_render(hass, {}, limited=True),
                cond=await condition_helper.async_conditions_from_config(hass, conds, None, "co2-pj-" + inst["key"]),
                script=Script(hass, actions, "co2-pj-" + inst["key"], "automation", script_mode=valid["mode"], max_runs=valid["max"]),
                this=inst["this"],
                triggers=await async_validate_trigger_config(hass, valid["triggers"]),
            )
        tasks = []
        env = {"events": {}, "tasks": tasks, "hass": hass, "skip_apply": False}
        owners = {}
        calls = []
        logs = []
        logbook = []

        async def dispatch(key, run_variables):
            i = insts[key]
            ctx = Context()
            owners[ctx.id] = key
            v = i["valid"]["variables"].async_render(hass, {**i["tv"], "this": hass.states.get(i["this"]), **run_variables})
            if not i["cond"](v):
                return "cond-fail"
            script_mod.script_stack_cv.set([])
            await i["script"].async_run(v, ctx)
            return "ok"

        counts = {}

        async def set_value(call):
            val = str(call.data["value"])
            e = call.data["entity_id"]
            e = e if isinstance(e, str) else e[0]
            counts[e] = counts.get(e, 0) + 1
            act = hook("set_value_before", e, counts[e], val, env) if hook else None
            if act:
                await act
            calls.append(("input_text.set_value", e, val, call.context.id))
            s0 = hass.states.get(e)
            hass.states.async_set(e, val, s0.attributes if s0 else {}, context=call.context)
            act = hook("set_value_after", e, counts[e], val, env) if hook else None
            if act:
                await act

        async def set_fan_mode(call):
            fm = str(call.data["fan_mode"])
            e = call.data["entity_id"]
            e = e if isinstance(e, str) else e[0]
            calls.append(("climate.set_fan_mode", e, fm, call.context.id))
            act = hook("set_fan_mode_before", e, 0, fm, env) if hook else None
            if act:
                await act
            if env["skip_apply"]:
                return
            s0 = hass.states.get(e)
            attrs = dict(s0.attributes)
            attrs["fan_mode"] = fm
            hass.states.async_set(e, s0.state if s0 else "heat", attrs, context=call.context)
            pj_ev(env, "fan_" + fm).set()

        async def noop(call):
            pass

        async def sys_log(call):
            logs.append(dict(call.data))

        async def lb_log(call):
            logbook.append(dict(call.data))

        hass.services.async_register("input_text", "set_value", set_value)
        hass.services.async_register("climate", "set_fan_mode", set_fan_mode)
        hass.services.async_register("system_log", "write", sys_log)
        hass.services.async_register("logbook", "log", lb_log)
        hass.services.async_register("homeassistant", "turn_on", noop)
        hass.services.async_register("homeassistant", "turn_off", noop)

        unsubs = []
        for inst in instances:
            key = inst["key"]

            async def on_trig(run_variables, context=None, key=key):
                if run_variables.get("trigger", {}).get("id") == "hvac_fan_change":
                    tasks.append(hass.async_create_task(dispatch(key, run_variables)))

            unsubs.append(await async_initialize_triggers(
                hass, insts[key]["triggers"], on_trig, "automation", "co2-pj-trig-" + key, lambda *a, **kw: None,
                variables=insts[key]["tv"]))
        try:
            def spawn(key, tid):
                tasks.append(hass.async_create_task(dispatch(key, {"trigger": trig(tid)})))

            env["spawn"] = spawn
            env["dispatch"] = dispatch
            await dispatch(first[0], {"trigger": trig(first[1])})
            if second:
                await dispatch(second[0], {"trigger": trig(second[1])})
            for key, tid in rest:
                await dispatch(key, {"trigger": trig(tid)})
            for _ in range(12):
                if tasks:
                    pending = list(tasks)
                    tasks.clear()
                    await asyncio.gather(*pending)
                await hass.async_block_till_done()
            recs = {}
            for inst in instances:
                raw = hass.states.get(inst["rs"]).state or "{}"
                try:
                    recs[inst["key"]] = json.loads(raw) if raw.startswith("{") else {}
                except ValueError:
                    recs[inst["key"]] = {}
            return {
                "fan_mode": hass.states.get(PJ_T).attributes["fan_mode"],
                "recs": recs,
                "calls": calls,
                "logs": logs,
                "logbook": logbook,
                "owners": owners,
                "order": list(env.get("order", [])),
                "claim_fan": env.get("claim_fan"),
                "claim_ho": dict(env.get("claim_ho", {})),
            }
        finally:
            for u in unsubs:
                if u:
                    u()
            _clock[0] = None
            for i in insts.values():
                await i["script"].async_stop()
            await hass.async_stop()


def pj_sends(out, key, mode):
    return [c for c in out["calls"] if c[0] == "climate.set_fan_mode" and c[2] == mode and out["owners"].get(c[3]) == key]


def pj_writes(out, rs):
    return [c for c in out["calls"] if c[0] == "input_text.set_value" and c[1] == rs]


def pj_info_logs(out):
    return [log for log in out["logs"] if log.get("level") == "info"]


async def pj_p1(text):
    """P1 (C1x): run_end A + cooldown_end B, claim lands after A's peer read."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end")]),
    )
    ra, rb = out["recs"]["A"], out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert ra["h"] == [] and ra["ho"] == [], ra
    assert len(pj_sends(out, "A", "auto")) == 1 and len(pj_sends(out, "B", "on")) == 1, out["calls"]


async def pj_p2(text):
    """P2 (C1y): claim lands before A's peer read; A skips the reset."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order_y(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end")]),
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert [c for c in out["calls"] if c[0] == "climate.set_fan_mode"] == [], out["calls"]
    assert len(pj_info_logs(out)) == 1, out["logs"]


async def pj_p3(text):
    """P3 (C3): day profile window_end boundary; A day stop + B start."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1200, a=now - 1200, u=now + 3000)
    rec_b = pj_rec(s=now - 9000, a=now - 9000, u=now - 7000, n=now - 6000)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A, day=True, in_window=False), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B, day=True, in_window=False), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "window_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "window_end")]),
    )
    ra, rb = out["recs"]["A"], out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert ra["h"] == [] and ra["ho"] == [], ra
    assert len(pj_sends(out, "A", "auto")) == 1 and len(pj_sends(out, "B", "on")) == 1, out["calls"]


async def pj_p4(text):
    """P4 (C2): stale read; B rendered before A's pre-write, claim lands after A's stop."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("B", "cooldown_end"),
        hook=pj_hook_stale(PJ_RS_B, "run_end"),
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert not any("Stopped (external HVAC fan change" in e.get("message", "") for e in out["logbook"]), out["logbook"]
    assert len(pj_sends(out, "A", "auto")) == 1 and len(pj_sends(out, "B", "on")) == 1, out["calls"]


async def pj_p5(text):
    """P5 (C4): thermostat lag; A's reset lands while B is waiting."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end")], hold_reset=True),
    )
    ra, rb = out["recs"]["A"], out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert ra["ho"] == [], ra
    assert 1 <= len(pj_sends(out, "A", "auto")) <= 2 and 1 <= len(pj_sends(out, "B", "on")) <= 2, out["calls"]


async def pj_p6(text):
    """P6: A stops; B and C start in P1 order; both end owning."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    rec_c = pj_rec(s=now - 5000, a=now - 5000, u=now - 2300, n=now - 6)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B, PJ_RS_C], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
            dict(key="C", cfg=pj_cfg(PJ_RS_C, [PJ_RS_A], PJ_CO2_C), rs=PJ_RS_C, co2=PJ_CO2_C, co2val=1150, this=PJ_THIS_C, rec=rec_c),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end"), ("C", PJ_RS_C, "cooldown_end")]),
    )
    ra, rb, rc = out["recs"]["A"], out["recs"]["B"], out["recs"]["C"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert rc["h"] == [PJ_T] and rc["n"] == rec_c["n"], rc
    assert ra["h"] == [] and ra["ho"] == [], ra
    assert len(pj_sends(out, "A", "auto")) == 1, out["calls"]
    assert len(pj_sends(out, "B", "on")) == 1 and len(pj_sends(out, "C", "on")) <= 1, out["calls"]


async def pj_p6b(text):
    """P6b: A and C stop concurrently while B starts; B ends owning with on.

    Truly concurrent: A is dispatched, C is spawned from A's pre-write and
    B from the second pre-write (pj_hook_p6b). B's claim write lands only
    after both stoppers read peers' h (gated on both reset attempts); the
    resets are applied only after the claim lands. On 1.5.0 B never claims
    (no peer h, ho ignored), so the fan ends at off_mode and this fails.
    """
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_c = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="C", cfg=pj_cfg(PJ_RS_C, [PJ_RS_B], PJ_CO2_C), rs=PJ_RS_C, co2=PJ_CO2_C, co2val=700, this=PJ_THIS_C, rec=rec_c),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A, PJ_RS_C], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_p6b(),
    )
    ra, rb, rc = out["recs"]["A"], out["recs"]["B"], out["recs"]["C"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert ra["h"] == [] and ra["ho"] == [], ra
    assert rc["h"] == [] and rc["ho"] == [], rc
    assert len(pj_sends(out, "A", "auto")) == 1 and len(pj_sends(out, "C", "auto")) == 1, out["calls"]
    assert 1 <= len(pj_sends(out, "B", "on")) <= 2, out["calls"]
    order = out["order"]
    assert order.index("pre_A") < order.index("spawn_C") < order.index("pre_C") < order.index("spawn_B"), order
    assert order.index("attempt_1") < order.index("claim_after_B"), order
    assert order.index("attempt_2") < order.index("claim_after_B"), order
    assert order.index("claim_after_B") < order.index("release_1"), order
    assert order.index("claim_after_B") < order.index("release_2"), order
    assert out["claim_fan"] == "on", out
    for rs in (PJ_RS_A, PJ_RS_C):
        assert PJ_T in json.loads(out["claim_ho"][rs]).get("ho", []), out["claim_ho"]


async def pj_p6b_seq(text):
    """P6b-seq (guard): B claims first, then each stopper sees it and skips."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_c = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="C", cfg=pj_cfg(PJ_RS_C, [PJ_RS_B], PJ_CO2_C), rs=PJ_RS_C, co2=PJ_CO2_C, co2val=700, this=PJ_THIS_C, rec=rec_c),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A, PJ_RS_C], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("B", "cooldown_end"),
        rest=[("A", "run_end"), ("C", "run_end")],
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], rb
    assert [c for c in out["calls"] if c[0] == "climate.set_fan_mode"] == [], out["calls"]


async def pj_p7(text):
    """P7: B start trigger co2_high_day (day) and co2_high (night) inside A's stop."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    for day, b_trig in ((True, "co2_high_day"), (False, "co2_high")):
        out = await pj_world(
            text,
            instances=[
                dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A, day=day, in_window=not day), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
                dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B, day=day, in_window=not day), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
            ],
            first=("A", "run_end"),
            hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, b_trig)]),
        )
        ra, rb = out["recs"]["A"], out["recs"]["B"]
        assert out["fan_mode"] == "on", (day, out["fan_mode"])
        assert rb["h"] == [PJ_T] and rb["n"] == rec_b["n"], (day, rb)
        assert ra["h"] == [] and ra["ho"] == [], (day, ra)
        assert len(pj_sends(out, "A", "auto")) == 1 and len(pj_sends(out, "B", "on")) == 1, (day, out["calls"])


async def pj_n1(text):
    """N1 (guard): manual on with no peer h/ho is untouched, no record write."""
    r = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[PJ_T], hvac_peer_states=[PJ_RS_B]),
        trig("co2_high", PJ_CO2_A),
        states=base_states(
            co2="1150",
            run_state="",
            **{PJ_T: climate_state("heat", "on"), PJ_RS_B: ("", {"max": 255}, None)},
        ),
    )
    assert r.calls == [] and r.final_attrs[PJ_T]["fan_mode"] == "on", (r.calls, r.final_attrs)
    assert r.finals[PJ_RS_B] == "" and r.finals[RUN_STATE] == "", (r.finals.get(PJ_RS_B), r.finals.get(RUN_STATE))


async def pj_n2(text):
    """N2: peer ho-only, fan on, peer idle -> B joins after the bounded wait, no command; B's run_end resets it."""
    now = int(_real_now().timestamp())
    peer_ho = pj_rec(ho=[PJ_T], s=now - 2000, a=now - 2000, u=now - 200, n=now + 1600)
    r = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[PJ_T], hvac_peer_states=[PJ_RS_B]),
        trig("co2_high", CO2),
        states=base_states(
            co2="1150",
            **{PJ_T: climate_state("heat", "on"), PJ_RS_B: (json.dumps(peer_ho, separators=(",", ":")), {"max": 255}, None)},
        ),
    )
    assert r.record is not None and r.record["h"] == [PJ_T], (r.record, r.calls)
    assert sends(r, PJ_T, "climate.set_fan_mode") == 0, r.calls
    assert len(r.logbook) == 1 and "Started" in r.logbook[0]["message"] and PJ_T in r.logbook[0]["message"], r.logbook
    r_end = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[PJ_T], hvac_peer_states=[PJ_RS_B]),
        trig("run_end"),
        states=base_states(
            co2="900",
            run_state={**r.record, "u": now - 5},
            **{PJ_T: climate_state("heat", "on"), PJ_RS_B: (json.dumps(peer_ho, separators=(",", ":")), {"max": 255}, None)},
        ),
    )
    assert r_end.final_attrs[PJ_T]["fan_mode"] == "auto", r_end.final_attrs
    assert r_end.record["h"] == [] and r_end.record["ho"] == [], r_end.record
    assert sends(r_end, PJ_T, "climate.set_fan_mode") == 1, r_end.calls


async def pj_n3(text):
    """N3 (guard): override turns on during the wait -> no on send, record restored, fan stays off."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end")], hold_reset=True, extra=pj_extra_override),
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "auto", out["fan_mode"]
    assert rb["h"] == [] and rb["s"] == rec_b["s"] and rb["a"] == rec_b["a"] and rb["u"] == rec_b["u"] and rb["n"] == rec_b["n"], rb
    assert rb["o"] == rec_b["o"] and rb["ho"] == rec_b["ho"], rb
    assert [c for c in out["calls"] if c[0] == "climate.set_fan_mode" and c[2] == "on"] == [], out["calls"]
    assert len(pj_info_logs(out)) == 1, out["logs"]
    assert not any("Started" in e.get("message", "") for e in out["logbook"]), out["logbook"]


async def pj_n4(text):
    """N4 (guard): person sets a third mode during the wait -> B drops it, record restored, mode untouched."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end")], hold_reset=True, extra=pj_extra_circulate),
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "circulate", out["fan_mode"]
    assert rb["h"] == [] and rb["s"] == rec_b["s"] and rb["a"] == rec_b["a"] and rb["u"] == rec_b["u"] and rb["n"] == rec_b["n"], rb
    assert [c for c in out["calls"] if c[0] == "climate.set_fan_mode" and c[2] == "on"] == [], out["calls"]
    assert len(pj_sends(out, "A", "auto")) == 1, out["calls"]


async def pj_n5(text):
    """N5 (guard): blocker turns on during the wait -> as N3."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 5)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=1100, this=PJ_THIS_B, rec=rec_b),
        ],
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "cooldown_end")], hold_reset=True, extra=pj_extra_blocker),
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "auto", out["fan_mode"]
    assert rb["h"] == [] and rb["s"] == rec_b["s"] and rb["a"] == rec_b["a"] and rb["u"] == rec_b["u"] and rb["n"] == rec_b["n"], rb
    assert rb["o"] == rec_b["o"] and rb["ho"] == rec_b["ho"], rb
    assert [c for c in out["calls"] if c[0] == "climate.set_fan_mode" and c[2] == "on"] == [], out["calls"]
    assert len(pj_info_logs(out)) == 1, out["logs"]


async def pj_n6(text):
    """N6 (guard): hvac_peer_states [] -> no confirm step; write count and calls identical to 1.5.0."""
    now = int(_real_now().timestamp())
    # Plain HVAC start with no peers: one claim write, one on command.
    r_start = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[PJ_T], hvac_peer_states=[]),
        trig("co2_high", CO2),
        states=base_states(co2="1150", **{PJ_T: climate_state("heat", "auto")}),
    )
    assert r_start.record is not None and r_start.record["h"] == [PJ_T], (r_start.record, r_start.calls)
    assert len([c for c in r_start.calls if c[0] == "input_text.set_value"]) == 1, r_start.calls
    assert sends(r_start, PJ_T, "climate.set_fan_mode") == 1, r_start.calls
    # Peer-h join with no ho candidate: claim write only, no command, no confirm rewrite.
    r_join = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[PJ_T], hvac_peer_states=[PJ_RS_B]),
        trig("co2_high", CO2),
        states=base_states(
            co2="1150",
            **{PJ_T: climate_state("heat", "on"), PJ_RS_B: (json.dumps(pj_rec(h=[PJ_T], s=now - 300, a=now - 300, u=now + 1500), separators=(",", ":")), {"max": 255}, None)},
        ),
    )
    assert r_join.record is not None and r_join.record["h"] == [PJ_T], (r_join.record, r_join.calls)
    assert len([c for c in r_join.calls if c[0] == "input_text.set_value"]) == 1, r_join.calls
    assert sends(r_join, PJ_T, "climate.set_fan_mode") == 0, r_join.calls


async def pj_n7(text):
    """N7: extend path; an active sched run with exhaust fans joins a peer-ho thermostat."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(f=[FAN_A], r="sched", s=now - 600, a=now - 600, u=now + 1200)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B, fans=[FAN_A]), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=900, this=PJ_THIS_B, rec=rec_b),
        ],
        fan_mode="on",
        extra_states={FAN_A: ("on", {}, None)},
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "schedule")]),
    )
    ra, rb = out["recs"]["A"], out["recs"]["B"]
    assert out["fan_mode"] == "on", out["fan_mode"]
    assert rb["f"] == [FAN_A] and rb["h"] == [PJ_T], rb
    assert ra["h"] == [] and ra["ho"] == [], ra
    assert len(pj_sends(out, "B", "on")) == 1, out["calls"]


async def pj_n7_drop(text):
    """N7 drop case: the join drops but the run stays active (no idle rewrite)."""
    now = int(_real_now().timestamp())
    rec_a = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    rec_b = pj_rec(f=[FAN_A], r="sched", s=now - 600, a=now - 600, u=now + 1200)
    out = await pj_world(
        text,
        instances=[
            dict(key="A", cfg=pj_cfg(PJ_RS_A, [PJ_RS_B], PJ_CO2_A), rs=PJ_RS_A, co2=PJ_CO2_A, co2val=750, this=PJ_THIS_A, rec=rec_a),
            dict(key="B", cfg=pj_cfg(PJ_RS_B, [PJ_RS_A], PJ_CO2_B, fans=[FAN_A]), rs=PJ_RS_B, co2=PJ_CO2_B, co2val=900, this=PJ_THIS_B, rec=rec_b),
        ],
        fan_mode="on",
        extra_states={FAN_A: ("on", {}, None)},
        first=("A", "run_end"),
        hook=pj_hook_order(PJ_RS_A, [("B", PJ_RS_B, "schedule")], hold_reset=True, extra=pj_extra_circulate),
    )
    rb = out["recs"]["B"]
    assert out["fan_mode"] == "circulate", out["fan_mode"]
    assert rb["f"] == [FAN_A] and rb["h"] == [] and rb["r"] == "sched", rb
    assert not any("abandoned" in log.get("message", "") for log in out["logs"]), out["logs"]


async def pj_z1(text):
    """Z1: cooldown 0; run_end with CO2 high, then cooldown_end -> no start."""
    now = int(_real_now().timestamp())
    cfg0 = full_inputs(in_window=True, hvac_fans=[CLIMATE_A], cooldown={"hours": 0, "minutes": 0, "seconds": 0})
    rec_run = pj_rec(h=[PJ_T], s=now - 1900, a=now - 1900, u=now - 5)
    r_end = await run(
        text,
        cfg0,
        trig("run_end"),
        states=base_states(co2="1100", run_state=rec_run, **{PJ_T: climate_state("heat", "on")}),
    )
    assert r_end.final_attrs[PJ_T]["fan_mode"] == "auto", r_end.final_attrs
    assert r_end.record["h"] == [] and now <= r_end.record["n"] <= now + 600, r_end.record
    r_cd = await run(
        text,
        cfg0,
        trig("cooldown_end"),
        states=base_states(co2="1100", run_state=r_end.record, **{PJ_T: climate_state("heat", "auto")}),
    )
    assert r_cd.calls == [] and r_cd.record["h"] == [], (r_cd.calls, r_cd.record)
    assert r_cd.logbook == [], r_cd.logbook


async def pj_z2(text):
    """Z2 (guard): 30 min cooldown with expired n; cooldown_end starts."""
    now = int(_real_now().timestamp())
    rec_idle = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 3600)
    r = await run(
        text,
        hvac_inputs(in_window=True, hvac_fans=[PJ_T]),
        trig("cooldown_end"),
        states=base_states(co2="1100", run_state=rec_idle, **{PJ_T: climate_state("heat", "auto")}),
    )
    assert r.record is not None and r.record["h"] == [PJ_T], (r.record, r.calls)
    assert sends(r, PJ_T, "climate.set_fan_mode") == 1, r.calls


async def pj_z3(text):
    """Z3: day profile; day_cooldown 0 blocks cooldown_end by day, night cooldown allows it at night."""
    now = int(_real_now().timestamp())
    rec_idle = pj_rec(s=now - 4000, a=now - 4000, u=now - 2200, n=now - 3600)
    day_cfg = full_inputs(
        in_window=False,
        hvac_fans=[PJ_T],
        co2_on_threshold=900,
        co2_off_threshold=700,
        day_profile_enabled=True,
        day_co2_on_threshold=1000,
        day_co2_on_for={"hours": 0, "minutes": 10, "seconds": 0},
        day_co2_off_threshold=800,
        day_co2_off_for={"hours": 0, "minutes": 5, "seconds": 0},
        day_min_run={"hours": 0, "minutes": 10, "seconds": 0},
        day_max_run={"hours": 0, "minutes": 30, "seconds": 0},
        day_cooldown={"hours": 0, "minutes": 0, "seconds": 0},
    )
    r_day = await run(
        text,
        day_cfg,
        trig("cooldown_end"),
        states=base_states(co2="1100", run_state=rec_idle, **{PJ_T: climate_state("heat", "auto")}),
    )
    assert r_day.calls == [] and r_day.record["h"] == [], (r_day.calls, r_day.record)
    night_cfg = full_inputs(
        in_window=True,
        hvac_fans=[PJ_T],
        co2_on_threshold=900,
        co2_off_threshold=700,
        day_profile_enabled=True,
        day_co2_on_threshold=1000,
        day_co2_on_for={"hours": 0, "minutes": 10, "seconds": 0},
        day_co2_off_threshold=800,
        day_co2_off_for={"hours": 0, "minutes": 5, "seconds": 0},
        day_min_run={"hours": 0, "minutes": 10, "seconds": 0},
        day_max_run={"hours": 0, "minutes": 30, "seconds": 0},
        day_cooldown={"hours": 0, "minutes": 0, "seconds": 0},
    )
    r_night = await run(
        text,
        night_cfg,
        trig("cooldown_end"),
        states=base_states(co2="1100", run_state=rec_idle, **{PJ_T: climate_state("heat", "auto")}),
    )
    assert r_night.record is not None and r_night.record["h"] == [PJ_T], (r_night.record, r_night.calls)


PJ_CASES = [
    ("P1 run_end+cooldown_end claim-after-read joins and commands on", pj_p1),
    ("P2 claim-before-read skips reset, no commands, joined", pj_p2),
    ("P3 day window_end boundary joins and commands on", pj_p3),
    ("P4 stale read ends owning with on, no external-Stopped, no cooldown", pj_p4),
    ("P5 thermostat lag ends owning with on, bounded commands", pj_p5),
    ("P6 three rooms: two starters both end owning", pj_p6),
    ("P6b two stoppers: starter ends owning with on", pj_p6b),
    ("P6b-seq guard: claim-then-stoppers, starter ends owning", pj_p6b_seq),
    ("P7 co2_high_day and co2_high inside stop join and command on", pj_p7),
    ("N1 manual on untouched, no record write", pj_n1),
    ("N2 peer ho-only joins after bounded wait, run_end resets", pj_n2),
    ("N3 override during wait abandons start, record restored", pj_n3),
    ("N4 third mode during wait drops claim, record restored", pj_n4),
    ("N5 blocker during wait abandons start, record restored", pj_n5),
    ("N6 empty peers: write count and calls as 1.5.0", pj_n6),
    ("N7 extend with exhaust fans joins peer-ho thermostat", pj_n7),
    ("N7 drop case keeps the run active", pj_n7_drop),
    ("Z1 cooldown 0: cooldown_end never starts", pj_z1),
    ("Z2 30min cooldown expired: cooldown_end starts", pj_z2),
    ("Z3 day cooldown 0 blocks by day, night cooldown starts at night", pj_z3),
]


async def peer_join_cases(text, ok):
    for name, fn in PJ_CASES:
        await fn(text)
        ok("peer-join " + name)


async def peer_join_only_main(text):
    failed = 0
    for name, fn in PJ_CASES:
        try:
            await fn(text)
        except (AssertionError, Exception) as e:
            failed += 1
            print(f"FAIL {name}: {type(e).__name__}: {str(e)[:400]}", flush=True)
        else:
            print(f"PASS {name}", flush=True)
    print(f"{len(PJ_CASES) - failed}/{len(PJ_CASES)} peer-join cases passed")
    return failed


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "day":
        asyncio.run(_day_only())
    elif len(sys.argv) > 1 and sys.argv[1] == "--peer-join-only":
        bp = Path(sys.argv[sys.argv.index("--blueprint") + 1]) if "--blueprint" in sys.argv else ROOT / SOURCE
        raise SystemExit(asyncio.run(peer_join_only_main(bp.read_text())))
    else:
        asyncio.run(main())
