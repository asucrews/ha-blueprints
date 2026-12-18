"""Offline HA Script-runtime checks for light_brightness_window; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. The blueprint is
expanded, its variables rendered and its actions run on a bare Home Assistant core, one trigger at
a time (the trigger object is passed in, so no clock waiting). Fake `light`, `number`, `scene` and
`system_log` services capture every call and either apply the state or "drop" it (raise an error
and leave the state untouched), which is how a device that did not respond looks.
Usage: python tests/light_brightness_window_runtime.py
Fixtures use generic entities. The 1.1.1 baseline is read from Git, never downloaded.
"""

import asyncio
from datetime import timedelta
from pathlib import Path
import subprocess
import tempfile
import time

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import Context, State
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import condition as condition_helper, config_validation as cv
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/light_brightness_window/v1/light_brightness_window.yaml"
BASELINE = "7eba54d"  # 1.1.1

LA, LB = "light.example_a", "light.example_b"
NA, NB = "number.example_a_on_level", "number.example_b_on_level"
Y_HELPER = "input_number.example_window_pct"
N_HELPER = "input_number.example_normal_pct"
OVERRIDE = "input_boolean.example_override"
BLOCKER = "binary_sensor.example_blocker"
OCC = "binary_sensor.example_occupied"
THIS = "automation.example_lbw"
SLUG = "example_lbw"

_real_now = dt_util.now
_offset = [0]


def fake_now(time_zone=None):
    return _real_now(time_zone) + timedelta(seconds=_offset[0])


dt_util.now = fake_now


def hms(minutes):
    return (_real_now() + timedelta(minutes=minutes)).strftime("%H:%M:00")


def window(side):
    """Static window times: 'in' brackets the current time, 'out' is later today/tomorrow."""
    return (hms(-120), hms(120)) if side == "in" else (hms(120), hms(240))


def inputs(side="in", **extra):
    start, end = window(side)
    base = {
        "lights": [LA, LB],
        "on_level_entities": [NA, NB],
        "window_start": start,
        "window_end": end,
        "window_brightness_pct": 20,
        "normal_brightness_pct": 100,
    }
    base.update(extra)
    return base


def full_inputs(side="in", **extra):
    """Every optional input configured, for parity runs."""
    return inputs(
        side,
        window_brightness_helper=Y_HELPER,
        normal_brightness_helper=N_HELPER,
        occupancy_entity=OCC,
        automation_override=OVERRIDE,
        blocking_entities=[BLOCKER],
        **extra,
    )


def light_state(spec, parent=False):
    state, brightness = spec
    attrs = {"supported_color_modes": ["brightness"]}
    if state == "on" and brightness is not None:
        attrs["brightness"] = brightness
    return state, attrs, (Context(parent_id="p") if parent else None)


