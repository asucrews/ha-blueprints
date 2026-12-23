"""Offline HA runtime checks for halo_display_sync; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. The blueprint is
expanded, its variables rendered, its conditions and actions run on a bare Home Assistant core,
and real HA state triggers are exercised to verify trigger filtering (e.g. rgb_color vs
brightness, sun.sun elevation vs horizon state). Fake `light`, `select`, and `system_log` services
capture every call and either apply the state or "drop" it (raise an error and leave the state
untouched).
Usage: python tests/halo_display_sync_runtime.py
Fixtures use generic entities only.
"""

import asyncio
from datetime import timedelta
from pathlib import Path
import re
import tempfile

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import Context, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import condition as condition_helper, script as script_mod, trace as trace_mod, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/halo_display_sync/v1/halo_display_sync.yaml"

RING = "light.example_ring"
SCREEN = "light.example_screen"
ONLINE = "binary_sensor.example_online"
NM_SELECT = "select.example_night_mode"
DIM_SENSOR = "binary_sensor.example_dim"
OVERRIDE = "input_boolean.example_override"
BLOCKER_A = "input_boolean.example_blocker_a"
BLOCKER_B = "binary_sensor.example_blocker_b"
THIS = "automation.example_halo_display_sync"
SLUG = "example_halo_display_sync"

_real_now = dt_util.now
_clock = [None]  # (base_utc_datetime, offset_s) when frozen inside run()


def fake_now(time_zone=None):
    if _clock[0] is not None:
        base, offset_s = _clock[0]
        tz = time_zone or dt_util.get_default_time_zone()
        return (base + timedelta(seconds=offset_s)).astimezone(tz)
    return _real_now(time_zone)


dt_util.now = fake_now


def hms_at(hours=0, minutes=0, seconds=0):
    return (fake_now() + timedelta(hours=hours, minutes=minutes, seconds=seconds)).strftime("%H:%M:%S")


def off_window(active=False):
    """Return (off_start, off_end) bracketing fake_now() when active=True, else in the future."""
    if active:
        return (hms_at(hours=-1), hms_at(hours=1))
    return (hms_at(hours=2), hms_at(hours=4))


def inputs(off_active=False, **extra):
    start, end = off_window(off_active)
    base = {
        "ring_light": RING,
        "screen_light": SCREEN,
        "off_start": start,
        "off_end": end,
        "dim_enabled": True,
        "day_screen_pct": 100,
        "day_ring_pct": 50,
        "dim_screen_pct": 15,
        "dim_ring_pct": 10,
        "manual_grace": 10,
        "boot_settle": 0,
        "tolerance_pct": 2,
    }
    base.update(extra)
    return base


def full_inputs(off_active=False, **extra):
    return inputs(
        off_active,
        online_entity=ONLINE,
        night_mode_select=NM_SELECT,
        automation_override=OVERRIDE,
        blocking_entities=[BLOCKER_A, BLOCKER_B],
        **extra,
    )


def light_state(state="on", brightness=None, rgb_color=(255, 0, 0), effect="none"):
    attrs = {"supported_color_modes": ["rgb"] if rgb_color is not None else ["brightness"]}
    if state == "on" and brightness is not None:
        attrs["brightness"] = brightness
    if rgb_color is not None:
        attrs["rgb_color"] = rgb_color
    if effect is not None:
        attrs["effect"] = effect
    return state, attrs, None


