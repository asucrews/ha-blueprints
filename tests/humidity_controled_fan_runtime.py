"""Offline HA automation-runtime checks for humidity_controled_fan v1.2.0; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. Real
numeric_state, state, event, and homeassistant triggers are attached to a bare Home
Assistant core with deterministic virtual time (no wall-clock sleep or timing bounds).
Usage: python tests/humidity_controled_fan_runtime.py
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
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, __version__ as HA_VERSION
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
SOURCE = "blueprints/automation/humidity_controled_fan/v1/humidity_controled_fan.yaml"

DELTA = "sensor.example_bathroom_humidity_delta"
FAN = "switch.example_bathroom_fan"
TAG = "input_boolean.example_bathroom_humidity_auto_fan_on"
CAP_TIMER = "timer.example_bathroom_humidity_fan_manual_cap"

BASE_INPUTS = {
    "delta_sensor": DELTA,
    "fan_entity": FAN,
}


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_humidity_controled_fan",
        "alias": "Test humidity controlled fan",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return [PLATFORM_SCHEMA(bound.async_substitute())]


def bp(text, bp_inputs):
    return lambda: expand(text, bp_inputs)


async def run(
    automations,
    initial,
    steps,
    *,
    start_time=None,
    apply_fan_state=True,
    on_delay=None,
):
    """Attach triggers, apply `steps` under deterministic virtual time, return results.

    `steps` items:
      - ("state", entity_id, state[, attrs[, context]])
      - ("advance", seconds) — advance virtual time and fire due scheduled timers
      - ("start",) — fire EVENT_HOMEASSISTANT_START
      - ("timer_finished", timer_entity_id) — set timer idle and fire timer.finished
    """
    fake_now = start_time or datetime(2026, 6, 15, 14, 0, 0, tzinfo=timezone.utc)
    scheduled = []
    delays = []
    waits = []
    calls = []
    triggered = []
    active_wait_entries = {}
    pending_soon = 0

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

    async def fake_step_delay(self):
        delay_s = self._get_pos_time_period_template(script_mod.CONF_DELAY).total_seconds()
        delays.append(delay_s)
        nonlocal fake_now
        fake_now = fake_now + timedelta(seconds=delay_s)
        if on_delay is not None:
            on_delay(hass)
            for _ in range(5):
                await asyncio.sleep(0)

    orig_wait_template = script_mod._ScriptRun._async_step_wait_template

    async def fake_wait_template(self):
        waits.append(self._get_timeout_seconds_from_action())
        try:
            return await orig_wait_template(self)
        finally:
            active_wait_entries.pop(id(self), None)

    def fake_futures_with_timeout(self, timeout):
        timeout_handle = None
        timeout_future = None
        futures = [self._stop]
        if timeout:
            timeout_future = self._hass.loop.create_future()
            deadline_ts = fake_now.timestamp() + timeout
            @core.callback
            def _on_timeout(_now):
                if not timeout_future.done():
                    timeout_future.set_result(None)

            cancel_fn = fake_call_later(self._hass, timeout, _on_timeout)

            class _FakeTimerHandle:
                def cancel(self_h):
                    cancel_fn()

                def when(self_h):
                    return self._hass.loop.time() + max(0.0, deadline_ts - fake_now.timestamp())

            timeout_handle = _FakeTimerHandle()
            futures.append(timeout_future)
        active_wait_entries[id(self)] = (timeout_future, self._stop)
        return futures, timeout_handle, timeout_future

    with (
        tempfile.TemporaryDirectory(prefix="humidity-fan-runtime-") as config,
        patch.object(dt_util, "utcnow", utcnow),
        patch.object(dt_util, "now", now),
        patch("time.time", lambda: fake_now.timestamp()),
        patch.object(event_helper, "time_tracker_timestamp", lambda: fake_now.timestamp()),
        patch.object(event_helper, "time_tracker_utcnow", utcnow),
        patch.object(event_helper, "async_track_point_in_utc_time", fake_track_point_in_utc_time),
        patch.object(event_helper, "async_call_later", fake_call_later),
        patch.object(script_mod._ScriptRun, "_async_step_delay", fake_step_delay),
        patch.object(script_mod._ScriptRun, "_async_step_wait_template", fake_wait_template),
        patch.object(script_mod._ScriptRun, "_async_futures_with_timeout", fake_futures_with_timeout),
    ):
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)

        def _extract_entities(call):
            e = call.data.get("entity_id")
            return [e] if isinstance(e, str) else list(e or [])

        def _schedule_fan_state(ent, state, ctx):
            nonlocal pending_soon
            pending_soon += 1

            def _apply():
                nonlocal pending_soon
                pending_soon -= 1
                hass.states.async_set(ent, state, context=ctx)

            hass.loop.call_soon(_apply, context=contextvars.Context())

        @core.callback
        def svc_ha_turn_on(call):
            for ent in _extract_entities(call):
                calls.append(("homeassistant.turn_on", ent, {}))
                if apply_fan_state:
                    _schedule_fan_state(ent, "on", call.context)

        @core.callback
        def svc_ha_turn_off(call):
            for ent in _extract_entities(call):
                calls.append(("homeassistant.turn_off", ent, {}))
                if apply_fan_state:
                    _schedule_fan_state(ent, "off", call.context)

        @core.callback
        def svc_bool_turn_on(call):
            for ent in _extract_entities(call):
                calls.append(("input_boolean.turn_on", ent, {}))
                hass.states.async_set(ent, "on", context=call.context)

        @core.callback
        def svc_bool_turn_off(call):
            for ent in _extract_entities(call):
                calls.append(("input_boolean.turn_off", ent, {}))
                hass.states.async_set(ent, "off", context=call.context)

        @core.callback
        def svc_timer_start(call):
            data = {k: v for k, v in call.data.items() if k != "entity_id"}
            dur = int(data.get("duration", 0) or 0)
            attrs = {"finishes_at": (fake_now + timedelta(seconds=dur)).isoformat()} if dur else {}
            for ent in _extract_entities(call):
                calls.append(("timer.start", ent, data))
                hass.states.async_set(ent, "active", attrs, context=call.context)

        @core.callback
        def svc_timer_cancel(call):
            for ent in _extract_entities(call):
                calls.append(("timer.cancel", ent, {}))
                hass.states.async_set(ent, "idle", {}, context=call.context)

        hass.services.async_register("homeassistant", "turn_on", svc_ha_turn_on)
        hass.services.async_register("homeassistant", "turn_off", svc_ha_turn_off)
        hass.services.async_register("input_boolean", "turn_on", svc_bool_turn_on)
        hass.services.async_register("input_boolean", "turn_off", svc_bool_turn_off)
        hass.services.async_register("timer", "start", svc_timer_start)
        hass.services.async_register("timer", "cancel", svc_timer_cancel)

        for entity_id, value in initial.items():
            if isinstance(value, tuple):
                if len(value) == 3:
                    state, age, attrs = value
                else:
                    state, age = value
                    attrs = {}
                hass.states.async_set(entity_id, state, attrs, timestamp=fake_now.timestamp() - age)
            else:
                hass.states.async_set(entity_id, value)

        inflight = []
        unsubs = []
        scripts = []

        for index, valid in enumerate(automations()):
            name = f"test_humidity_fan_{index}"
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
                    trig_id = variables.get("trigger", {}).get("id")
                    triggered.append(trig_id)
                    await script.async_run(variables, core.Context())

            @core.callback
            def action(run_variables, context=None, run_actions=run_actions):
                inflight.append(
                    hass.async_create_background_task(run_actions(run_variables), name="bp_action")
                )

            unsub = await async_initialize_triggers(
                hass, triggers, action, "automation", name, lambda level, msg, **kw: None, variables=trigger_vars,
            )
            if unsub:
                unsubs.append(unsub)

        def has_parked_wait():
            return any(
                (tf is None or not tf.done()) and not stop_f.done()
                for tf, stop_f in active_wait_entries.values()
            )

        async def drain():
            while True:
                for _ in range(5):
                    await asyncio.sleep(0)
                done_tasks = [t for t in inflight if t.done()]
                for t in done_tasks:
                    inflight.remove(t)
                    if not t.cancelled():
                        exc = t.exception()
                        if exc is not None:
                            raise exc
                if pending_soon > 0:
                    continue
                if not has_parked_wait():
                    if hass._tasks or inflight:
                        await hass.async_block_till_done()
                        continue
                    break
                prev = (len(calls), len(inflight), len(active_wait_entries))
                await asyncio.sleep(0)
                if (len(calls), len(inflight), len(active_wait_entries)) != prev:
                    continue
                break

        try:
            for step in steps:
                kind = step[0]
                if kind == "state":
                    entity_id, state = step[1], step[2]
                    attrs = step[3] if len(step) > 3 else {}
                    ctx = step[4] if len(step) > 4 else None
                    hass.states.async_set(entity_id, state, attrs, context=ctx)
                    await drain()
                elif kind == "advance":
                    seconds = step[1]
                    target_ts = fake_now.timestamp() + seconds
                    while True:
                        due = [
                            e for e in scheduled
                            if not e["cancelled"] and e["ts"] <= target_ts
                        ]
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
                elif kind == "start":
                    hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED, {})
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
                "delays": delays,
                "waits": waits,
                "triggered": triggered,
                "states": {eid: s.state for eid in initial if (s := hass.states.get(eid)) is not None},
                "attrs": {eid: dict(s.attributes) for eid in initial if (s := hass.states.get(eid)) is not None},
            }
        finally:
            for unsub in unsubs:
                unsub()
            for script in scripts:
                await script.async_stop()
            await hass.async_stop()


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # ── (a) No owner_tag: identical behaviour to 1.1.3 ──────────────────────
    legacy = bp(text, BASE_INPUTS)

    # turn_on: delta crosses 8 for 120s -> turn_on; delta < 3 for 600s blocked by min_run=300, allowed at 300+
    r = await run(
        legacy,
        {DELTA: "2.0", FAN: "off"},
        [
            ("state", DELTA, "9.5"),
            ("advance", 119),
            ("advance", 1),   # 120s -> turn_on
            ("state", DELTA, "1.5"),
            ("advance", 600), # 600s >= 300s min_run -> turn_off
        ],
    )
    assert r["calls"] == [
        ("homeassistant.turn_on", FAN, {}),
        ("homeassistant.turn_off", FAN, {}),
    ], r["calls"]

    # min_run_seconds blocks turn_off if fan was on < 300s (e.g. turned on manually 100s ago)
    r = await run(
        legacy,
        {DELTA: "5.0", FAN: ("on", 100)},
        [
            ("state", DELTA, "2.0"),
            ("advance", 199), # fan on 299s -> blocked? Wait: 100 + 600 = 700 > 300; test with off_for_seconds=60
        ],
    )
    # Test explicit min_run block using off_for_seconds=60 and min_run_seconds=300
    legacy_fast_off = bp(text, {**BASE_INPUTS, "off_for_seconds": 60, "min_run_seconds": 300})
    r = await run(
        legacy_fast_off,
        {DELTA: "5.0", FAN: ("on", 100)},
        [
            ("state", DELTA, "2.0"),
            ("advance", 60), # fan on 160s < 300s -> blocked
        ],
    )
    assert r["calls"] == [], r["calls"]

    # failsafe: max_run_seconds=5400 turns fan off even when delta stays high
    r = await run(
        legacy,
        {DELTA: "10.0", FAN: "off"},
        [
            ("state", FAN, "on"),
            ("advance", 5399),
            ("advance", 1),
        ],
    )
    assert r["calls"] == [("homeassistant.turn_off", FAN, {})], r["calls"]

    # ha_start off-correction (always allowed) and on-correction (opt-in)
    r = await run(legacy, {DELTA: "1.5", FAN: "on"}, [("start",)])
    assert r["delays"] == [30.0] and r["calls"] == [("homeassistant.turn_off", FAN, {})], r
    r = await run(legacy, {DELTA: "10.0", FAN: "off"}, [("start",)])
    assert r["delays"] == [30.0] and r["calls"] == [], r
    r = await run(
        bp(text, {**BASE_INPUTS, "ha_start_allow_turn_on": True}),
        {DELTA: "10.0", FAN: "off"},
        [("start",)],
    )
    assert r["delays"] == [30.0] and r["calls"] == [("homeassistant.turn_on", FAN, {})], r
    ok("(a) no owner_tag matches 1.1.3 for turn_on, turn_off, min_run, failsafe, ha_start")

    # ── (b) owner_tag set: ownership separation ─────────────────────────────
    owned = bp(text, {**BASE_INPUTS, "owner_tag": TAG})

    # Automatic turn_on sets TAG BEFORE homeassistant.turn_on; turn_off turns fan off;
    # TAG stays on until fan reports off (tested with apply_fan_state=False first, then full loop)
    r = await run(
        owned,
        {DELTA: "2.0", FAN: "off", TAG: "off"},
        [
            ("state", DELTA, "9.5"),
            ("advance", 120),
            ("state", DELTA, "1.5"),
            ("advance", 600),
        ],
    )
    assert r["calls"] == [
        ("input_boolean.turn_on", TAG, {}),
        ("homeassistant.turn_on", FAN, {}),
        ("homeassistant.turn_off", FAN, {}),
        ("input_boolean.turn_off", TAG, {}),
    ], r["calls"]
    assert r["states"][TAG] == "off" and r["states"][FAN] == "off", r["states"]

    # Verify turn_off itself does not clear TAG before fan transitions to off
    r = await run(
        owned,
        {DELTA: "5.0", FAN: ("on", 400), TAG: "on"},
        [
            ("state", DELTA, "1.5"),
            ("advance", 600),
        ],
        apply_fan_state=False,
    )
    assert r["calls"] == [("homeassistant.turn_off", FAN, {})], r["calls"]
    assert r["states"][TAG] == "on", r["states"]

    # Manual off of an owned fan clears TAG
    r = await run(
        owned,
        {DELTA: "5.0", FAN: "on", TAG: "on"},
        [("state", FAN, "off")],
    )
    assert r["calls"] == [("input_boolean.turn_off", TAG, {})], r["calls"]
    assert r["states"][TAG] == "off"

    # Manual on (TAG off): delta below 3 (including unavailable -> 1.5 template reload) -> NO turn_off
    r = await run(
        owned,
        {DELTA: "5.0", FAN: ("on", 400), TAG: "off"},
        [
            ("state", DELTA, "1.5"),
            ("advance", 600),
            ("state", DELTA, "unavailable"),
            ("state", DELTA, "1.5"),
            ("advance", 600),
        ],
    )
    assert r["calls"] == [] and r["states"][FAN] == "on", r

    # ha_start with TAG off and delta low -> NO turn_off; with TAG on and delta low -> turn_off + clears TAG
    r = await run(owned, {DELTA: "1.5", FAN: "on", TAG: "off"}, [("start",)])
    assert r["calls"] == [] and r["states"][FAN] == "on", r
    r = await run(owned, {DELTA: "1.5", FAN: "on", TAG: "on"}, [("start",)])
    assert r["calls"] == [
        ("homeassistant.turn_off", FAN, {}),
        ("input_boolean.turn_off", TAG, {}),
    ], r

    # failsafe only fires when TAG is on
    r = await run(owned, {DELTA: "10.0", FAN: "off", TAG: "off"}, [("state", FAN, "on"), ("advance", 5400)])
    assert r["calls"] == [], r["calls"]
    r = await run(
        owned,
        {DELTA: "10.0", FAN: "off", TAG: "off"},
        [("state", FAN, "on"), ("state", TAG, "on"), ("advance", 5400)],
    )
    assert r["calls"] == [
        ("homeassistant.turn_off", FAN, {}),
        ("input_boolean.turn_off", TAG, {}),
    ], r["calls"]
    ok("(b) owner_tag separates manual vs automatic fans across turn_on/off, reload, failsafe, ha_start")

    # ── (c) claim_if_already_on ─────────────────────────────────────────────
    # false (default): turn_on trigger with fan already on -> tag stays off, no calls
    r = await run(
        owned,
        {DELTA: "2.0", FAN: "on", TAG: "off"},
        [("state", DELTA, "9.5"), ("advance", 120)],
    )
    assert r["calls"] == [] and r["states"][TAG] == "off", r

    # true: turn_on trigger with fan already on -> sets TAG only, no fan call
    claim = bp(text, {**BASE_INPUTS, "owner_tag": TAG, "claim_if_already_on": True})
    r = await run(
        claim,
        {DELTA: "2.0", FAN: "on", TAG: "off"},
        [("state", DELTA, "9.5"), ("advance", 120)],
    )
    assert r["calls"] == [("input_boolean.turn_on", TAG, {})], r["calls"]
    assert r["states"][TAG] == "on", r["states"]

    # claim_if_already_on: true still respects sensor restore suppression & night window
    r = await run(
        claim,
        {DELTA: "unavailable", FAN: "on", TAG: "off"},
        [("state", DELTA, "9.5"), ("advance", 120)],
    )
    assert r["calls"] == [] and r["states"][TAG] == "off", r
    claim_night = bp(text, {
        **BASE_INPUTS,
        "owner_tag": TAG,
        "claim_if_already_on": True,
        "night_mode_enabled": True,
        "night_start": "22:00:00",
        "night_end": "07:00:00",
    })
    r = await run(
        claim_night,
        {DELTA: "2.0", FAN: "on", TAG: "off"},
        [("state", DELTA, "9.5"), ("advance", 120)],
        start_time=datetime(2026, 6, 15, 23, 0, 0, tzinfo=timezone.utc),
    )
    assert r["calls"] == [] and r["states"][TAG] == "off", r
    ok("(c) claim_if_already_on false leaves manual; true sets tag only and respects guards")

    # ── (d) manual cap (manual_max_run_minutes + manual_cap_timer) ──────────
    capped = bp(text, {
        **BASE_INPUTS,
        "owner_tag": TAG,
        "manual_max_run_minutes": 120,
        "manual_cap_timer": CAP_TIMER,
    })

    # Manual on -> timer started for 7200s; timer.finished -> fan off -> fan_off cancels/clears
    r = await run(
        capped,
        {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
        [
            ("state", FAN, "on"),
            ("timer_finished", CAP_TIMER),
        ],
    )
    assert r["calls"] == [
        ("timer.start", CAP_TIMER, {"duration": 7200}),
        ("homeassistant.turn_off", FAN, {}),
        ("input_boolean.turn_off", TAG, {}),
        ("timer.cancel", CAP_TIMER, {}),
    ], r["calls"]

    # Manual on then manual off -> timer cancelled
    r = await run(
        capped,
        {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
        [
            ("state", FAN, "on"),
            ("state", FAN, "off"),
        ],
    )
    assert r["calls"] == [
        ("timer.start", CAP_TIMER, {"duration": 7200}),
        ("input_boolean.turn_off", TAG, {}),
        ("timer.cancel", CAP_TIMER, {}),
    ], r["calls"]

    # Automatic on -> TAG set before turn_on -> fan_on sees TAG on and does NOT start cap timer
    r = await run(
        capped,
        {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
        [
            ("state", DELTA, "9.5"),
            ("advance", 120),
        ],
    )
    assert r["calls"] == [
        ("input_boolean.turn_on", TAG, {}),
        ("homeassistant.turn_on", FAN, {}),
    ], r["calls"]
    assert r["states"][CAP_TIMER] == "idle", r["states"]

    # Automatic ha_start turn_on -> TAG set before turn_on -> cap timer NOT started
    r = await run(
        bp(text, {
            **BASE_INPUTS,
            "owner_tag": TAG,
            "manual_max_run_minutes": 120,
            "manual_cap_timer": CAP_TIMER,
            "ha_start_allow_turn_on": True,
        }),
        {DELTA: "10.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
        [("start",)],
    )
    assert r["calls"] == [
        ("input_boolean.turn_on", TAG, {}),
        ("homeassistant.turn_on", FAN, {}),
    ], r["calls"]

    # timer.finished when fan is owned (TAG on) or fan already off -> NO turn_off
    r = await run(
        capped,
        {DELTA: "5.0", FAN: "on", TAG: "on", CAP_TIMER: "active"},
        [("timer_finished", CAP_TIMER)],
    )
    assert r["calls"] == [], r["calls"]
    r = await run(
        capped,
        {DELTA: "5.0", FAN: "off", TAG: "off", CAP_TIMER: "active"},
        [("timer_finished", CAP_TIMER)],
    )
    assert r["calls"] == [], r["calls"]

    # Cap 0 or no timer -> nothing started/cancelled
    for extra in (
        {"owner_tag": TAG, "manual_max_run_minutes": 0, "manual_cap_timer": CAP_TIMER},
        {"owner_tag": TAG, "manual_max_run_minutes": 120, "manual_cap_timer": ""},
    ):
        r = await run(
            bp(text, {**BASE_INPUTS, **extra}),
            {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
            [("state", FAN, "on"), ("state", FAN, "off"), ("start",)],
        )
        assert all(c[0] not in ("timer.start", "timer.cancel") for c in r["calls"]), (extra, r["calls"])

    # ha_start with fan on, TAG off, timer idle -> timer started (even when delta < off_threshold)
    r = await run(
        capped,
        {DELTA: "1.5", FAN: "on", TAG: "off", CAP_TIMER: "idle"},
        [("start",)],
    )
    assert r["calls"] == [("timer.start", CAP_TIMER, {"duration": 7200})], r["calls"]

    # ha_start with fan on, TAG off, timer active -> left alone
    r = await run(
        capped,
        {DELTA: "1.5", FAN: "on", TAG: "off", CAP_TIMER: "active"},
        [("start",)],
    )
    assert r["calls"] == [] and r["states"][CAP_TIMER] == "active", r

    # mode: restart — manual fan on during ha_start 30s delay aborts ha_start and starts cap timer
    r = await run(
        bp(text, {
            **BASE_INPUTS,
            "owner_tag": TAG,
            "manual_max_run_minutes": 120,
            "manual_cap_timer": CAP_TIMER,
            "ha_start_allow_turn_on": True,
        }),
        {DELTA: "10.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
        [("start",)],
        on_delay=lambda h: h.states.async_set(FAN, "on"),
    )
    assert r["calls"] == [("timer.start", CAP_TIMER, {"duration": 7200})], r["calls"]
    ok("(d) manual cap starts/cancels/finishes, skips owned fans, and recovers on ha_start")

    # ── (e) Round 2 regressions (HM-D7..HM-D10) ─────────────────────────────
    async def test_p1_dropped_turn_on_then_manual_start():
        """Codex P1 repro: dropped turn_on rolls back tag within 30s; later manual start gets cap and stays on."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
            [
                ("state", DELTA, "9.5"),
                ("advance", 120),   # turn_on: tag on, turn_on(fan) dropped (apply_fan_state=False)
                ("advance", 29),    # wait_template not yet timed out
                ("advance", 1),     # 30s timeout -> rollback tag off
                ("advance", 300),   # 5 min later: manual start
                ("state", FAN, "on"),
                ("state", DELTA, "1.5"),
                ("advance", 600),   # low delta for 600s -> must NOT turn off
            ],
            apply_fan_state=False,
        )
        assert r["waits"] == [30.0], r["waits"]
        assert r["calls"] == [
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
            ("input_boolean.turn_off", TAG, {}),
            ("timer.start", CAP_TIMER, {"duration": 7200}),
        ], r["calls"]
        assert r["states"][FAN] == "on" and r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "active", r["states"]

        # ha_start dropped turn_on also rolls back tag within 30s
        r = await run(
            bp(text, {
                **BASE_INPUTS,
                "owner_tag": TAG,
                "manual_max_run_minutes": 120,
                "manual_cap_timer": CAP_TIMER,
                "ha_start_allow_turn_on": True,
            }),
            {DELTA: "10.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
            [
                ("start",),
                ("advance", 30),
            ],
            apply_fan_state=False,
        )
        assert r["waits"] == [30.0], r["waits"]
        assert r["calls"] == [
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
            ("input_boolean.turn_off", TAG, {}),
        ], r["calls"]
        assert r["states"][TAG] == "off", r["states"]

    async def test_stale_tag_manual_start():
        """Stale tag from an earlier run + manual start -> tag cleared and cap started."""
        # With cap enabled
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: ("on", 60), CAP_TIMER: "idle"},
            [
                ("state", FAN, "on"),
                ("state", DELTA, "1.5"),
                ("advance", 600),
            ],
        )
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("timer.start", CAP_TIMER, {"duration": 7200}),
        ], r["calls"]
        assert r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "active" and r["states"][FAN] == "on", r["states"]

        # Without cap (owner_tag only): fan_on still clears stale tag
        r = await run(
            owned,
            {DELTA: "2.0", FAN: "off", TAG: ("on", 31)},
            [("state", FAN, "on")],
        )
        assert r["calls"] == [("input_boolean.turn_off", TAG, {})], r["calls"]
        assert r["states"][TAG] == "off", r["states"]

    async def test_auto_start_with_stale_tag():
        """Automatic start with stale tag already on -> tag off->on, fan_on sees matching context, no cap."""
        # turn_on path
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: ("on", 120), CAP_TIMER: "idle"},
            [("state", DELTA, "9.5"), ("advance", 120)],
        )
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
        ], r["calls"]
        assert r["states"][TAG] == "on" and r["states"][CAP_TIMER] == "idle", r["states"]

        # ha_start turn-on path
        r = await run(
            bp(text, {
                **BASE_INPUTS,
                "owner_tag": TAG,
                "manual_max_run_minutes": 120,
                "manual_cap_timer": CAP_TIMER,
                "ha_start_allow_turn_on": True,
            }),
            {DELTA: "10.0", FAN: "off", TAG: ("on", 120), CAP_TIMER: "idle"},
            [("start",)],
        )
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
        ], r["calls"]
        assert r["states"][TAG] == "on" and r["states"][CAP_TIMER] == "idle", r["states"]

    async def test_p2_reconnect_preserves_active_timer():
        """Codex P2 repro: unavailable/unknown -> on with active timer (remaining R) -> no run, R intact."""
        start_dt = datetime(2026, 6, 15, 14, 0, 0, tzinfo=timezone.utc)
        remaining_s = 1800
        expected_finishes_at = (start_dt + timedelta(seconds=remaining_s)).isoformat()
        for bad_state in ("unavailable", "unknown"):
            r = await run(
                capped,
                {
                    DELTA: "5.0",
                    FAN: bad_state,
                    TAG: "off",
                    CAP_TIMER: ("active", 5400, {"finishes_at": expected_finishes_at}),
                },
                [("state", FAN, "on")],
                start_time=start_dt,
            )
            assert r["triggered"] == [], (bad_state, r["triggered"])
            assert r["calls"] == [], (bad_state, r["calls"])
            assert r["states"][CAP_TIMER] == "active", r["states"]
            assert r["attrs"][CAP_TIMER]["finishes_at"] == expected_finishes_at, r["attrs"][CAP_TIMER]

    async def test_off_to_on_restarts_leftover_active_timer():
        """Real off -> on with a leftover active timer starts full 7200s cap."""
        r = await run(
            capped,
            {DELTA: "5.0", FAN: "off", TAG: "off", CAP_TIMER: "active"},
            [("state", FAN, "on")],
        )
        assert r["calls"] == [("timer.start", CAP_TIMER, {"duration": 7200})], r["calls"]
        assert r["states"][CAP_TIMER] == "active", r["states"]

    async def test_unavailable_to_off_does_not_abort_ha_start():
        """unavailable/unknown -> off does not trigger fan_off and does not abort ha_start."""
        for bad_state in ("unavailable", "unknown"):
            r = await run(
                capped,
                {DELTA: "5.0", FAN: bad_state, TAG: "on", CAP_TIMER: "active"},
                [("state", FAN, "off")],
            )
            assert r["triggered"] == [], (bad_state, r["triggered"])
            assert r["calls"] == [], (bad_state, r["calls"])

        # During ha_start 30s delay, unavailable -> off does not abort ha_start; reconciliation runs
        r = await run(
            bp(text, {
                **BASE_INPUTS,
                "owner_tag": TAG,
                "manual_max_run_minutes": 120,
                "manual_cap_timer": CAP_TIMER,
                "ha_start_allow_turn_on": True,
            }),
            {DELTA: "10.0", FAN: "unavailable", TAG: "on", CAP_TIMER: "active"},
            [("start",)],
            on_delay=lambda h: h.states.async_set(FAN, "off"),
        )
        assert r["triggered"] == ["ha_start", "fan_on"], r["triggered"]
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("timer.cancel", CAP_TIMER, {}),
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
        ], r["calls"]
        assert r["states"][FAN] == "on" and r["states"][TAG] == "on" and r["states"][CAP_TIMER] == "idle", r["states"]

    async def test_ha_start_reconciles_off_fan():
        """ha_start with fan off, tag on, timer active -> clears tag and cancels timer."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: "on", CAP_TIMER: "active"},
            [("start",)],
        )
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("timer.cancel", CAP_TIMER, {}),
        ], r["calls"]
        assert r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "idle", r["states"]

    async def test_legacy_parity_round2():
        """Legacy (no owner_tag) still has no wait_template and matches 1.1.3."""
        r = await run(
            bp(text, {**BASE_INPUTS, "ha_start_allow_turn_on": True}),
            {DELTA: "10.0", FAN: "off"},
            [
                ("start",),
                ("state", DELTA, "1.5"),
                ("advance", 600),
            ],
        )
        assert r["waits"] == [], r["waits"]
        assert r["calls"] == [
            ("homeassistant.turn_on", FAN, {}),
            ("homeassistant.turn_off", FAN, {}),
        ], r["calls"]

    await test_p1_dropped_turn_on_then_manual_start()
    await test_stale_tag_manual_start()
    await test_auto_start_with_stale_tag()
    await test_p2_reconnect_preserves_active_timer()
    await test_off_to_on_restarts_leftover_active_timer()
    await test_unavailable_to_off_does_not_abort_ha_start()
    await test_ha_start_reconciles_off_fan()
    await test_legacy_parity_round2()
    ok("(e) round 2 regressions (dropped turn_on P1, stale tag, reconnect P2, ha_start reconcile, legacy)")

    # ── (f) Round 3 context attribution (HM-D11) ────────────────────────────
    async def test_attribution_success():
        """Automatic start -> fan on with run context -> tag stays on, no cap; low delta -> off."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
            [
                ("state", DELTA, "9.5"),
                ("advance", 120),
                ("state", DELTA, "1.5"),
                ("advance", 600),
            ],
        )
        assert r["triggered"] == ["turn_on", "fan_on", "turn_off", "fan_off"], r["triggered"]
        assert r["calls"] == [
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
            ("homeassistant.turn_off", FAN, {}),
            ("input_boolean.turn_off", TAG, {}),
            ("timer.cancel", CAP_TIMER, {}),
        ], r["calls"]
        assert r["states"][TAG] == "off" and r["states"][FAN] == "off" and r["states"][CAP_TIMER] == "idle", r["states"]

    async def test_dropped_turn_on_then_manual_20s():
        """Codex r2 regression: dropped turn_on then manual physical start 20s later -> manual (cap, no off)."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
            [
                ("state", DELTA, "9.5"),
                ("advance", 120),   # turn_on: tag on, turn_on(fan) dropped (apply_fan_state=False)
                ("advance", 20),    # 20s later (tag still on inside 30s wait)
                ("state", FAN, "on"),  # physical press -> fresh context
                ("state", DELTA, "1.5"),
                ("advance", 600),   # low delta for 600s -> must NOT turn off
            ],
            apply_fan_state=False,
        )
        assert r["calls"] == [
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
            ("input_boolean.turn_off", TAG, {}),
            ("timer.start", CAP_TIMER, {"duration": 7200}),
        ], r["calls"]
        assert r["states"][FAN] == "on" and r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "active", r["states"]

    async def test_ambiguous_late_or_fresh_context():
        """Late report (>5s) or fresh context without command context -> classified manual (tag off, cap started)."""
        for delay_s in (6, 0):
            r = await run(
                capped,
                {DELTA: "2.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
                [
                    ("state", DELTA, "9.5"),
                    ("advance", 120),
                    ("advance", delay_s),
                    ("state", FAN, "on"),  # fresh context, not call.context
                    ("state", DELTA, "1.5"),
                    ("advance", 600),
                ],
                apply_fan_state=False,
            )
            assert r["calls"] == [
                ("input_boolean.turn_on", TAG, {}),
                ("homeassistant.turn_on", FAN, {}),
                ("input_boolean.turn_off", TAG, {}),
                ("timer.start", CAP_TIMER, {"duration": 7200}),
            ], (delay_s, r["calls"])
            assert r["states"][FAN] == "on" and r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "active", (
                delay_s,
                r["states"],
            )

    async def test_ambiguous_old_run_tag():
        """Old-run tag still on (even 5s old) + physical start -> tag cleared, cap started, no off."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: ("on", 5), CAP_TIMER: "idle"},
            [
                ("state", FAN, "on"),
                ("state", DELTA, "1.5"),
                ("advance", 600),
            ],
        )
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("timer.start", CAP_TIMER, {"duration": 7200}),
        ], r["calls"]
        assert r["states"][FAN] == "on" and r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "active", r["states"]

    async def test_ambiguous_user_context_while_tag_on():
        """UI/user-context start while tag is on -> tag cleared, cap started, no off."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", TAG: ("on", 5), CAP_TIMER: "idle"},
            [
                ("state", FAN, "on", {}, core.Context(user_id="example_user")),
                ("state", DELTA, "1.5"),
                ("advance", 600),
            ],
        )
        assert r["calls"] == [
            ("input_boolean.turn_off", TAG, {}),
            ("timer.start", CAP_TIMER, {"duration": 7200}),
        ], r["calls"]
        assert r["states"][FAN] == "on" and r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "active", r["states"]

    async def test_missing_tag_state_treated_as_manual():
        """Missing owner_tag state in HA state machine -> safely treated as manual, cap started."""
        r = await run(
            capped,
            {DELTA: "2.0", FAN: "off", CAP_TIMER: "idle"},
            [("state", FAN, "on")],
        )
        assert r["calls"] == [("timer.start", CAP_TIMER, {"duration": 7200})], r["calls"]
        assert r["states"][CAP_TIMER] == "active", r["states"]

    async def test_ha_start_turn_on_attribution():
        """ha_start turn-on path attributes ownership by context; low delta later turns fan off."""
        r = await run(
            bp(text, {
                **BASE_INPUTS,
                "owner_tag": TAG,
                "manual_max_run_minutes": 120,
                "manual_cap_timer": CAP_TIMER,
                "ha_start_allow_turn_on": True,
            }),
            {DELTA: "10.0", FAN: "off", TAG: "off", CAP_TIMER: "idle"},
            [
                ("start",),
                ("state", DELTA, "1.5"),
                ("advance", 600),
            ],
        )
        assert r["triggered"] == ["ha_start", "fan_on", "turn_off", "fan_off"], r["triggered"]
        assert r["calls"] == [
            ("input_boolean.turn_on", TAG, {}),
            ("homeassistant.turn_on", FAN, {}),
            ("homeassistant.turn_off", FAN, {}),
            ("input_boolean.turn_off", TAG, {}),
            ("timer.cancel", CAP_TIMER, {}),
        ], r["calls"]
        assert r["states"][FAN] == "off" and r["states"][TAG] == "off" and r["states"][CAP_TIMER] == "idle", r["states"]

    await test_attribution_success()
    await test_dropped_turn_on_then_manual_20s()
    await test_ambiguous_late_or_fresh_context()
    await test_ambiguous_old_run_tag()
    await test_ambiguous_user_context_while_tag_on()
    await test_missing_tag_state_treated_as_manual()
    await test_ha_start_turn_on_attribution()
    ok("(f) round 3 context attribution (success, 20s regression, ambiguous->manual, missing tag, ha_start)")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
