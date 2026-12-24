"""Offline HA automation-runtime checks for light_flash_alert; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
A bare Home Assistant core runs the expanded blueprint Script directly with real
delays, while fake `light`, `scene` and `system_log` services capture every call.
Usage:
  python tests/light_flash_alert_runtime.py [--blueprint <file>]
Fixtures use generic entities. Parity baselines are read from Git, never
downloaded: `c6bbe5c` for the R4/R5 healthy-path parity checks, `4cc3a29`
(1.2.1) for R14/R15. `--blueprint` replaces the candidate text (e.g. with the
`4cc3a29` copy); R1, R2 and R7 fail on `c6bbe5c`, R14 and R15 fail on `4cc3a29`.

The real `scene` integration does not set up offline here (its dynamic
`scene.create`/`scene.delete` services live in the `homeassistant`-domain scene
platform, which needs full bootstrap), so `scene.create`/`scene.delete`/
`scene.turn_on` are faked with the real state behaviour: a created scene reads
`unknown` until activated, and every activation stamps the scene state with the
current ISO time (including activations whose light call inside fails). Re-created
scenes keep their old state: `scene.delete` remembers the removed scene's state
and a later `scene.create` with the same ID restores it (as restore-state does).
"""

import argparse
import asyncio
import hashlib
import logging
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util import color as color_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/light_flash_alert/v1/light_flash_alert.yaml"
BASELINE_REF = "c6bbe5c"
BASELINE_121_REF = "4cc3a29"

ON_LIGHT = "light.example_night_light"
ON_LIGHT_2 = "light.example_second_light"
OFF_LIGHT = "light.example_off_light"
DOOR = "binary_sensor.example_door"
PANEL = "alarm_control_panel.example_panel"

# Pre-alert attributes of a colour-temp motion light: 51 / 2200 K.
PRE_ATTRS = {"color_mode": "color_temp", "brightness": 51, "color_temp_kelvin": 2200}
GREEN_ATTRS = {"color_mode": "xy", "rgb_color": [0, 255, 0], "brightness": 255}

COLOR_MODES = ("xy", "hs", "rgb", "rgbw", "rgbww")