def base_states(
    ring=("on", 128),
    screen=("on", 255),
    online="on",
    nm="Off",
    sun="above_horizon",
    dim="off",
    override="off",
    blocker_a="off",
    blocker_b="off",
    **extra,
):
    out = {
        RING: light_state(ring[0], ring[1], rgb_color=(0, 255, 0), effect="solid"),
        SCREEN: light_state(screen[0], screen[1], rgb_color=None, effect=None),
        ONLINE: (online, {}, None),
        NM_SELECT: (nm, {"options": ["Off", "Sunset to Sunrise", "Fixed Hours"]}, None),
        "sun.sun": (sun, {"elevation": 20.0}, None),
        DIM_SENSOR: (dim, {}, None),
        OVERRIDE: (override, {}, None),
        BLOCKER_A: (blocker_a, {}, None),
        BLOCKER_B: (blocker_b, {}, None),
    }
    out.update(extra)
    return out


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {"id": SLUG, "alias": "Example Halo Display Sync", "use_blueprint": {"path": "test.yaml", "input": bp_inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def trig(trig_id, entity=None, frm=None, to=None):
    out = {"platform": "test", "id": trig_id, "entity_id": entity}
    if frm is not None:
        out["from_state"] = State(entity or RING, frm)
    if to is not None:
        out["to_state"] = State(entity or RING, to)
    return out


class Result:
    def __init__(self):
        self.calls = []
        self.logs = []
        self.delays = []
        self.waits = []
        self.stop = None
        self.trace = {}
        self.finals = {}
        self.cond_passed = None

    def sends(self, entity, service=None):
        return [c for c in self.calls if c[1] == entity and (service is None or c[0] == service)]

    def services(self, *names):
        return [c for c in self.calls if c[0] in names]


class Rig:
    def __init__(self, hass, drop, after=None):
        self.hass = hass
        self.drop = drop
        self.after = after or (lambda *a: None)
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

        async def light_turn_on(call):
            data = tuple(sorted((k, v) for k, v in call.data.items() if k != "entity_id"))
            for e in self.ents(call):
                self.res.calls.append(("light.turn_on", e, data))
                if self.drop(e, self.bump(e), "light_on"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                br = round(float(call.data["brightness_pct"]) * 2.55)
                hass.states.async_set(e, "on", {**st.attributes, "brightness": br})
                self.after(e, self.n[e], "light_on", hass)

        async def light_turn_off(call):
            data = tuple(sorted((k, v) for k, v in call.data.items() if k != "entity_id"))
            for e in self.ents(call):
                self.res.calls.append(("light.turn_off", e, data))
                if self.drop(e, self.bump(e), "light_off"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                attrs = {k: v for k, v in st.attributes.items() if k != "brightness"}
                hass.states.async_set(e, "off", attrs)
                self.after(e, self.n[e], "light_off", hass)

        async def select_option(call):
            data = tuple(sorted((k, v) for k, v in call.data.items() if k != "entity_id"))
            for e in self.ents(call):
                self.res.calls.append(("select.select_option", e, data))
                if self.drop(e, self.bump(e), "select"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                hass.states.async_set(e, call.data["option"], st.attributes)
                self.after(e, self.n[e], "select", hass)

        async def log_write(call):
            self.res.logs.append(dict(call.data))

        hass.services.async_register("light", "turn_on", light_turn_on)
        hass.services.async_register("light", "turn_off", light_turn_off)
        hass.services.async_register("select", "select_option", select_option)
        hass.services.async_register("system_log", "write", log_write)


async def run(
    text,
    bp_inputs,
    trigger,
    *,
    states,
    ages=None,
    drop=None,
    after=None,
    events=(),
    on_wait=None,
    on_delay=None,
    settle=0.15,
    interval=0.35,
    manual=False,
    skip_conditions=False,
    offset_s=0.0,
):
    """Run the blueprint once for `trigger` and return a Result."""
    for old, new in (
        ("verify_settle_s: 5", f"verify_settle_s: {settle}"),
        ("verify_interval_s: 60", f"verify_interval_s: {interval}"),
    ):
        text = text.replace(old, new)
    _clock[0] = (_real_now(dt_util.UTC), offset_s)
    with tempfile.TemporaryDirectory(prefix="hds-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)
        rig = Rig(hass, drop or (lambda *a: False), after)
        rig.register()
        now_ts = fake_now().timestamp()
        for entity_id, (state, attrs, ctx) in states.items():
            age_s = (ages or {}).get(entity_id, 0.0)
            hass.states.async_set(entity_id, state, attrs, context=ctx, timestamp=now_ts - age_s)
        hass.states.async_set(THIS, "on", {"id": SLUG}, timestamp=now_ts)
        await hass.async_block_till_done()

        valid = expand(text, bp_inputs)
        actions = await async_validate_actions_config(hass, valid["actions"])
        conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
        trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
        cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, None, "hds-test")
        script = Script(hass, actions, "hds-test", "automation", script_mode=valid["mode"])
        run_vars = {"trigger": {"platform": None}} if manual else {"trigger": trigger}
        run_vars["this"] = hass.states.get(THIS)
        variables = valid["variables"].async_render(hass, {**trigger_vars, **run_vars})

        tasks = []
        for delay, fn in events:

            async def later(delay=delay, fn=fn):
                await asyncio.sleep(delay)
                fn(hass)

            tasks.append(asyncio.ensure_future(later()))

        orig_delay = script_mod._ScriptRun._async_step_delay
        orig_wait = script_mod._ScriptRun._async_step_wait_template

        async def rec_delay(self):
            delay_s = self._get_pos_time_period_template(script_mod.CONF_DELAY).total_seconds()
            rig.res.delays.append(delay_s)
            if on_delay is not None:
                on_delay(len(rig.res.delays), delay_s, hass)
            return await orig_delay(self)

        async def rec_wait(self):
            timeout_s = self._get_timeout_seconds_from_action()
            rig.res.waits.append(timeout_s)
            if on_wait is not None:
                on_wait(len(rig.res.waits), timeout_s, hass)
            return await orig_wait(self)

        script_mod._ScriptRun._async_step_delay = rec_delay
        script_mod._ScriptRun._async_step_wait_template = rec_wait
        try:
            trace_mod.trace_clear()
            passed = True if skip_conditions else cond_fn(variables)
            rig.res.cond_passed = passed
            if passed:
                await script.async_run(variables, Context())
            rig.res.trace = trace_mod.trace_get(clear=False) or {}
            for elems in rig.res.trace.values():
                for el in elems:
                    res_d = el.as_dict().get("result") or {}
                    if "stop" in res_d:
                        rig.res.stop = res_d["stop"]
            await asyncio.gather(*tasks)
            await hass.async_block_till_done()
            for entity_id in states:
                st = hass.states.get(entity_id)
                rig.res.finals[entity_id] = (
                    (st.state, st.attributes.get("brightness"), st.attributes.get("rgb_color"), st.attributes.get("effect"))
                    if st
                    else None
                )
            return rig.res
        finally:
            script_mod._ScriptRun._async_step_delay = orig_delay
            script_mod._ScriptRun._async_step_wait_template = orig_wait
            _clock[0] = None
            await script.async_stop()
            await hass.async_stop()


async def run_triggers(text, bp_inputs, *, states, steps):
    """Attach real HA triggers and replay state transitions; return fired trigger ids/entities."""
    _clock[0] = None
    with tempfile.TemporaryDirectory(prefix="hds-trig-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)
        for entity_id, (state, attrs, ctx) in states.items():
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
            "hds-trig-test",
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
                await hass.async_block_till_done()
            return fired
        finally:
            if unsub:
                unsub()
            await hass.async_stop()


def dropped(entity, *nth):
    return lambda e, n, kind: e == entity and (not nth or n in nth)


def drop_any(*checks):
    return lambda e, n, kind: any(c(e, n, kind) for c in checks)


def set_state(entity, state, **attrs):
    def fn(hass):
        old = hass.states.get(entity)
        merged = {**(old.attributes if old else {}), **attrs}
        if state == "off" and "brightness" not in attrs:
            merged.pop("brightness", None)
        hass.states.async_set(entity, state, merged)

    return fn


def sends(res, entity, service=None):
    return len(res.sends(entity, service))


# Intended name differences between the three desired-state/dim-source template
# copies: top-level variables, post-settle `_now` variables, and per-retry `hds_`
# variables (live ring/screen targets). Anything else must match exactly.
#
# Each copy maps ONLY its own names, so a copy that reads another scope's
# variable keeps that foreign name visible and the comparison below fails (a
# global rename would hide it, since renames are Jinja-scope-blind). Names every
# copy legitimately reads as-is are shared inputs/constants, listed explicitly:
# off_start_hms, off_end_hms, off_window_enabled, dim_enabled_in, dim_entity_e,
# dim_ring_pct_val, dim_screen_pct_val, day_ring_pct_val, day_screen_pct_val.
DRIFT_RENAMES = {
    "top": [
        ("now_hms", "NOW"),
        ("in_off_window", "IN_OFF"),
        ("dim_source_ok", "DIM_OK"),
        ("is_dim", "IS_DIM"),
        ("desired_state", "DES"),
        ("desired_ring_pct", "RING_PCT"),
        ("desired_screen_pct", "SCREEN_PCT"),
    ],
    "post": [
        ("now_hms_post", "NOW"),
        ("in_off_window_now", "IN_OFF"),
        ("dim_source_ok_now", "DIM_OK"),
        ("is_dim_now", "IS_DIM"),
        ("desired_state_now", "DES"),
        ("desired_ring_pct_now", "RING_PCT"),
        ("desired_screen_pct_now", "SCREEN_PCT"),
    ],
    "live": [
        ("hds_now_hms", "NOW"),
        ("hds_in_off_window", "IN_OFF"),
        ("hds_dim_source_ok", "DIM_OK"),
        ("hds_is_dim", "IS_DIM"),
        ("hds_desired_state", "DES"),
        ("hds_live_ring_pct", "RING_PCT"),
        ("hds_live_screen_pct", "SCREEN_PCT"),
    ],
}
DRIFT_COPIES = ("top", "post", "live")

# The six desired-state/dim-source templates, one name per copy site.
DRIFT_GROUPS = [
    ("in_off_window", "in_off_window", "in_off_window_now", "hds_in_off_window"),
    ("dim_source_ok", "dim_source_ok", "dim_source_ok_now", "hds_dim_source_ok"),
    ("is_dim", "is_dim", "is_dim_now", "hds_is_dim"),
    ("desired_state", "desired_state", "desired_state_now", "hds_desired_state"),
    ("desired_ring_pct", "desired_ring_pct", "desired_ring_pct_now", "hds_live_ring_pct"),
    ("desired_screen_pct", "desired_screen_pct", "desired_screen_pct_now", "hds_live_screen_pct"),
]

# Every variable definition that looks like a desired-state/dim-source copy. A
# fourth copy added to the blueprint shows up here and fails the count below.
DRIFT_KNOWN = frozenset(
    name for group in DRIFT_GROUPS for name in group[1:]
) | frozenset({"now_hms", "now_hms_post", "hds_now_hms"})
DRIFT_STEMS = (
    "now_hms", "in_off_window", "dim_source_ok", "is_dim", "desired_state",
    "desired_ring_pct", "desired_screen_pct", "live_ring_pct", "live_screen_pct",
)


def drift_template_of(raw, name):
    """Return the raw template body of variable `name` (folded block or quoted scalar)."""
    m = re.search(
        r"(?m)^([ ]*)" + re.escape(name) + r": (?:>-\n((?:\1 [^\n]*\n)+)|\"([^\n]*)\"\n)",
        raw,
    )
    assert m is not None, f"template block {name} not found in blueprint"
    body = m.group(2) if m.group(2) is not None else m.group(3) + "\n"
    assert body.strip() != "", f"template block {name} is empty"
    return body


def drift_canonical(raw, name, copy):
    """Return the whitespace-collapsed template with only that copy's renames applied."""
    body = drift_template_of(raw, name)
    for old, new in DRIFT_RENAMES[copy]:
        body = re.sub(r"\b" + re.escape(old) + r"\b", new, body)
    return " ".join(body.split())


def drift_check(raw):
    """Return [(group, top, post, live)] canonical triples, one rename scope per copy."""
    out = []
    for group in DRIFT_GROUPS:
        c = [drift_canonical(raw, name, copy) for name, copy in zip(group[1:], DRIFT_COPIES)]
        out.append((group[0], *c))
    return out


def drift_foreign_names(raw, name, copy):
    """Return other copies' variable names still visible in this copy's body."""
    body = drift_template_of(raw, name)
    own = {old for old, _ in DRIFT_RENAMES[copy]}
    found = []
    for other in DRIFT_COPIES:
        if other == copy:
            continue
        for old, _ in DRIFT_RENAMES[other]:
            if old not in own and re.search(r"\b" + re.escape(old) + r"\b", body):
                found.append(old)
    return found


def drift_defined_names(raw):
    """Return every defined variable name that looks like a drift-copy template."""
    names = set()
    for m in re.finditer(r"(?m)^[ ]*(\w+)\s*:", raw):
        if any(stem in m.group(1) for stem in DRIFT_STEMS):
            names.add(m.group(1))
    return names


async def main():
    text = (ROOT / SOURCE).read_text()
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 1. Off window (day -> off, off -> day, midnight crossing, start == end disabled)
    cfg = full_inputs(off_active=True)
    r = await run(text, cfg, trig("off_start"), states=base_states(ring=("on", 128), screen=("on", 255)))
    assert r.finals[RING][:2] == ("off", None) and r.finals[SCREEN][:2] == ("off", None), r.finals
    assert sends(r, RING, "light.turn_off") == 1 and sends(r, SCREEN, "light.turn_off") == 1, r.calls
    assert r.logs == [], r.logs

    # Midnight crossing: off_start 22:00:00, off_end 06:00:00, test at 23:30 and 01:00 and 12:00
    now_local = _real_now()
    delta_2330 = (now_local.replace(hour=23, minute=30, second=0, microsecond=0) - now_local).total_seconds()
    delta_0100 = (now_local.replace(hour=1, minute=0, second=0, microsecond=0) - now_local).total_seconds()
    delta_1200 = (now_local.replace(hour=12, minute=0, second=0, microsecond=0) - now_local).total_seconds()
    mc_cfg = full_inputs(off_start="22:00:00", off_end="06:00:00")
    r_2330 = await run(text, mc_cfg, trig("ha_start"), states=base_states(), offset_s=delta_2330)
    assert r_2330.finals[RING][0] == "off" and r_2330.finals[SCREEN][0] == "off", r_2330.finals
    r_0100 = await run(text, mc_cfg, trig("ha_start"), states=base_states(), offset_s=delta_0100)
    assert r_0100.finals[RING][0] == "off" and r_0100.finals[SCREEN][0] == "off", r_0100.finals
    r_1200 = await run(text, mc_cfg, trig("ha_start"), states=base_states(ring=("off", None), screen=("off", None)), offset_s=delta_1200)
    assert r_1200.finals[RING][:2] == ("on", 127) and r_1200.finals[SCREEN][:2] == ("on", 255), r_1200.finals

    # start == end disables off window: off_start/off_end stops as no-op, ha_start reconciles to day/dim
    eq_cfg = full_inputs(off_start="00:00:00", off_end="00:00:00")
    r_eq_trig = await run(text, eq_cfg, trig("off_start"), states=base_states(), offset_s=delta_2330)
    assert r_eq_trig.calls == [] and r_eq_trig.finals[RING][0] == "on", r_eq_trig.calls
    r_eq_ha = await run(text, eq_cfg, trig("ha_start"), states=base_states(ring=("off", None), screen=("off", None)), offset_s=delta_0100)
    assert r_eq_ha.finals[RING][:2] == ("on", 127) and r_eq_ha.finals[SCREEN][:2] == ("on", 255), r_eq_ha.finals
    ok("off window: active turns both off, midnight crossing works, start == end disables off window")

    # 2. Dim period: sun.sun below_horizon vs above_horizon, dim_entity, dim_enabled=False
    r = await run(text, full_inputs(off_active=False), trig("dim_change", "sun.sun"),
                  states=base_states(sun="below_horizon", ring=("on", 128), screen=("on", 255)))
    assert r.finals[RING][:2] == ("on", 26) and r.finals[SCREEN][:2] == ("on", 38), r.finals
    # Off window beats dim period
    r = await run(text, full_inputs(off_active=True), trig("dim_change", "sun.sun"),
                  states=base_states(sun="below_horizon", ring=("on", 128), screen=("on", 255)))
    assert r.finals[RING][0] == "off" and r.finals[SCREEN][0] == "off", r.finals
    # dim_entity overrides sun.sun
    r = await run(text, full_inputs(off_active=False, dim_entity=DIM_SENSOR), trig("dim_change", DIM_SENSOR),
                  states=base_states(sun="above_horizon", dim="on"))
    assert r.finals[RING][:2] == ("on", 26) and r.finals[SCREEN][:2] == ("on", 38), r.finals
    # dim_enabled=False uses day levels even when below_horizon
    r = await run(text, full_inputs(off_active=False, dim_enabled=False), trig("ha_start"),
                  states=base_states(sun="below_horizon", ring=("on", 26), screen=("on", 38)))
    assert r.finals[RING][:2] == ("on", 127) and r.finals[SCREEN][:2] == ("on", 255), r.finals
    ok("dim period: sun.sun, off-window precedence, dim_entity override, and dim_enabled=False")

    # 3. Tolerance and colour/effect preservation
    # 50% = 128/255 (50.2%), 100% = 255/255; 126/255 -> 49% (within tol=2 of 50% -> skipped), 120/255 -> 47% (outside tol=2 -> corrected)
    st_tol = base_states(ring=("on", 126), screen=("on", 255))
    r = await run(text, full_inputs(off_active=False), trig("ha_start"), states=st_tol)
    assert r.calls == [], f"expected no calls within tolerance, got {r.calls}"
    st_out_tol = base_states(ring=("on", 120), screen=("on", 255))
    r = await run(text, full_inputs(off_active=False), trig("ha_start"), states=st_out_tol)
    assert len(r.calls) == 1 and r.calls[0][0] == "light.turn_on" and r.calls[0][1] == RING, r.calls
    assert dict(r.calls[0][2]) == {"brightness_pct": 50}, r.calls[0]
    assert r.finals[RING][2:] == ((0, 255, 0), "solid"), r.finals[RING]
    ok("tolerance & colour/effect preservation: skips within tol, sends brightness_pct only")

    # 4. Loop avoidance: own write moves light onto target -> manual_change condition blocks
    r = await run(text, full_inputs(off_active=False), trig("manual_change", RING, "on", "on"),
                  states=base_states(ring=("on", 128), screen=("on", 255)))
    assert r.cond_passed is False and r.calls == [], (r.cond_passed, r.calls)
    r = await run(text, full_inputs(off_active=True), trig("manual_change", SCREEN, "on", "off"),
                  states=base_states(ring=("off", None), screen=("off", None)))
    assert r.cond_passed is False and r.calls == [], (r.cond_passed, r.calls)
    ok("loop avoidance: on-target light fails manual_change condition")

    # 5. Manual change corrected (brightness or state off target passes condition and reconciles)
    r = await run(text, full_inputs(off_active=False), trig("manual_change", SCREEN, "on", "off"),
                  states=base_states(ring=("on", 128), screen=("off", None)))
    assert r.cond_passed is True and r.finals[SCREEN][:2] == ("on", 255), (r.cond_passed, r.finals)
    assert sends(r, RING) == 0 and sends(r, SCREEN, "light.turn_on") == 1, r.calls
    r = await run(text, full_inputs(off_active=False), trig("manual_change", RING, "on", "on"),
                  states=base_states(ring=("on", 200), screen=("on", 255)))
    assert r.cond_passed is True and r.finals[RING][:2] == ("on", 127), (r.cond_passed, r.finals)
    ok("manual change corrected: off-target screen or ring reconciled")

    # 6. Unavailable/unknown/offline -> immediate no-op with zero settle wait
    for desc, mod in (
        ("ring unavailable", {RING: ("unavailable", {}, None)}),
        ("screen unknown", {SCREEN: ("unknown", {}, None)}),
        ("online unavailable", {ONLINE: ("unavailable", {}, None)}),
        ("online off", {ONLINE: ("off", {}, None)}),
    ):
        r = await run(text, full_inputs(off_active=False, boot_settle=5), trig("ha_start"),
                      states=base_states(**mod))
        assert r.calls == [] and r.delays == [] and r.waits == [] and r.logs == [], (
            desc, r.calls, r.delays, r.waits, r.logs,
        )
        assert r.stop == "Online sensor or light is unavailable/unknown/offline; no-op.", (desc, r.stop)
    ok("unavailable/unknown/offline: immediate no-op with zero settle wait")

    # 7. Boot/connect settle computed from last_changed (with and without online_entity)
    r_wait = await run(text, full_inputs(off_active=False, boot_settle=0.6), trig("device_back", ONLINE),
                       states=base_states(ring=("off", None)), ages={ONLINE: 0.0})
    assert len(r_wait.delays) == 1 and abs(r_wait.delays[0] - 0.6) <= 0.01, r_wait.delays
    assert r_wait.finals[RING][:2] == ("on", 127), r_wait.finals

    # Restarted run 0.4 s later only waits remaining 0.2 s (not a fresh 0.6 s)
    r_rest = await run(text, full_inputs(off_active=False, boot_settle=0.6), trig("device_back", ONLINE),
                       states=base_states(ring=("off", None)), ages={ONLINE: 0.4})
    assert len(r_rest.delays) == 1 and abs(r_rest.delays[0] - 0.2) <= 0.01, r_rest.delays
    assert r_rest.finals[RING][:2] == ("on", 127), r_rest.finals

    # Already past boot_settle -> zero settle delay requested
    r_done = await run(text, full_inputs(off_active=False, boot_settle=0.6), trig("device_back", ONLINE),
                       states=base_states(ring=("off", None)), ages={ONLINE: 0.7})
    assert r_done.delays == [] and r_done.finals[RING][:2] == ("on", 127), (r_done.delays, r_done.finals)

    # Without online_entity, uses newest last_changed of the two lights
    no_online_cfg = inputs(off_active=False, boot_settle=0.6)
    r_no_on = await run(text, no_online_cfg, trig("device_back", RING),
                        states=base_states(ring=("off", None)), ages={RING: 0.35, SCREEN: 1.0})
    assert len(r_no_on.delays) == 1 and abs(r_no_on.delays[0] - 0.25) <= 0.01, r_no_on.delays
    assert r_no_on.finals[RING][:2] == ("on", 127), r_no_on.finals

    # Override activated during settle aborts after settle
    r_ov_settle = await run(
        text,
        full_inputs(off_active=False, boot_settle=0.4),
        trig("device_back", ONLINE),
        states=base_states(ring=("off", None)),
        ages={ONLINE: 0.0},
        on_delay=lambda idx, sec, hass: hass.loop.call_soon(set_state(OVERRIDE, "on"), hass) if idx == 1 else None,
    )
    assert len(r_ov_settle.delays) == 1 and abs(r_ov_settle.delays[0] - 0.4) <= 0.01, r_ov_settle.delays
    assert r_ov_settle.calls == [] and r_ov_settle.stop == "Automation override became active; no-op.", (
        r_ov_settle.calls, r_ov_settle.stop,
    )
    ok("boot/connect settle: computed from last_changed, handles restart and mid-settle abort")

    # 8. night_mode_select: set to Off, already Off, no Off option / unavailable
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(nm="Sunset to Sunrise"))
    assert sends(r, NM_SELECT, "select.select_option") == 1 and r.finals[NM_SELECT][0] == "Off", (r.calls, r.finals)
    assert r.logs == [], r.logs

    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(nm="Off"))
    assert sends(r, NM_SELECT) == 0, r.calls

    no_off_st = base_states()
    no_off_st[NM_SELECT] = ("Auto", {"options": ["Auto", "Disabled"]}, None)
    r = await run(text, full_inputs(off_active=False), trig("ha_start"), states=no_off_st)
    assert sends(r, NM_SELECT) == 0 and r.logs == [], (r.calls, r.logs)
    ok("night_mode_select: sets to Off, skips when already Off or missing Off option")

    # 9. Verify, retry, give-up warning, and stale/blocked drop
    # (a) Dropped once on light_on, light_off, and select -> each re-sent once, no warning
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(ring=("off", None), nm="Sunset to Sunrise"),
                  drop=drop_any(dropped(RING, 1), dropped(NM_SELECT, 1)))
    assert sends(r, RING, "light.turn_on") == 2 and sends(r, NM_SELECT, "select.select_option") == 2, r.calls
    assert r.logs == [] and r.finals[RING][:2] == ("on", 127) and r.finals[NM_SELECT][0] == "Off", (r.logs, r.finals)

    r = await run(text, full_inputs(off_active=True), trig("off_start"),
                  states=base_states(screen=("on", 255), ring=("off", None)),
                  drop=dropped(SCREEN, 1))
    assert sends(r, SCREEN, "light.turn_off") == 2 and r.finals[SCREEN][0] == "off" and r.logs == [], (r.calls, r.logs)

    # (b) Dropped every time -> 4 sends and one system_log.write warning (light_on, light_off, select)
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(ring=("off", None), screen=("on", 255)),
                  drop=dropped(RING))
    assert sends(r, RING) == 4 and sends(r, SCREEN) == 0, r.calls
    assert len(r.logs) == 1 and r.logs[0]["level"] == "warning", r.logs
    assert r.logs[0]["logger"] == "blueprints.halo_display_sync", r.logs
    assert RING in r.logs[0]["message"] and THIS in r.logs[0]["message"] and "4 sends" in r.logs[0]["message"], r.logs

    r = await run(text, full_inputs(off_active=True), trig("off_start"),
                  states=base_states(ring=("off", None), screen=("on", 255)),
                  drop=dropped(SCREEN))
    assert sends(r, SCREEN, "light.turn_off") == 4 and len(r.logs) == 1 and "target off" in r.logs[0]["message"], (r.calls, r.logs)

    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(nm="Sunset to Sunrise"),
                  drop=dropped(NM_SELECT))
    assert sends(r, NM_SELECT, "select.select_option") == 4 and len(r.logs) == 1 and "target Off" in r.logs[0]["message"], (r.calls, r.logs)

    # (c) Changed externally during wait -> no re-send, no warning
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(ring=("off", None)),
                  drop=dropped(RING),
                  events=[(0.05, set_state(RING, "on", brightness=200))])
    assert sends(r, RING) == 1 and r.logs == [], (r.calls, r.logs)

    # (d) Override or blocker activated during wait -> dropped, no re-send, no warning
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(ring=("off", None)),
                  drop=dropped(RING),
                  events=[(0.05, set_state(BLOCKER_A, "on"))])
    assert sends(r, RING) == 1 and r.logs == [], (r.calls, r.logs)

    # (e) Target flipped (sun went below_horizon during day retry) -> stale 50% entry dropped, no warning
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(ring=("off", None), sun="above_horizon"),
                  drop=dropped(RING),
                  events=[(0.05, set_state("sun.sun", "below_horizon"))])
    assert sends(r, RING) == 1 and r.logs == [], (r.calls, r.logs)
    ok("verify & retry: re-sends once, warns after 4 sends, drops on external/control/target change")

    # 10. Manual run (no trigger) reconciles; obeys override/blockers even if conditions skipped
    r = await run(text, full_inputs(off_active=False), None,
                  states=base_states(ring=("off", None), nm="Sunset to Sunrise"),
                  manual=True, skip_conditions=True)
    assert r.finals[RING][:2] == ("on", 127) and r.finals[NM_SELECT][0] == "Off", (r.calls, r.finals)
    r = await run(text, full_inputs(off_active=False), None,
                  states=base_states(ring=("off", None), override="on"),
                  manual=True, skip_conditions=True)
    assert r.calls == [], r.calls
    ok("manual run: reconciles when clear, no-op when override active")

    # 11. Override ON = nothing, override OFF = reconcile
    r = await run(text, full_inputs(off_active=False), trig("ha_start"),
                  states=base_states(ring=("off", None), override="on"))
    assert r.cond_passed is False and r.calls == [], (r.cond_passed, r.calls)
    r = await run(text, full_inputs(off_active=False), trig("override_off", OVERRIDE, "on", "off"),
                  states=base_states(ring=("off", None), override="off"))
    assert r.cond_passed is True and r.finals[RING][:2] == ("on", 127), (r.cond_passed, r.finals)
    ok("override control: ON skips everything, OFF reconciles")

    # 12. Blocker held then released & extra_conditions
    r = await run(text, full_inputs(off_active=False), trig("blocker_released", BLOCKER_A, "on", "off"),
                  states=base_states(ring=("off", None), blocker_a="off", blocker_b="on"))
    assert r.cond_passed is False and r.calls == [], (r.cond_passed, r.calls)
    r = await run(text, full_inputs(off_active=False), trig("blocker_released", BLOCKER_B, "on", "off"),
                  states=base_states(ring=("off", None), blocker_a="off", blocker_b="off"))
    assert r.cond_passed is True and r.finals[RING][:2] == ("on", 127), (r.cond_passed, r.finals)
    r = await run(
        text,
        full_inputs(off_active=False, extra_conditions=[{"condition": "state", "entity_id": DIM_SENSOR, "state": "on"}]),
        trig("ha_start"),
        states=base_states(ring=("off", None), dim="off"),
    )
    assert r.cond_passed is False and r.calls == [], (r.cond_passed, r.calls)
    ok("blocker & extra_conditions: held while any blocker ON or extra_conditions fail; reconciles when clear")

    # 13. Real HA trigger filtering: rgb_color ignored, sun elevation ignored, unavailable->on hits device_back only
    trig_cfg = full_inputs(off_active=False, manual_grace=0.15)
    fired = await run_triggers(
        text,
        trig_cfg,
        states=base_states(ring=("on", 128), screen=("on", 255), online="on", sun="above_horizon"),
        steps=[
            # rgb_color change on ring must NOT fire manual_change
            ("set", RING, "on", {"supported_color_modes": ["rgb"], "brightness": 128, "rgb_color": (0, 0, 255), "effect": "solid"}),
            ("sleep", 0.25),
            # sun.sun elevation update while still above_horizon must NOT fire dim_change
            ("set", "sun.sun", "above_horizon", {"elevation": 15.0}),
            ("sleep", 0.05),
            # sun.sun horizon change MUST fire dim_change
            ("set", "sun.sun", "below_horizon", {"elevation": -1.0}),
            ("sleep", 0.05),
            # ring brightness change MUST fire manual_change after manual_grace
            ("set", RING, "on", {"supported_color_modes": ["rgb"], "brightness": 220, "rgb_color": (0, 0, 255), "effect": "solid"}),
            ("sleep", 0.25),
            # screen on -> off MUST fire manual_change (state)
            ("set", SCREEN, "off", {"supported_color_modes": ["brightness"]}),
            ("sleep", 0.25),
            # online_entity off -> on MUST fire device_back
            ("set", ONLINE, "off", {}),
            ("sleep", 0.05),
            ("set", ONLINE, "on", {}),
            ("sleep", 0.05),
            # unavailable -> on MUST fire device_back only (NOT manual_change)
            ("set", RING, "unavailable", {}),
            ("sleep", 0.05),
            ("set", RING, "on", {"supported_color_modes": ["rgb"], "brightness": 128, "rgb_color": (0, 0, 255), "effect": "solid"}),
            ("sleep", 0.25),
        ],
    )
    assert fired == [
        ("dim_change", "sun.sun", None),
        ("manual_change", RING, "brightness"),
        ("manual_change", SCREEN, None),
        ("device_back", ONLINE, None),
        ("device_back", RING, None),
    ], f"unexpected fired triggers: {fired}"
    ok("real HA triggers: rgb_color & sun elevation ignored; dim_change, manual_change, device_back fire cleanly")

    # 14. Regression (1): failed write + rgb_color-only change during verify wait -> 4 sends + warning
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("ha_start"),
        states=base_states(ring=("on", 200), screen=("on", 255)),
        drop=dropped(RING),
        on_wait=lambda idx, sec, hass: hass.loop.call_soon(
            set_state(RING, "on", brightness=200, rgb_color=(0, 0, 255)), hass
        ) if idx == 1 else None,
    )
    assert sends(r, RING, "light.turn_on") == 4, r.calls
    assert len(r.waits) == 4 and all(abs(w - 0.15) <= 0.01 for w in r.waits), r.waits
    assert len(r.delays) == 3 and all(abs(d - 0.20) <= 0.01 for d in r.delays), r.delays
    assert len(r.logs) == 1 and r.logs[0]["level"] == "warning" and "4 sends" in r.logs[0]["message"], r.logs
    assert r.finals[RING][2] == (0, 0, 255), r.finals[RING]
    ok("regression 1: rgb_color-only change during verify wait still retries 4 sends and warns")

    # 15. Regression (2): failed write + rgb_color-only change during retry delay -> 4 sends + warning
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("ha_start"),
        states=base_states(ring=("on", 200), screen=("on", 255)),
        drop=dropped(RING),
        on_delay=lambda idx, sec, hass: hass.loop.call_soon(
            set_state(RING, "on", brightness=200, rgb_color=(128, 0, 255)), hass
        ) if idx == 1 else None,
    )
    assert sends(r, RING, "light.turn_on") == 4, r.calls
    assert len(r.waits) == 4 and all(abs(w - 0.15) <= 0.01 for w in r.waits), r.waits
    assert len(r.delays) == 3 and all(abs(d - 0.20) <= 0.01 for d in r.delays), r.delays
    assert len(r.logs) == 1 and r.logs[0]["level"] == "warning" and "4 sends" in r.logs[0]["message"], r.logs
    assert r.finals[RING][2] == (128, 0, 255), r.finals[RING]
    ok("regression 2: rgb_color-only change during retry delay still retries 4 sends and warns")

    # 16. Regression (3): real brightness change during verify -> dropped, no warning
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("ha_start"),
        states=base_states(ring=("on", 200), screen=("on", 255)),
        drop=dropped(RING),
        on_wait=lambda idx, sec, hass: hass.loop.call_soon(
            set_state(RING, "on", brightness=150), hass
        ) if idx == 1 else None,
    )
    assert sends(r, RING) == 1 and r.logs == [] and r.delays == [] and r.finals[RING][:2] == ("on", 150), (
        r.calls, r.logs, r.delays, r.finals,
    )
    ok("regression 3: real brightness change during verify drops retry with no warning")

    # 17. Regression (4): sun.sun unavailable outside off window with lights at dim -> no writes, stop reason
    for bad_sun in ("unavailable", "unknown"):
        r = await run(
            text,
            full_inputs(off_active=False),
            trig("ha_start"),
            states=base_states(sun=bad_sun, ring=("on", 26), screen=("on", 38)),
        )
        assert r.calls == [] and r.logs == [] and r.delays == [] and r.waits == [], (bad_sun, r.calls, r.delays)
        assert r.stop == "Dim source unavailable; no-op.", (bad_sun, r.stop)
        assert r.finals[RING][:2] == ("on", 26) and r.finals[SCREEN][:2] == ("on", 38), r.finals
        r_mc = await run(
            text,
            full_inputs(off_active=False),
            trig("manual_change", RING, "on", "on"),
            states=base_states(sun=bad_sun, ring=("on", 26), screen=("on", 38)),
        )
        assert r_mc.cond_passed is False and r_mc.calls == [], (bad_sun, r_mc.cond_passed, r_mc.calls)
    ok("regression 4: sun.sun unavailable/unknown outside off window holds dim levels with stop reason")

    # 18. Regression (5): dim_entity unavailable/unknown outside off window -> no writes, stop reason
    for bad_dim in ("unavailable", "unknown"):
        r = await run(
            text,
            full_inputs(off_active=False, dim_entity=DIM_SENSOR),
            trig("ha_start"),
            states=base_states(dim=bad_dim, ring=("on", 26), screen=("on", 38)),
        )
        assert r.calls == [] and r.logs == [] and r.delays == [] and r.waits == [], (bad_dim, r.calls, r.delays)
        assert r.stop == "Dim source unavailable; no-op.", (bad_dim, r.stop)
        assert r.finals[RING][:2] == ("on", 26) and r.finals[SCREEN][:2] == ("on", 38), r.finals
        r_mc = await run(
            text,
            full_inputs(off_active=False, dim_entity=DIM_SENSOR),
            trig("manual_change", RING, "on", "on"),
            states=base_states(dim=bad_dim, ring=("on", 26), screen=("on", 38)),
        )
        assert r_mc.cond_passed is False and r_mc.calls == [], (bad_dim, r_mc.cond_passed, r_mc.calls)
    ok("regression 5: dim_entity unavailable/unknown outside off window holds dim levels with stop reason")

    # 19. Regression (6): sun.sun unavailable inside off window -> lights still turned off
    r = await run(
        text,
        full_inputs(off_active=True),
        trig("off_start"),
        states=base_states(sun="unavailable", ring=("on", 26), screen=("on", 38)),
    )
    assert r.stop is None and sends(r, RING, "light.turn_off") == 1 and sends(r, SCREEN, "light.turn_off") == 1, (
        r.stop, r.calls,
    )
    assert r.finals[RING][:2] == ("off", None) and r.finals[SCREEN][:2] == ("off", None), r.finals
    ok("regression 6: sun.sun unavailable inside off window still turns both lights off")

    # 20. Regression (7): sun.sun (and dim_entity) unavailable -> valid fires real dim_change and reconciles
    fired_sun_rec = await run_triggers(
        text,
        full_inputs(off_active=False),
        states=base_states(sun="unavailable"),
        steps=[
            ("set", "sun.sun", "below_horizon", {"elevation": -1.0}),
            ("sleep", 0.05),
        ],
    )
    assert fired_sun_rec == [("dim_change", "sun.sun", None)], fired_sun_rec
    fired_dim_rec = await run_triggers(
        text,
        full_inputs(off_active=False, dim_entity=DIM_SENSOR),
        states=base_states(dim="unavailable"),
        steps=[
            ("set", DIM_SENSOR, "on", {}),
            ("sleep", 0.05),
        ],
    )
    assert fired_dim_rec == [("dim_change", DIM_SENSOR, None)], fired_dim_rec
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("dim_change", "sun.sun", "unavailable", "below_horizon"),
        states=base_states(sun="below_horizon", ring=("on", 128), screen=("on", 255)),
    )
    assert r.finals[RING][:2] == ("on", 26) and r.finals[SCREEN][:2] == ("on", 38), r.finals
    ok("regression 7: unavailable -> valid fires real dim_change trigger and reconciles")

    # 21. Regression (8): dim source goes unavailable during retry delay -> entry dropped
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("ha_start"),
        states=base_states(sun="above_horizon", ring=("off", None), screen=("on", 255)),
        drop=dropped(RING),
        on_delay=lambda idx, sec, hass: hass.loop.call_soon(set_state("sun.sun", "unavailable"), hass) if idx == 1 else None,
    )
    assert sends(r, RING) == 1 and r.logs == [] and len(r.delays) == 1 and abs(r.delays[0] - 0.20) <= 0.01, (
        r.calls, r.logs, r.delays,
    )
    r_dim = await run(
        text,
        full_inputs(off_active=False, dim_entity=DIM_SENSOR),
        trig("ha_start"),
        states=base_states(dim="off", ring=("off", None), screen=("on", 255)),
        drop=dropped(RING),
        on_delay=lambda idx, sec, hass: hass.loop.call_soon(set_state(DIM_SENSOR, "unavailable"), hass) if idx == 1 else None,
    )
    assert sends(r_dim, RING) == 1 and r_dim.logs == [] and len(r_dim.delays) == 1, (
        r_dim.calls, r_dim.logs, r_dim.delays,
    )
    ok("regression 8: dim source becoming unavailable during retry delay drops entry without warning")

    # 22. Regression (9): tolerance 0 agrees across reconcile, manual_change condition, and verify
    for pct, br_on, br_off_by_1 in ((10, 26, 23), (15, 38, 36), (50, 127, 125), (100, 255, 252)):
        tol0_cfg = full_inputs(
            off_active=False,
            day_ring_pct=pct,
            day_screen_pct=pct,
            dim_ring_pct=pct,
            dim_screen_pct=pct,
            tolerance_pct=0,
        )
        # On-target round-trip: reconcile skips, condition blocks, succeeded write exits verify early
        for br_cur in (br_on, 128) if pct == 50 else (br_on,):
            r_ok = await run(text, tol0_cfg, trig("ha_start"),
                             states=base_states(ring=("on", br_cur), screen=("on", br_cur)))
            assert r_ok.calls == [] and r_ok.delays == [], (pct, br_cur, r_ok.calls, r_ok.delays)
            r_mc_ok = await run(text, tol0_cfg, trig("manual_change", RING, "on", "on"),
                                states=base_states(ring=("on", br_cur), screen=("on", br_cur)))
            assert r_mc_ok.cond_passed is False and r_mc_ok.calls == [], (pct, br_cur, r_mc_ok.cond_passed)

        # Off-by-1%: reconcile sends, condition passes, verify retries if dropped
        r_fix = await run(text, tol0_cfg, trig("ha_start"),
                          states=base_states(ring=("on", br_off_by_1), screen=("on", br_on)))
        assert sends(r_fix, RING, "light.turn_on") == 1 and r_fix.delays == [] and r_fix.logs == [], (
            pct, br_off_by_1, r_fix.calls, r_fix.delays, r_fix.logs,
        )
        assert r_fix.finals[RING][:2] == ("on", br_on), (pct, r_fix.finals[RING])
        r_mc_bad = await run(text, tol0_cfg, trig("manual_change", RING, "on", "on"),
                             states=base_states(ring=("on", br_off_by_1), screen=("on", br_on)))
        assert r_mc_bad.cond_passed is True and sends(r_mc_bad, RING, "light.turn_on") == 1, (
            pct, br_off_by_1, r_mc_bad.cond_passed, r_mc_bad.calls,
        )
        r_drop = await run(text, tol0_cfg, trig("ha_start"),
                           states=base_states(ring=("on", br_off_by_1), screen=("on", br_on)),
                           drop=dropped(RING))
        assert sends(r_drop, RING, "light.turn_on") == 4 and len(r_drop.logs) == 1, (
            pct, br_off_by_1, r_drop.calls, r_drop.logs,
        )
    ok("regression 9: tolerance 0 agrees across reconcile, condition, and verify for 10/15/50/100%")

    # 23. Half-take: a write turns the light on but at the wrong brightness. Verify
    # sees power/brightness moved since the send, drops the entry (no retry, no
    # warning), and the manual_change trigger plus off-target condition correct it
    # after the grace period.
    def half_take(entity, nth, kind, hass):
        if entity == RING and kind == "light_on" and nth == 1:
            st = hass.states.get(entity)
            hass.states.async_set(entity, "on", {**st.attributes, "brightness": 200})

    r = await run(
        text,
        full_inputs(off_active=False),
        trig("ha_start"),
        states=base_states(ring=("off", None), screen=("on", 255)),
        after=half_take,
    )
    assert sends(r, RING, "light.turn_on") == 1 and sends(r, SCREEN) == 0, r.calls
    assert r.logs == [] and r.delays == [], (r.logs, r.delays)
    assert r.finals[RING][:2] == ("on", 200), r.finals
    ok("half-take: write landing at the wrong brightness is dropped without retry or warning")

    # The half-take replays as real HA state triggers: off -> on at the wrong
    # level fires manual_change after the grace; an rgb_color-only update in
    # between fires nothing.
    trig_half = full_inputs(off_active=False, manual_grace=0.15)
    fired_half = await run_triggers(
        text,
        trig_half,
        states=base_states(ring=("off", None), screen=("on", 255), sun="above_horizon"),
        steps=[
            ("set", RING, "on", {"supported_color_modes": ["rgb"], "brightness": 200,
                                 "rgb_color": (0, 255, 0), "effect": "solid"}),
            ("sleep", 0.05),
            ("set", RING, "on", {"supported_color_modes": ["rgb"], "brightness": 200,
                                 "rgb_color": (0, 0, 255), "effect": "solid"}),
            ("sleep", 0.25),
        ],
    )
    assert fired_half == [("manual_change", RING, None)], fired_half

    # The fired manual_change run sees the wrong brightness as off target and corrects it.
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("manual_change", RING, "on", "on"),
        states=base_states(ring=("on", 200), screen=("on", 255)),
    )
    assert r.cond_passed is True, r.cond_passed
    assert sends(r, RING, "light.turn_on") == 1 and r.finals[RING][:2] == ("on", 127), (
        r.calls, r.finals,
    )
    # Negative control: the ring already at its target must not pass the
    # off-target condition and must send nothing, so the correction above is
    # meaningful (replacing the condition with `{{ true }}` fails this run).
    r = await run(
        text,
        full_inputs(off_active=False),
        trig("manual_change", RING, "on", "on"),
        states=base_states(ring=("on", 127), screen=("on", 255)),
    )
    assert r.cond_passed is False and r.calls == [], (r.cond_passed, r.calls)
    ok("half-take corrected: manual_change fires after grace and reconciles the wrong brightness")

    # 24. Drift guard: the top-level, post-settle, and per-retry desired-state and
    # dim-source templates stay identical apart from the intended per-copy
    # renames. Each copy is canonicalized with only its own renames, so a stale
    # cross-scope reference keeps its foreign name visible and fails below.
    for group, top, post, live in drift_check(text):
        assert top == post == live, (group, top, post, live)
    for label, top_name, post_name, live_name in DRIFT_GROUPS:
        for name, copy in zip((top_name, post_name, live_name), DRIFT_COPIES):
            foreign = drift_foreign_names(text, name, copy)
            assert foreign == [], (label, copy, name, foreign)
    assert drift_defined_names(text) == set(DRIFT_KNOWN), (
        sorted(drift_defined_names(text) ^ set(DRIFT_KNOWN)),
    )
    ok("drift guard: top-level, post-settle, and per-retry desired-state templates match")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