def base_states(a=("on", 255), b=("on", 255), na="254", nb="254", **extra):
    out = {LA: light_state(a), LB: light_state(b)}
    for ent, val in ((NA, na), (NB, nb)):
        out[ent] = (val, {"max": 255, "min": 0}, None)
    out[Y_HELPER] = ("20", {}, None)
    out[N_HELPER] = ("100", {}, None)
    out[OVERRIDE] = ("off", {}, None)
    out[BLOCKER] = ("off", {}, None)
    out[OCC] = ("off", {}, None)
    out.update(extra)
    return out


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {"id": SLUG, "alias": "Example LBW", "use_blueprint": {"path": "test.yaml", "input": bp_inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def trig(trig_id, entity=None, frm=None, to=None):
    out = {"platform": "test", "id": trig_id, "entity_id": entity}
    if frm is not None:
        out["from_state"] = State(entity or Y_HELPER, frm)
        out["to_state"] = State(entity or Y_HELPER, to)
    return out


class Result:
    def __init__(self):
        self.calls = []
        self.logs = []
        self.elapsed = 0.0
        self.finals = {}

    def sends(self, entity, service=None):
        return [c for c in self.calls if c[1] == entity and (service is None or c[0] == service)]

    def services(self, *names):
        return [c for c in self.calls if c[0] in names]

    def seq(self):
        return [c for c in self.calls]


class Rig:
    def __init__(self, hass, drop, drop_scene, after=None):
        self.hass = hass
        self.drop = drop
        self.drop_scene = drop_scene
        self.after = after or (lambda *a: None)
        self.n = {}
        self.snap = {}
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
                if self.drop(e, self.bump(e), "light"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                br = round(float(call.data["brightness_pct"]) * 2.55)
                hass.states.async_set(e, "on", {**st.attributes, "brightness": br})
                self.after(e, self.n[e], "light", hass)

        async def number_set(call):
            data = tuple(sorted((k, v) for k, v in call.data.items() if k != "entity_id"))
            for e in self.ents(call):
                self.res.calls.append(("number.set_value", e, data))
                if self.drop(e, self.bump(e), "number"):
                    raise HomeAssistantError("device did not respond")
                st = hass.states.get(e)
                hass.states.async_set(e, str(float(call.data["value"])), st.attributes)
                self.after(e, self.n[e], "number", hass)

        async def scene_create(call):
            sid = call.data["scene_id"]
            snap = tuple(call.data["snapshot_entities"])
            self.res.calls.append(("scene.create", f"scene.{sid}", snap))
            self.snap[f"scene.{sid}"] = {
                e: hass.states.get(e).attributes.get("brightness") for e in snap if hass.states.get(e)
            }
            hass.states.async_set(f"scene.{sid}", "2026-01-01T00:00:00+00:00", {})

        async def scene_delete(call):
            for e in self.ents(call):
                self.res.calls.append(("scene.delete", e, ()))
                hass.states.async_remove(e)

        async def scene_turn_on(call):
            data = tuple(sorted((k, v) for k, v in call.data.items() if k != "entity_id"))
            for e in self.ents(call):
                self.res.calls.append(("scene.turn_on", e, data))
                if self.drop_scene:
                    raise HomeAssistantError("device did not respond")
                for light, br in self.snap.get(e, {}).items():
                    st = hass.states.get(light)
                    hass.states.async_set(light, "on", {**st.attributes, "brightness": br})

        async def log_write(call):
            self.res.logs.append(dict(call.data))

        hass.services.async_register("light", "turn_on", light_turn_on)
        hass.services.async_register("number", "set_value", number_set)
        hass.services.async_register("scene", "create", scene_create)
        hass.services.async_register("scene", "delete", scene_delete)
        hass.services.async_register("scene", "turn_on", scene_turn_on)
        hass.services.async_register("system_log", "write", log_write)


async def run(
    text,
    bp_inputs,
    trigger,
    *,
    states,
    drop=None,
    drop_scene=False,
    after=None,
    events=(),
    settle=0.3,
    interval=0.8,
    scenes=(),
    manual=False,
):
    """Run the actions once for `trigger` and return a Result.

    drop(entity, nth_send, kind) -> True to drop that send. events: (delay_s, fn(hass)) run in the
    background while the verify waits. scenes: lights that already have a snapshot scene.
    """
    for old, new in (
        ("verify_settle_s: 5", f"verify_settle_s: {settle}"),
        ("verify_interval_s: 60", f"verify_interval_s: {interval}"),
    ):
        text = text.replace(old, new)
    _offset[0] = 0
    with tempfile.TemporaryDirectory(prefix="lbw-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        rig = Rig(hass, drop or (lambda *a: False), drop_scene, after)
        rig.register()
        for entity_id, (state, attrs, ctx) in states.items():
            hass.states.async_set(entity_id, state, attrs, context=ctx)
        hass.states.async_set(THIS, "on", {"id": SLUG})
        for light in scenes:
            sid = f"scene.lbw_{SLUG}_{light.split('.', 1)[1]}"
            rig.snap[sid] = {light: 77}
            hass.states.async_set(sid, "2026-01-01T00:00:00+00:00", {})
        # Settle the seeded states so every last_updated is older than the first send.
        await hass.async_block_till_done()
        await asyncio.sleep(0.02)

        valid = expand(text, bp_inputs)
        actions = await async_validate_actions_config(hass, valid["actions"])
        conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
        trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True)
        cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, None, "lbw-test")
        script = Script(hass, actions, "lbw-test", "automation", script_mode=valid["mode"], max_runs=valid["max"])
        run_vars = {"trigger": {"platform": None}} if manual else {"trigger": trigger}
        run_vars["this"] = hass.states.get(THIS)
        variables = valid["variables"].async_render(hass, {**trigger_vars, **run_vars})
        tasks = []
        for delay, fn in events:

            async def later(delay=delay, fn=fn):
                await asyncio.sleep(delay)
                fn(hass)

            tasks.append(asyncio.ensure_future(later()))
        started = time.monotonic()
        try:
            if cond_fn(variables):
                await script.async_run(variables, Context())
            rig.res.elapsed = time.monotonic() - started
            await asyncio.gather(*tasks)
            await hass.async_block_till_done()
            for entity_id in states:
                st = hass.states.get(entity_id)
                rig.res.finals[entity_id] = (st.state, st.attributes.get("brightness")) if st else None
            return rig.res
        finally:
            _offset[0] = 0
            await script.async_stop()
            await hass.async_stop()


def dropped(entity, *nth):
    """Drop the listed send numbers (1 = first send) of one entity; no numbers drops every send."""
    return lambda e, n, kind: e == entity and (not nth or n in nth)


def drop_any(*checks):
    return lambda e, n, kind: any(c(e, n, kind) for c in checks)


def sends(res, entity):
    return len(res.sends(entity))


def set_state(entity, state, **attrs):
    def fn(hass):
        old = hass.states.get(entity)
        hass.states.async_set(entity, state, {**(old.attributes if old else {}), **attrs})

    return fn


def at_light(a=("on", 255), b=("on", 255), **kw):
    return base_states(a=a, b=b, **kw)


async def main():
    text = (ROOT / SOURCE).read_text()
    old_text = subprocess.check_output(["git", "show", f"{BASELINE}:{SOURCE}"], cwd=ROOT, text=True)
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # ---- 1. Parity with 1.1.1 when every write succeeds --------------------------------------
    combos = {
        "full/full": (("on", 255), ("on", 255), False),
        "at-target/full": (("on", 51), ("on", 255), False),
        "off/mid": (("off", None), ("on", 128), False),
        "custom-by-other": (("on", 128), ("on", 255), True),
    }
    cases = [
        ("window_start", "in", None),
        ("window_end", "out", None),
        ("light_on", "in", LA),
        ("light_on", "out", LA),
        ("ha_start", "in", None),
        ("ha_start", "out", None),
        ("override_off", "in", OVERRIDE),
        ("override_off", "out", OVERRIDE),
        ("blocker_released", "in", BLOCKER),
        ("blocker_released", "out", BLOCKER),
        ("window_brightness_helper_changed", "in", Y_HELPER),
        ("normal_brightness_helper_changed", "out", N_HELPER),
        ("occupancy_empty", "in", OCC),
        ("occupancy_empty", "out", OCC),
    ]
    variants = [
        {"occ": False, "blocked": False},
        {"occ": True, "blocked": False},
        {"occ": False, "blocked": True},
    ]
    runs = 0
    for trig_id, side, entity in cases:
        for combo_name, (a, b, parent) in combos.items():
            for var in variants:
                for snap in (False, True):
                    fixes = ["any", "stuck", "off"] if (trig_id in ("light_on", "ha_start", "override_off")
                                                         and side == "out" and not var["occ"] and not var["blocked"]
                                                         and not snap) else ["any"]
                    for fix in fixes:
                        level = "254" if side == "in" else "51"
                        st = base_states(a=a, b=b, na=level, nb=level)
                        st[LA] = light_state(a, parent=parent)
                        if var["occ"]:
                            st[OCC] = ("on", {}, None)
                        if var["blocked"]:
                            st[BLOCKER] = ("on", {}, None)
                        frm = to = None
                        if trig_id == "window_brightness_helper_changed":
                            st[Y_HELPER] = ("30", {}, None)
                            frm, to = "20", "30"
                        if trig_id == "normal_brightness_helper_changed":
                            st[N_HELPER] = ("80", {}, None)
                            frm, to = "100", "80"
                        t = trig(trig_id, entity, frm, to)
                        scenes = [LA, LB] if snap else []
                        bp_in = full_inputs(side, outside_fix=fix)
                        label = (trig_id, side, combo_name, var, snap, fix)
                        new = await run(text, bp_in, t, states=st, scenes=scenes, settle=2.0)
                        old = await run(old_text, bp_in, t, states=st, scenes=scenes)
                        assert new.calls == old.calls, (label, old.calls, new.calls)
                        assert new.logs == [], (label, new.logs)
                        assert new.elapsed < old.elapsed + 0.5, (label, new.elapsed, old.elapsed)
                        assert new.finals == old.finals, label
                        runs += 1
    ok(f"parity with 1.1.1: {runs} runs, identical calls and states, no warning, no settle wait")

    # ---- baseline for the failure scenarios ---------------------------------------------------
    ws = base_states()  # both lights on at 255, on-levels 254
    wi = inputs("in")
    wstart = trig("window_start")

    # 2. An on-level dropped once -> exactly one re-send of that entity; no warning.
    r = await run(text, wi, wstart, states=ws, drop=dropped(NA, 1))
    assert sends(r, NA) == 2 and sends(r, NB) == 1 and sends(r, LA) == 1 and sends(r, LB) == 1, r.calls
    assert r.logs == [] and r.finals[NA][0] == "51.0", (r.logs, r.finals)
    ok("on-level dropped once: re-sent once, others once, no warning")

    # 3. An on-level dropped every time -> 4 sends, then a warning naming it.
    r = await run(text, wi, wstart, states=ws, drop=dropped(NA))
    assert sends(r, NA) == 4 and sends(r, NB) == 1, r.calls
    assert len(r.logs) == 1 and r.logs[0]["level"] == "warning", r.logs
    msg = r.logs[0]["message"]
    assert r.logs[0]["logger"] == "blueprints.light_brightness_window", r.logs
    assert NA in msg and THIS in msg and "is 254" in msg and "target 51" in msg and NB not in msg, msg
    ok("on-level dropped every time: 4 sends, one warning with entity, value and target")

    # 4. A light dropped once at window start -> re-sent once at the window level; the other not.
    r = await run(text, wi, wstart, states=ws, drop=dropped(LA, 1))
    assert sends(r, LA) == 2 and sends(r, LB) == 1 and sends(r, NA) == 1 and r.logs == [], r.calls
    assert all(dict(c[2])["brightness_pct"] == 20 for c in r.sends(LA)), r.calls
    assert r.finals[LA] == ("on", 51), r.finals
    ok("light dropped once at window start: one re-send at window level, no warning")

    # 5. A light turned off during the wait is never turned on again.
    r = await run(text, wi, wstart, states=ws, drop=dropped(LA),
                  events=[(0.1, set_state(LA, "off"))])
    assert sends(r, LA) == 1 and r.logs == [] and r.finals[LA][0] == "off", (r.calls, r.finals)
    ok("light turned off during the wait: no re-send, never turned on")

    # 6. Changed by someone after the send -> no re-send, no warning.
    r = await run(text, wi, wstart, states=ws, drop=drop_any(dropped(LA), dropped(NA)),
                  events=[(0.1, set_state(LA, "on", brightness=128)), (0.1, set_state(NA, "99.0"))])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)
    ok("state changed by someone after the send: no re-send, no warning")

    # 7. Override on during the wait -> no re-sends; a blocker on -> numbers re-sent, lights not.
    both = drop_any(dropped(LA, 1), dropped(NA, 1))
    r = await run(text, inputs("in", automation_override=OVERRIDE), wstart, states=ws, drop=both,
                  events=[(0.1, set_state(OVERRIDE, "on"))])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)
    r = await run(text, inputs("in", blocking_entities=[BLOCKER]), wstart, states=ws, drop=both,
                  events=[(0.1, set_state(BLOCKER, "on"))])
    assert sends(r, NA) == 2 and sends(r, LA) == 1 and r.logs == [], (r.calls, r.logs)
    ok("override on during the wait: nothing re-sent; blocker on: numbers re-sent, lights not")

    # 8. Occupied during the wait: a window_start light entry is dropped, a light_on entry is still re-sent.
    occ_in = inputs("in", occupancy_entity=OCC)
    r = await run(text, occ_in, wstart, states=ws, drop=dropped(LA, 1), events=[(0.1, set_state(OCC, "on"))])
    assert sends(r, LA) == 1 and r.logs == [], (r.calls, r.logs)
    lon = base_states(a=("off", None))
    lon[LA] = ("on", {"supported_color_modes": ["brightness"], "brightness": 255}, None)
    r = await run(text, occ_in, trig("light_on", LA), states=lon, drop=dropped(LA, 1),
                  events=[(0.1, set_state(OCC, "on"))])
    assert sends(r, LA) == 2 and r.logs == [], (r.calls, r.logs)
    ok("occupied during the wait: window-start entry dropped, turn-on entry still re-sent")

    # 9. The window level helper changes, or the window side flips -> entry dropped.
    hin = inputs("in", window_brightness_helper=Y_HELPER)
    r = await run(text, hin, wstart, states=ws, drop=drop_any(dropped(LA, 1), dropped(NA, 1)),
                  events=[(0.1, set_state(Y_HELPER, "30"))])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)

    def flip(hass):
        _offset[0] = 3 * 3600 + 60  # 3 h later: past the 2 h window end

    r = await run(text, wi, wstart, states=ws, drop=drop_any(dropped(LA, 1), dropped(NA, 1)), events=[(0.1, flip)])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)
    ok("level helper changed or window side flipped during the wait: entries dropped")

    # 10. Unavailable at the first pass -> not sent, not verified. Unavailable after the send -> no re-send.
    un = base_states(b=("unavailable", None), nb="unavailable")
    un[LB] = ("unavailable", {}, None)
    r = await run(text, wi, wstart, states=un, drop=lambda *a: False)
    assert sends(r, NB) == 0 and sends(r, LB) == 0 and r.logs == [], r.calls
    r = await run(text, wi, wstart, states=ws, drop=dropped(NA, 1),
                  events=[(0.1, set_state(NA, "unavailable"))])
    assert sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)
    ok("unavailable: skipped at the first pass; dropped without a re-send when it goes unavailable")

    # 11. A snapshot restore (scene.turn_on) is never re-sent and never verified.
    wend = trig("window_end")
    st = base_states(a=("on", 51), b=("on", 51))
    r = await run(text, inputs("out"), wend, states=st, scenes=[LA, LB], drop_scene=True)
    assert len(r.services("scene.turn_on")) == 2 and not r.services("light.turn_on") and r.logs == [], r.calls
    ok("snapshot restore: sent once per light, never retried, no warning")

    # 12. Several entities across the on-level and light loops are all recorded (outer-scope variables).
    r = await run(text, wi, wstart, states=ws, drop=lambda e, n, kind: n == 1)
    for ent in (NA, NB, LA, LB):
        assert sends(r, ent) == 2, (ent, r.calls)
    assert r.logs == [], r.logs
    ok("four entities in two loops all recorded and each re-sent once")

    # 13. A manual run (no trigger id) does nothing and does not error.
    r = await run(text, wi, None, states=ws, manual=True)
    assert r.calls == [] and r.logs == [], r.calls
    ok("manual run: no calls, no error")

    # 14. boundaries_only.
    bo = inputs("in", boundaries_only=True, respect_others=False, transition=0)
    bo_out = inputs("out", boundaries_only=True, respect_others=False, transition=0)
    r = await run(text, bo, wstart, states=ws, scenes=[LA])
    assert not r.services("scene.create", "scene.delete", "scene.turn_on"), r.calls
    assert r.finals[LA] == ("on", 51) and r.finals[LB] == ("on", 51), r.finals
    assert r.finals[NA][0] == "51.0", r.finals
    r = await run(text, bo_out, wend, states=base_states(a=("on", 51), b=("on", 51), na="51", nb="51"),
                  scenes=[LA, LB])
    assert not r.services("scene.turn_on", "scene.create", "scene.delete"), r.calls
    assert r.finals[LA] == ("on", 255) and r.finals[NA][0] == "254.0", r.finals
    lon = base_states(a=("on", 128))
    for side, cfg in (("in", bo), ("out", bo_out)):
        r = await run(text, cfg, trig("light_on", LA), states=lon)
        assert r.calls == [], (side, r.calls)
    for trig_id, side, cfg, entity, frm, to, helper in (
        ("ha_start", "in", bo, None, None, None, None),
        ("ha_start", "out", bo_out, None, None, None, None),
        ("override_off", "in", bo, OVERRIDE, None, None, None),
        ("blocker_released", "out", bo_out, BLOCKER, None, None, None),
        ("window_brightness_helper_changed", "in", inputs("in", boundaries_only=True,
                                                          window_brightness_helper=Y_HELPER),
         Y_HELPER, "20", "30", (Y_HELPER, "30")),
        ("normal_brightness_helper_changed", "out", inputs("out", boundaries_only=True,
                                                           normal_brightness_helper=N_HELPER),
         N_HELPER, "100", "80", (N_HELPER, "80")),
    ):
        level = "254" if side == "in" else "51"
        st = base_states(a=("on", 128), b=("on", 128), na=level, nb=level)
        if helper:
            st[helper[0]] = (helper[1], {}, None)
        r = await run(text, cfg, trig(trig_id, entity, frm, to), states=st)
        assert r.calls and all(c[0] == "number.set_value" for c in r.calls), (trig_id, r.calls)
        assert r.finals[LA] == ("on", 128), (trig_id, r.finals)
    ok("boundaries_only: start/end change lights without scenes; other triggers write on-levels only")

    # Generic hand-written copy of a plain boundary schedule (no snapshots, no turn-ons),
    # used to compare against boundaries_only + respect_others false + transition 0.
    baseline_script = parse_yaml(
        """
        sequence:
          - variables:
              pct: "{{ 20 if night else 100 }}"
              nl: "{{ 51 if night else 254 }}"
          - repeat:
              sequence:
                - variables:
                    bad_lights: >-
                      {{ lights | select('is_state', 'on')
                         | reject('is_state_attr', 'brightness', (pct * 2.55) | round) | list }}
                    bad_numbers: >-
                      {{ numbers | reject('is_state', nl | string ~ '.0') | reject('is_state', nl | string)
                         | reject('is_state', 'unavailable') | list }}
                - repeat:
                    for_each: "{{ bad_lights }}"
                    sequence:
                      - action: light.turn_on
                        target: {entity_id: "{{ repeat.item }}"}
                        data: {brightness_pct: "{{ pct }}"}
                        continue_on_error: true
                - repeat:
                    for_each: "{{ bad_numbers }}"
                    sequence:
                      - action: number.set_value
                        target: {entity_id: "{{ repeat.item }}"}
                        data: {value: "{{ nl }}"}
                        continue_on_error: true
                - delay: 0.3
                - variables:
                    still: >-
                      {{ (lights | select('is_state', 'on')
                          | reject('is_state_attr', 'brightness', (pct * 2.55) | round) | list | count)
                         + (numbers | reject('is_state', nl | string ~ '.0') | reject('is_state', nl | string)
                            | reject('is_state', 'unavailable') | list | count) }}
                - if: "{{ still | int > 0 and repeat.index < 4 }}"
                  then:
                    - delay: 0.5
              until: "{{ still | int == 0 or repeat.index >= 4 }}"
        """
    )

    async def run_baseline(night, states, drop):
        _offset[0] = 0
        with tempfile.TemporaryDirectory(prefix="lbw-runtime-") as config:
            hass = core.HomeAssistant(config)
            core._hass.hass = hass
            hass.config.time_zone = "UTC"
            loader.async_setup(hass)
            rig = Rig(hass, drop, False)
            rig.register()
            for entity_id, (state, attrs, ctx) in states.items():
                hass.states.async_set(entity_id, state, attrs, context=ctx)
            await hass.async_block_till_done()
            await asyncio.sleep(0.02)
            actions = await async_validate_actions_config(hass, cv.SCRIPT_SCHEMA(baseline_script["sequence"]))
            script = Script(hass, actions, "baseline", "automation", script_mode="single")
            try:
                await script.async_run(
                    {"night": night, "lights": [LA, LB], "numbers": [NA, NB]}, Context()
                )
                await hass.async_block_till_done()
                finals = {}
                for entity_id in states:
                    s = hass.states.get(entity_id)
                    finals[entity_id] = (s.state, s.attributes.get("brightness")) if s else None
                return rig.res, finals
            finally:
                await script.async_stop()
                await hass.async_stop()

    def targets(res):
        out = set()
        for service, entity, data in res.calls:
            d = dict(data)
            out.add((entity, d.get("brightness_pct", d.get("value"))))
        return out

    for night, cfg, trig_id in ((True, bo, "window_start"), (False, bo_out, "window_end")):
        level = ("on", 255) if night else ("on", 51)
        for label, a, b, drop in (
            ("both on", level, level, None),
            ("one off", ("off", None), level, None),
            ("one dropped once", level, level, dropped(LA, 1)),
            ("number dropped once", level, level, dropped(NA, 1)),
        ):
            st = base_states(a=a, b=b, na="254" if night else "51", nb="254" if night else "51")
            new = await run(text, cfg, trig(trig_id), states=st, drop=drop, scenes=[LA, LB])
            old, old_finals = await run_baseline(night, st, drop or (lambda *x: False))
            assert new.finals == old_finals, (night, label, new.finals, old_finals)
            assert targets(new) == targets(old), (night, label, targets(new), targets(old))
            assert new.logs == [], (night, label, new.logs)
    ok("boundaries_only vs a hand-written boundary schedule: same final states and targets sent")

    # 15. Review fixes: each retry re-reads live state right before its own send.
    # (a) A number retry that turns a pending light off must not be followed by a retry that turns it on.
    def number_resend_turns_light_off(entity, nth, kind, hass):
        if entity == NA and nth == 2:
            set_state(LA, "off")(hass)

    r = await run(text, wi, wstart, states=ws, drop=drop_any(dropped(NA, 1), dropped(LA, 1)),
                  after=number_resend_turns_light_off)
    assert sends(r, NA) == 2 and sends(r, LA) == 1, r.calls
    assert r.finals[LA][0] == "off" and r.logs == [], (r.finals, r.logs)
    ok("retry re-checks the light right before its send: never turned back on")

    # (b) The window time helper moves into the future during the verify: stale retries are dropped.
    def start_in_future(hass):
        when = _real_now() + timedelta(minutes=60)
        hass.states.async_set("input_datetime.example_start", when.strftime("%H:%M:00"),
                              {"hour": when.hour, "minute": when.minute})

    now_ = _real_now()
    helper_in = inputs("in", window_start_helper="input_datetime.example_start")
    hs = base_states()
    back = now_ - timedelta(minutes=120)
    hs["input_datetime.example_start"] = (back.strftime("%H:%M:00"), {"hour": back.hour, "minute": back.minute}, None)
    r = await run(text, helper_in, wstart, states=hs, drop=drop_any(dropped(LA, 1), dropped(NA, 1)),
                  events=[(0.1, start_in_future)])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)
    ok("window start helper moved during the verify: no stale retry outside the new window")

    # (c) A dropped entry stays dropped, and the warning counts the real sends per entity.
    r = await run(text, occ_in, wstart, states=ws, drop=drop_any(dropped(LA), dropped(NA)),
                  events=[(0.1, set_state(OCC, "on")), (1.0, set_state(OCC, "off"))])
    assert sends(r, LA) == 1 and sends(r, NA) == 4, r.calls
    assert len(r.logs) == 1 and NA in r.logs[0]["message"] and LA not in r.logs[0]["message"], r.logs
    assert "(4 sends)" in r.logs[0]["message"], r.logs
    ok("occupancy-dropped light stays dropped after the room empties; warning counts real sends")

    # 16. A window that becomes disabled during the verify drops the entries (no normal-side retry).
    both_drop = drop_any(dropped(LA, 1), dropped(NA, 1))
    esd = "input_datetime.example_end"
    fwd = _real_now() + timedelta(minutes=120)

    def helper_states():
        st = base_states()
        st["input_datetime.example_start"] = (back.strftime("%H:%M:00"), {"hour": back.hour, "minute": back.minute}, None)
        st[esd] = (fwd.strftime("%H:%M:00"), {"hour": fwd.hour, "minute": fwd.minute}, None)
        return st

    both_helpers = inputs("in", window_start_helper="input_datetime.example_start", window_end_helper=esd)
    # Normal-side entries (window end): outside the window, lights at the window level, on-levels low.
    later, later_end = _real_now() + timedelta(minutes=120), _real_now() + timedelta(minutes=240)

    def out_states():
        st = base_states(a=("on", 51), b=("on", 51), na="51", nb="51")
        st["input_datetime.example_start"] = (later.strftime("%H:%M:00"), {"hour": later.hour, "minute": later.minute}, None)
        st[esd] = (later_end.strftime("%H:%M:00"), {"hour": later_end.hour, "minute": later_end.minute}, None)
        return st

    out_helpers = inputs("out", window_start_helper="input_datetime.example_start", window_end_helper=esd)
    wend = trig("window_end")
    r = await run(text, out_helpers, wend, states=out_states(), drop=both_drop,
                  events=[(0.1, set_state("input_datetime.example_start", "unavailable"))])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)

    def end_equals_start(hass):
        st = hass.states.get("input_datetime.example_start")
        hass.states.async_set(esd, st.state, dict(st.attributes))

    r = await run(text, out_helpers, wend, states=out_states(), drop=both_drop,
                  events=[(0.1, end_equals_start)])
    assert sends(r, LA) == 1 and sends(r, NA) == 1 and r.logs == [], (r.calls, r.logs)
    # Control: with the window still enabled the same normal-side entries are re-sent.
    r = await run(text, out_helpers, wend, states=out_states(), drop=both_drop)
    assert sends(r, LA) == 2 and sends(r, NA) == 2, r.calls
    # Disabled only before the last (check-only) pass: no send, and no warning for an entry that no longer applies.
    r = await run(text, both_helpers, wstart, states=helper_states(), drop=drop_any(dropped(LA), dropped(NA)),
                  events=[(2.55, set_state("input_datetime.example_start", "unavailable"))])
    assert sends(r, NA) == 4 and r.logs == [], (r.calls, r.logs)
    ok("window disabled during the verify (helper unavailable, start == end, before the last pass): no retry, no warning")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