def expand(text, bp_inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_light_flash_alert",
        "alias": "Test light flash alert",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def scene_entity_for(light, auto="default"):
    """Scene entity id the blueprint derives for an on_set light (verified hash)."""
    return "scene.lfa_" + hashlib.sha256(f"{auto}|{light}".encode()).hexdigest()


def expected_flash(inputs, panel_state):
    """Flash colour the blueprint picks for a panel state (mirrors the template)."""
    panel = inputs.get("alarm_panel", "")
    armed = bool(panel) and (panel_state.startswith("armed_")
                             or panel_state in ("triggered", "arming", "pending"))
    key = "armed_color" if armed else "disarmed_color"
    default = [255, 0, 0] if armed else [0, 255, 0]
    return [int(c) for c in inputs.get(key, default)]


def looks_like_alert(attrs, flash):
    """Mirror of the blueprint alert_look guard, for R3 bookkeeping."""
    if attrs.get("color_mode") not in COLOR_MODES:
        return False
    rgb = attrs.get("rgb_color")
    if not rgb or len(list(rgb)) != 3:
        return False
    peak = max(flash)
    if peak == 0:
        return False
    return all(abs(float(c) - float(f) * 255.0 / float(peak)) <= 32 for c, f in zip(list(rgb), list(flash)))


class Rig:
    """One bare-Hass instance with fake light/scene/system_log services."""

    def __init__(self, hass):
        self.hass = hass
        self.calls = []  # (service, sorted entity list, data dict)
        self.created = []  # scene entity ids passed to scene.create
        self.syslogs = []  # (level, message)
        self.snaps = {}  # scene entity id -> {light entity id: (state, attrs)}
        self.removed = {}  # scene entity id -> (state, attrs) remembered by scene.delete
        self.delayed = []  # pending delayed-apply timer handles
        self.drops = []  # (service, entity substr, first, last, mode)
        self.counters = {}

    def should_drop(self, service, entities):
        seen = set()
        for svc, substr, first, last, _mode in self.drops:
            if svc != service:
                continue
            if substr and not any(substr in e for e in entities):
                continue
            key = (svc, substr)
            if key not in seen:
                seen.add(key)
                self.counters[key] = self.counters.get(key, 0) + 1
            if first <= self.counters[key] <= last:
                return True
        return False

    def drop_mode(self, service, entities):
        for svc, substr, first, last, mode in self.drops:
            if svc != service:
                continue
            if substr and not any(substr in e for e in entities):
                continue
            # Pick the entry whose call-number range contains this call
            # (drop counting happens in should_drop just after this).
            key = (svc, substr)
            nxt = self.counters.get(key, 0) + 1
            if first <= nxt <= last:
                return mode
        return "full"


def entities_from_call(call):
    raw = call.data.get("entity_id", [])
    if isinstance(raw, str):
        return [raw]
    return list(raw)


async def make_rig(text, inputs, initial):
    """Create a Rig, set initial states, expand the blueprint and render variables."""
    hass = core.HomeAssistant(tempfile.mkdtemp(prefix="light-flash-alert-runtime-"))
    core._hass.hass = hass
    hass.config.time_zone = "UTC"
    loader.async_setup(hass)
    await trigger_helper.async_setup(hass)
    rig = Rig(hass)

    @core.callback
    def light_turn_on(call):
        entities = sorted(entities_from_call(call))
        rig.calls.append(("light.turn_on", entities, dict(call.data)))
        if rig.should_drop("light.turn_on", entities):
            raise HomeAssistantError("simulated light.turn_on drop")
        data = dict(call.data)
        attrs = {}
        if "rgb_color" in data:
            attrs["color_mode"] = "xy"
            attrs["rgb_color"] = [int(c) for c in data["rgb_color"]]
        if "brightness_pct" in data:
            attrs["brightness"] = round(float(data["brightness_pct"]) * 255 / 100)
        for entity in entities:
            old = hass.states.get(entity)
            base = dict(old.attributes) if old else {}
            base.update(attrs)
            hass.states.async_set(entity, "on", base)

    @core.callback
    def light_turn_off(call):
        entities = sorted(entities_from_call(call))
        rig.calls.append(("light.turn_off", entities, dict(call.data)))
        if rig.should_drop("light.turn_off", entities):
            raise HomeAssistantError("simulated light.turn_off drop")
        for entity in entities:
            hass.states.async_set(entity, "off", {})

    @core.callback
    def scene_create(call):
        data = dict(call.data)
        entities = sorted(entities_from_call(call))
        rig.calls.append(("scene.create", entities, data))
        scene_id = data["scene_id"]
        scene_entity = f"scene.{scene_id}"
        targets = list(data.get("snapshot_entities", []))
        rig.created.append(scene_entity)
        snap = {}
        for entity in targets:
            st = hass.states.get(entity)
            if st is not None:
                snap[entity] = (st.state, dict(st.attributes))
        rig.snaps[scene_entity] = snap
        if scene_entity in rig.removed:
            # A re-created scene keeps its old state until activated (restore-state).
            old_state, old_attrs = rig.removed.pop(scene_entity)
            hass.states.async_set(scene_entity, old_state, dict(old_attrs))
        else:
            hass.states.async_set(scene_entity, "unknown", {"entity_id": targets})

    @core.callback
    def scene_delete(call):
        entities = sorted(entities_from_call(call))
        rig.calls.append(("scene.delete", entities, dict(call.data)))
        for entity in entities:
            st = hass.states.get(entity)
            if st is not None:
                rig.removed[entity] = (st.state, dict(st.attributes))
                hass.states.async_remove(entity)
                rig.snaps.pop(entity, None)

    @core.callback
    def scene_turn_on(call):
        entities = sorted(entities_from_call(call))
        rig.calls.append(("scene.turn_on", entities, dict(call.data)))
        mode = rig.drop_mode("scene.turn_on", entities)
        dropped = rig.should_drop("scene.turn_on", entities)
        for scene_entity in entities:
            snap = rig.snaps.get(scene_entity, {})
            if dropped and mode == "delay_1s":
                # A restore applied late, about 1 s after the send.
                for entity, (state, attrs) in snap.items():
                    rig.delayed.append(hass.loop.call_later(
                        1.0, hass.states.async_set, entity, state, dict(attrs)))
            for entity, (state, attrs) in snap.items():
                if dropped and mode == "full":
                    continue
                if dropped and mode == "delay_1s":
                    continue
                if dropped and mode == "half_brightness_only":
                    old = hass.states.get(entity)
                    keep = dict(old.attributes) if old else {}
                    if "brightness" in attrs:
                        keep["brightness"] = attrs["brightness"]
                    hass.states.async_set(entity, old.state if old else state, keep)
                    continue
                if dropped and mode == "half_color_only":
                    keep = {k: v for k, v in attrs.items() if k != "brightness"}
                    old = hass.states.get(entity)
                    if old is not None and "brightness" in old.attributes:
                        keep["brightness"] = old.attributes["brightness"]
                    hass.states.async_set(entity, state, keep)
                    continue
                hass.states.async_set(entity, state, dict(attrs))
            # The scene stamps its last activation even when the light call fails.
            hass.states.async_set(
                scene_entity, datetime.now(timezone.utc).isoformat(),
                {"entity_id": list(snap)},
            )
        if dropped:
            raise HomeAssistantError("simulated scene.turn_on drop")

    @core.callback
    def system_log_write(call):
        rig.calls.append(("system_log.write", [], dict(call.data)))
        rig.syslogs.append((call.data.get("level"), call.data.get("message", "")))

    hass.services.async_register("light", "turn_on", light_turn_on)
    hass.services.async_register("light", "turn_off", light_turn_off)
    hass.services.async_register("scene", "create", scene_create)
    hass.services.async_register("scene", "delete", scene_delete)
    hass.services.async_register("scene", "turn_on", scene_turn_on)
    hass.services.async_register("system_log", "write", system_log_write)

    for entity_id, (state, attrs) in initial.items():
        hass.states.async_set(entity_id, state, dict(attrs))
    await hass.async_block_till_done()
    valid = expand(text, inputs)
    await async_validate_actions_config(hass, valid["actions"])
    variables = valid["variables"].async_render(hass, {})
    return rig, valid, variables


async def run_once(rig, valid, variables, *, drops=(), mutate=None):
    """Run the expanded actions once; returns (variables, calls slice start)."""
    rig.drops = list(drops)
    rig.counters = {}
    start = len(rig.calls)
    script = Script(rig.hass, valid["actions"], "test_light_flash_alert", "automation",
                    script_mode=valid.get("mode", "single"))
    task = None
    if mutate is not None:
        task = asyncio.create_task(mutate(rig))
    try:
        await script.async_run(dict(variables), core.Context())
    finally:
        if task is not None and not task.done():
            task.cancel()
        await rig.hass.async_block_till_done()
        await script.async_stop()
    return variables


def base_inputs(**extra):
    inputs = {
        "trigger_sensors": [DOOR],
        "lights": [ON_LIGHT, OFF_LIGHT],
        "flash_lights_already_on": True,
    }
    inputs.update(extra)
    return inputs


def base_initial(on_attrs=None, **extra):
    initial = {
        DOOR: ("off", {}),
        PANEL: ("disarmed", {}),
        ON_LIGHT: ("on", dict(PRE_ATTRS if on_attrs is None else on_attrs)),
        OFF_LIGHT: ("off", {}),
    }
    initial.update(extra)
    return initial


def scene_calls_for(rig, scene_entity, start=0):
    return [c for c in rig.calls[start:]
            if c[0] == "scene.turn_on" and scene_entity in c[1]]


def norm_calls(calls):
    """Normalise service calls for cross-text comparison."""
    return [(svc, tuple(ents), repr(sorted(data.items()))) for svc, ents, data in calls]


ALL_RIGS = []
R3_NOTES = []  # (name, created scene set, {light: scene}, alert-start lights, flash)


def note_run(name, rig, run_start, created_start, initial_on, flash, snap_map):
    alert_start = {e for e, (s, a) in initial_on.items()
                   if s == "on" and looks_like_alert(a, flash)}
    R3_NOTES.append((name, set(rig.created[created_start:]), dict(snap_map), alert_start, flash))


def snap_map_for(inputs):
    return {light: scene_entity_for(light)[len("scene."):]
            for light in inputs.get("lights", [])}


def final_on_state(rig, entity):
    st = rig.hass.states.get(entity)
    return (st.state, dict(st.attributes)) if st is not None else (None, {})


def assert_final_pre(rig, entity, label):
    state, attrs = final_on_state(rig, entity)
    assert state == "on", (label, state)
    assert attrs.get("color_mode") == "color_temp", (label, attrs)
    assert attrs.get("brightness") == 51, (label, attrs)
    assert attrs.get("color_temp_kelvin") == 2200, (label, attrs)


async def case_r1(candidate, notes):
    inputs = base_inputs()
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)
    await run_once(rig, valid, variables, drops=[("scene.turn_on", sid, 3, 3, "full")])
    notes.append(("R1", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    assert_final_pre(rig, ON_LIGHT, "R1")
    assert len(scene_calls_for(rig, sid, start)) == 4, ("R1 one retry at the 1 s check", rig.calls[start:])
    assert rig.syslogs == [], ("R1 no warning", rig.syslogs)
    assert final_on_state(rig, OFF_LIGHT)[0] == "off", "R1 candidate off"


async def case_r2(candidate, notes):
    inputs = base_inputs()
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start_a = len(rig.calls)
    await run_once(rig, valid, variables, drops=[("scene.turn_on", sid, 3, 99, "full")])
    notes.append(("R2A", rig, start_a, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    state, attrs = final_on_state(rig, ON_LIGHT)
    assert state == "on" and attrs.get("color_mode") == "xy", ("R2A stuck green", state, attrs)
    assert len(rig.syslogs) == 1, ("R2A one warning", rig.syslogs)
    level, message = rig.syslogs[0]
    assert level == "warning" and ON_LIGHT in message, ("R2A warning names light", rig.syslogs)
    assert len(scene_calls_for(rig, sid, start_a)) == 6, ("R2A 3 loop + 1 + 2", rig.calls[start_a:])
    # Run B on the same instance: the light is healthy again (drops off), scene reuse expected.
    variables_b = valid["variables"].async_render(rig.hass, {})
    created_b = len(rig.created)
    start_b = len(rig.calls)
    await run_once(rig, valid, variables_b)
    notes.append(("R2B", rig, start_b, created_b,
                  {ON_LIGHT: ("on", dict(GREEN_ATTRS))},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    assert_final_pre(rig, ON_LIGHT, "R2B repaired")
    assert rig.created[created_b:] == [], ("R2B no scene.create", rig.created[created_b:])
    assert len(rig.syslogs) == 1, ("R2B no new warning", rig.syslogs)


async def case_r4(candidate, baseline, notes):
    inputs = base_inputs()
    for tag, text in (("candidate", candidate), ("baseline", baseline)):
        rig, valid, variables = await make_rig(text, inputs, base_initial())
        ALL_RIGS.append(rig)
        start = len(rig.calls)
        created_start = len(rig.created)
        await run_once(rig, valid, variables)
        notes.append((f"R4-{tag}", rig, start, created_start,
                      {ON_LIGHT: ("on", PRE_ATTRS)},
                      expected_flash(inputs, ""), snap_map_for(inputs)))
        assert_final_pre(rig, ON_LIGHT, f"R4-{tag}")
        assert rig.syslogs == [], (f"R4-{tag} no warning", rig.syslogs)
    first, second = ALL_RIGS[-2], ALL_RIGS[-1]
    assert norm_calls(first.calls) == norm_calls(second.calls), "R4 call lists identical"
    assert final_on_state(first, ON_LIGHT) == final_on_state(second, ON_LIGHT), "R4 same end state"


async def case_r5(candidate, baseline, notes):
    inputs = base_inputs(flash_lights_already_on=False)
    for tag, text in (("candidate", candidate), ("baseline", baseline)):
        rig, valid, variables = await make_rig(text, inputs, base_initial())
        ALL_RIGS.append(rig)
        await run_once(rig, valid, variables)
        state, attrs = final_on_state(rig, ON_LIGHT)
        assert (state, attrs.get("brightness")) == ("on", 51), (f"R5-{tag} on light untouched", state, attrs)
        assert not [c for c in rig.calls if c[0].startswith("scene.")], (f"R5-{tag} no scene calls", rig.calls)
        assert rig.syslogs == [], (f"R5-{tag} no warning", rig.syslogs)
    first, second = ALL_RIGS[-2], ALL_RIGS[-1]
    assert norm_calls(first.calls) == norm_calls(second.calls), "R5 call lists identical"


async def case_r6(candidate, notes):
    inputs = base_inputs()
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)

    async def kill_on(rig):
        while len(scene_calls_for(rig, sid, start)) < 3:
            await asyncio.sleep(0.05)
        rig.hass.states.async_set(ON_LIGHT, "off", {})

    await run_once(rig, valid, variables, mutate=kill_on)
    notes.append(("R6", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    assert final_on_state(rig, ON_LIGHT)[0] == "off", "R6 stays off"
    assert len(scene_calls_for(rig, sid, start)) == 3, ("R6 no tail restore", rig.calls[start:])
    assert rig.syslogs == [], ("R6 no warning", rig.syslogs)


async def case_r7(candidate, notes):
    inputs = base_inputs()
    for tag, mode in (("R7a", "half_brightness_only"), ("R7b", "half_color_only")):
        rig, valid, variables = await make_rig(candidate, inputs, base_initial())
        ALL_RIGS.append(rig)
        sid = scene_entity_for(ON_LIGHT)
        created_start = len(rig.created)
        start = len(rig.calls)
        await run_once(rig, valid, variables, drops=[("scene.turn_on", sid, 3, 3, mode)])
        notes.append((tag, rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                      expected_flash(inputs, ""), snap_map_for(inputs)))
        assert_final_pre(rig, ON_LIGHT, tag)
        assert len(scene_calls_for(rig, sid, start)) <= 4, (tag, rig.calls[start:])
        assert rig.syslogs == [], (tag, rig.syslogs)


async def case_r8(candidate, notes):
    inputs = base_inputs(confirm_off_retries=0)
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)
    await run_once(rig, valid, variables, drops=[("scene.turn_on", sid, 3, 3, "full")])
    notes.append(("R8a", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    assert_final_pre(rig, ON_LIGHT, "R8a")
    assert len(scene_calls_for(rig, sid, start)) <= 4, ("R8a at most one retry", rig.calls[start:])
    assert rig.syslogs == [], ("R8a no warning", rig.syslogs)
    rig2, valid2, variables2 = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig2)
    sid2 = scene_entity_for(ON_LIGHT)
    created_start2 = len(rig2.created)
    start2 = len(rig2.calls)
    await run_once(rig2, valid2, variables2, drops=[("scene.turn_on", sid2, 3, 4, "full")])
    notes.append(("R8b", rig2, start2, created_start2, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    assert len(rig2.syslogs) == 1 and rig2.syslogs[0][0] == "warning", ("R8b warning", rig2.syslogs)


def perturbed_dw(base, dx, dy):
    x, y = color_util.color_RGB_to_xy(*base)
    return [int(c) for c in color_util.color_xy_to_RGB(x + dx, y + dy)]


async def case_r9(candidate, notes):
    greenish = perturbed_dw([0, 255, 0], -0.01, 0.01)
    reddish = perturbed_dw([255, 0, 0], 0.01, -0.01)
    blue = [0, 0, 255]
    plans = [
        ("R9-green-perturbed", {}, {"color_mode": "xy", "rgb_color": greenish, "brightness": 200},
         True, {"color_mode": "xy", "rgb_color": greenish, "brightness": 200}),
        ("R9-blue", {}, {"color_mode": "xy", "rgb_color": blue, "brightness": 200},
         False, {"color_mode": "xy", "rgb_color": blue, "brightness": 200}),
        ("R9-warmwhite", {}, dict(PRE_ATTRS), False, dict(PRE_ATTRS)),
        ("R9-red-perturbed", {"disarmed_color": [255, 0, 0]},
         {"color_mode": "xy", "rgb_color": reddish, "brightness": 200},
         True, {"color_mode": "xy", "rgb_color": reddish, "brightness": 200}),
    ]
    for tag, extra_inputs, on_attrs, dropped, expect in plans:
        run_inputs = base_inputs(**extra_inputs)
        rig, valid, variables = await make_rig(candidate, run_inputs,
                                              base_initial(on_attrs=on_attrs))
        ALL_RIGS.append(rig)
        sid = scene_entity_for(ON_LIGHT)
        created_start = len(rig.created)
        start = len(rig.calls)
        await run_once(rig, valid, variables)
        notes.append((tag, rig, start, created_start, {ON_LIGHT: ("on", dict(on_attrs))},
                      expected_flash(run_inputs, ""), snap_map_for(run_inputs)))
        state, attrs = final_on_state(rig, ON_LIGHT)
        if dropped:
            assert sid not in rig.created[created_start:], (tag, rig.created[created_start:])
            assert (state, attrs) == ("on", expect), (tag, state, attrs)
        else:
            assert (state, attrs) == ("on", expect), (tag, state, attrs)
            assert len(scene_calls_for(rig, sid, start)) == 3, (tag, "no retry restore", rig.calls[start:])
        assert rig.syslogs == [], (tag, rig.syslogs)
        assert final_on_state(rig, OFF_LIGHT)[0] == "off", (tag, "candidate off")


async def case_r10(candidate, notes):
    green = dict(GREEN_ATTRS)
    for tag, stale in (("R10-stale", True), ("R10-noscene", False)):
        inputs = base_inputs(lights=[ON_LIGHT, ON_LIGHT_2, OFF_LIGHT])
        initial = base_initial(on_attrs=green,
                               **{ON_LIGHT_2: ("on", dict(PRE_ATTRS))})
        rig, valid, variables = await make_rig(candidate, inputs, initial)
        ALL_RIGS.append(rig)
        sid = scene_entity_for(ON_LIGHT)
        sid2 = scene_entity_for(ON_LIGHT_2)
        if stale:
            old = (datetime.now(timezone.utc) - timedelta(seconds=700)).isoformat()
            rig.hass.states.async_set(sid, old, {"entity_id": [ON_LIGHT]})
        created_start = len(rig.created)
        start = len(rig.calls)
        await run_once(rig, valid, variables)
        notes.append((tag, rig, start, created_start,
                      {ON_LIGHT: ("on", dict(green)), ON_LIGHT_2: ("on", dict(PRE_ATTRS))},
                      expected_flash(inputs, ""), snap_map_for(inputs)))
        assert sid not in rig.created[created_start:], (tag, rig.created[created_start:])
        state, attrs = final_on_state(rig, ON_LIGHT)
        assert (state, attrs) == ("on", green), (tag, "alert light untouched", state, attrs)
        assert_final_pre(rig, ON_LIGHT_2, tag)
        assert sid2 in rig.created[created_start:], (tag, "healthy light snapshotted")
        assert final_on_state(rig, OFF_LIGHT)[0] == "off", (tag, "candidate off")
        assert rig.syslogs == [], (tag, rig.syslogs)


async def case_r11(candidate, notes):
    inputs = base_inputs(alarm_panel=PANEL)
    initial = base_initial(**{PANEL: ("armed_away", {})})
    rig, valid, variables = await make_rig(candidate, inputs, initial)
    ALL_RIGS.append(rig)
    assert expected_flash(inputs, "armed_away") == [255, 0, 0], "R11 armed red"
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)
    await run_once(rig, valid, variables, drops=[("scene.turn_on", sid, 3, 3, "full")])
    notes.append(("R11", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, "armed_away"), snap_map_for(inputs)))
    pulses = [c for c in rig.calls[start:] if c[0] == "light.turn_on" and ON_LIGHT in c[1]]
    assert pulses and pulses[0][2].get("rgb_color") == [255, 0, 0], ("R11 red pulse", pulses[:1])
    assert_final_pre(rig, ON_LIGHT, "R11")
    assert rig.syslogs == [], ("R11 no warning", rig.syslogs)


async def case_r12(candidate, notes):
    inputs = base_inputs()
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)
    new_attrs = {"color_mode": "color_temp", "brightness": 200, "color_temp_kelvin": 4000}

    async def off_then_on(rig):
        while len(scene_calls_for(rig, sid, start)) < 3:
            await asyncio.sleep(0.05)
        rig.hass.states.async_set(ON_LIGHT, "off", {})
        # Past the 1 s check (round 1), back on with a new state before round 2.
        await asyncio.sleep(1.5)
        rig.hass.states.async_set(ON_LIGHT, "on", dict(new_attrs))

    await run_once(rig, valid, variables, mutate=off_then_on)
    notes.append(("R12", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    state, attrs = final_on_state(rig, ON_LIGHT)
    assert (state, attrs) == ("on", new_attrs), ("R12 new on state kept", state, attrs)
    assert len(scene_calls_for(rig, sid, start)) == 3, ("R12 no tail restore", rig.calls[start:])
    assert rig.syslogs == [], ("R12 no warning", rig.syslogs)


async def case_r13(candidate, notes):
    inputs = base_inputs()
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)
    new_attrs = {"color_mode": "color_temp", "brightness": 200, "color_temp_kelvin": 4000}

    async def off_then_on(rig):
        while len(scene_calls_for(rig, sid, start)) < 3:
            await asyncio.sleep(0.05)
        # Past the round 1 check (which matched, so nothing was resent): off after
        # round 1, back on with a new look after the round 2 check.
        await asyncio.sleep(1.4)
        rig.hass.states.async_set(ON_LIGHT, "off", {})
        await asyncio.sleep(2.4)
        rig.hass.states.async_set(ON_LIGHT, "on", dict(new_attrs))

    await run_once(rig, valid, variables, mutate=off_then_on)
    notes.append(("R13", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    state, attrs = final_on_state(rig, ON_LIGHT)
    assert (state, attrs) == ("on", new_attrs), ("R13 new on state kept", state, attrs)
    assert len(scene_calls_for(rig, sid, start)) == 3, ("R13 no tail restore", rig.calls[start:])
    assert rig.syslogs == [], ("R13 no warning", rig.syslogs)


async def case_r14(candidate, notes):
    inputs = base_inputs()
    rig, valid, variables = await make_rig(candidate, inputs,
                                           base_initial(on_attrs=dict(GREEN_ATTRS)))
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    # A re-created scene keeps its old activation time but gets a fresh last_changed.
    old = (datetime.now(timezone.utc) - timedelta(seconds=100)).isoformat()
    rig.hass.states.async_set(sid, old, {"entity_id": [ON_LIGHT]})
    created_start = len(rig.created)
    start = len(rig.calls)
    await run_once(rig, valid, variables)
    notes.append(("R14", rig, start, created_start, {ON_LIGHT: ("on", dict(GREEN_ATTRS))},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    state, attrs = final_on_state(rig, ON_LIGHT)
    assert (state, attrs) == ("on", dict(GREEN_ATTRS)), ("R14 untouched", state, attrs)
    assert sid not in rig.created[created_start:], ("R14 no scene.create", rig.created[created_start:])
    assert not [c for c in rig.calls[start:] if sid in c[1]], ("R14 no scene calls", rig.calls[start:])
    assert rig.syslogs == [], ("R14 no warning", rig.syslogs)
    assert final_on_state(rig, OFF_LIGHT)[0] == "off", ("R14 candidate off", rig.calls[start:])


async def case_r15(candidate, baseline, notes):
    inputs = base_inputs()
    # Healthy-path timing: no drops, so no round resends and the final check waits
    # for nothing. The candidate must not grow the run by a confirm delay.
    for tag, text in (("candidate", candidate), ("baseline", baseline)):
        rig, valid, variables = await make_rig(text, inputs, base_initial())
        ALL_RIGS.append(rig)
        begin = time.monotonic()
        await run_once(rig, valid, variables)
        elapsed = time.monotonic() - begin
        notes.append((f"R15-{tag}", rig, 0, 0, {ON_LIGHT: ("on", PRE_ATTRS)},
                      expected_flash(inputs, ""), snap_map_for(inputs)))
        assert_final_pre(rig, ON_LIGHT, f"R15-{tag}")
        assert rig.syslogs == [], (f"R15-{tag} no warning", rig.syslogs)
        if tag == "candidate":
            cand_elapsed = elapsed
        else:
            assert abs(elapsed - cand_elapsed) < 0.5, \
                (f"R15 run time within 0.5 s of 1.2.1: {cand_elapsed:.2f} vs {elapsed:.2f}")
    # The last confirm-round restore applies late, about 1 s after the send.
    rig, valid, variables = await make_rig(candidate, inputs, base_initial())
    ALL_RIGS.append(rig)
    sid = scene_entity_for(ON_LIGHT)
    created_start = len(rig.created)
    start = len(rig.calls)
    try:
        await run_once(rig, valid, variables, drops=[("scene.turn_on", sid, 3, 5, "full"),
                                                     ("scene.turn_on", sid, 6, 6, "delay_1s")])
    finally:
        for handle in rig.delayed:
            handle.cancel()
    notes.append(("R15-late", rig, start, created_start, {ON_LIGHT: ("on", PRE_ATTRS)},
                  expected_flash(inputs, ""), snap_map_for(inputs)))
    assert_final_pre(rig, ON_LIGHT, "R15-late")
    assert len(scene_calls_for(rig, sid, start)) == 6, ("R15 3 loop + 3 tail", rig.calls[start:])
    assert rig.syslogs == [], ("R15-late no warning", rig.syslogs)


def check_r3():
    """No scene.create ever targets a light that started the run in the alert colour."""
    for name, created, snap_map, alert_start, _flash in R3_NOTES:
        for scene_entity in created:
            owners = [light for light, sid in snap_map.items() if f"scene.{sid}" == scene_entity]
            assert not any(light in alert_start for light in owners), (name, scene_entity)


async def main_async(candidate_label, candidate, baseline, baseline_121):
    count = 0
    failures = []

    async def check(name, coro):
        nonlocal count
        before = len(ALL_RIGS)
        try:
            await coro
        except AssertionError as err:
            failures.append(name)
            print(f"FAIL {name} {err}", flush=True)
        else:
            count += 1
            print(f"PASS {name}", flush=True)
        finally:
            for rig in ALL_RIGS[before:]:
                try:
                    await rig.hass.async_stop()
                except Exception:  # noqa: BLE001
                    pass

    notes: list = []
    await check("R1", case_r1(candidate, notes))
    await check("R2", case_r2(candidate, notes))
    await check("R4", case_r4(candidate, baseline, notes))
    await check("R5", case_r5(candidate, baseline, notes))
    await check("R6", case_r6(candidate, notes))
    await check("R7", case_r7(candidate, notes))
    await check("R8", case_r8(candidate, notes))
    await check("R9", case_r9(candidate, notes))
    await check("R10", case_r10(candidate, notes))
    await check("R11", case_r11(candidate, notes))
    await check("R12", case_r12(candidate, notes))
    await check("R13", case_r13(candidate, notes))
    await check("R14", case_r14(candidate, notes))
    await check("R15", case_r15(candidate, baseline_121, notes))
    for name, rig, start, created_start, initial_on, flash, snap_map in notes:
        note_run(name, rig, start, created_start, initial_on, flash, snap_map)
    try:
        check_r3()
    except AssertionError as err:
        failures.append("R3")
        print(f"FAIL R3 {err}", flush=True)
    else:
        count += 1
        print("PASS R3 no scene.create for alert-look lights", flush=True)
    print(f"HA {HA_VERSION}; candidate: {candidate_label}; real scene integration: "
          f"not loaded (faked with identical state behaviour); PASS {count}, FAIL {len(failures)}",
          flush=True)
    return failures


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blueprint", default=None,
                        help="Candidate blueprint file (default: worktree copy).")
    args = parser.parse_args()
    if args.blueprint:
        candidate = Path(args.blueprint).read_text()
        candidate_label = args.blueprint
    else:
        candidate = (ROOT / SOURCE).read_text()
        candidate_label = str(SOURCE)
    baseline = subprocess.check_output(
        ["git", "-C", str(ROOT), "show", f"{BASELINE_REF}:{SOURCE}"], text=True)
    baseline_121 = subprocess.check_output(
        ["git", "-C", str(ROOT), "show", f"{BASELINE_121_REF}:{SOURCE}"], text=True)
    logging.basicConfig(level=logging.ERROR)
    failures = asyncio.run(main_async(candidate_label, candidate, baseline, baseline_121))
    if failures:
        print(f"FAILED: {', '.join(failures)}", flush=True)
        raise SystemExit(1)
    print("All runtime checks passed.", flush=True)


if __name__ == "__main__":
    main()
