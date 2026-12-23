"""Offline HA automation-runtime checks for door_open_light; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. Real state
triggers are attached to a bare Home Assistant core, so trigger wiring, conditions and actions
are all exercised, and fake `light` services capture every `light.turn_on`/`light.turn_off` call.
Usage: python tests/door_open_light_runtime.py
Fixtures use generic entities. The parity baseline is a hand-written equivalent kept in this
file (one two-branch automation, the pattern the blueprint replaces); nothing is downloaded.

Legacy behaviour (groups 1-8) runs against both the 1.0.0 text from origin/main and the
working-tree 1.1.0 text with identical expectations, proving the default (auto_off_minutes 0)
is exactly 1.0.0. Group 9 checks the hand-written baseline against 1.1.0 with default inputs
and with an explicit 0.

Auto-off behaviour (groups 10+) runs under a virtual clock: loop.call_later delays at or
above a threshold are queued instead of scheduled and fired by advance(), while time.time
and the template now()/utcnow() track real elapsed time plus a test-controlled offset, so
last_changed stamps and template arithmetic jump on demand. Long-lived runs use background
tasks and stay alive across steps instead of being gathered. Three mutants (ownership check
removed, door-closed check removed, final override recheck removed) each make their test
fail, proving the checks discriminate.
"""

import asyncio
import heapq
import logging
import subprocess
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.helpers import condition as condition_helper, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.script import _set_result_unless_done as _SCRIPT_TIMEOUT_CB
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/door_open_light/v1/door_open_light.yaml"
PREV_REF = "origin/main"

DOOR_A = "binary_sensor.example_front_door"
DOOR_B = "binary_sensor.example_back_door"
DOOR_C = "binary_sensor.example_side_door"
LIGHT_A = "light.example_hall"
LIGHT_B = "light.example_kitchen"
LIGHT_C = "light.example_porch"
NIGHT = "binary_sensor.example_night"
OVERRIDE = "input_boolean.example_override"
BLOCK_1 = "input_boolean.example_block"
BLOCK_2 = "binary_sensor.example_block_sensor"
OTHER = "binary_sensor.example_other"

# Instance for door A / lights A (and for door B / light C in the parity run).
INST_A = {"door_sensors": [DOOR_A], "lights": [LIGHT_A], "night_entity": NIGHT}
INST_B = {"door_sensors": [DOOR_B], "lights": [LIGHT_C], "night_entity": NIGHT}

# Hand-written equivalent of today's pattern: one automation, two doors, choose by trigger id.
BASELINE = """
- id: example_door_light_baseline
  alias: "Example door light baseline"
  description: ''
  mode: single
  triggers:
    - trigger: state
      entity_id:
        - binary_sensor.example_front_door
      id: Front
      from: 'off'
      to: 'on'
    - trigger: state
      entity_id:
        - binary_sensor.example_back_door
      id: Back
      from: 'off'
      to: 'on'
  conditions:
    - condition: state
      entity_id: binary_sensor.example_night
      state: 'on'
  actions:
    - choose:
        - conditions:
            - condition: trigger
              id:
                - Front
          sequence:
            - if:
                - condition: state
                  entity_id: light.example_hall
                  state:
                    - 'off'
              then:
                - action: light.turn_on
                  metadata: {}
                  data: {}
                  target:
                    entity_id:
                      - light.example_hall
        - conditions:
            - condition: trigger
              id:
                - Back
          sequence:
            - if:
                - condition: state
                  entity_id: light.example_porch
                  state:
                    - 'off'
              then:
                - action: light.turn_on
                  metadata: {}
                  data: {}
                  target:
                    entity_id:
                      - light.example_porch
"""


def load_texts():
    """Return {label: blueprint text} for 1.0.0 (origin/main) and 1.1.0 (worktree)."""
    current = (ROOT / SOURCE).read_text()
    proc = subprocess.run(
        ["git", "-C", str(ROOT), "show", f"{PREV_REF}:{SOURCE}"],
        capture_output=True, text=True,
    )
    assert proc.returncode == 0, proc.stderr
    return {"1.0.0": proc.stdout, "1.1.0": current}


def expand(text, bp_inputs, index=0):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": f"test_door_open_light_{index}",
        "alias": f"Test door open light {index}",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def bp(text, *inputs):
    return lambda: [expand(text, item, index) for index, item in enumerate(inputs)]


def baseline():
    return [PLATFORM_SCHEMA(item) for item in parse_yaml(BASELINE)]


async def run(automations, initial, steps, *, manual=False):
    """Attach the triggers, apply `steps`, return the captured `light.turn_on` calls.

    automations: callable returning the validated automation configs (called once `hass` exists).
    steps: (entity_id, state, attributes).
    manual: run every automation once with no trigger and conditions skipped (UI "Run").
    """
    with tempfile.TemporaryDirectory(prefix="door-open-light-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        await trigger_helper.async_setup(hass)

        calls = []

        @core.callback
        def turn_on(call):
            data = dict(call.data)
            entities = data.pop("entity_id")
            entities = [entities] if isinstance(entities, str) else list(entities)
            calls.append({"entities": sorted(entities), "data": data})

        hass.services.async_register("light", "turn_on", turn_on)
        for entity_id, state in initial.items():
            hass.states.async_set(entity_id, state)

        pending = []
        unsubs = []
        scripts = []
        run_actions_list = []
        # Schema validation builds Template objects, which need `hass` to exist already.
        for index, valid in enumerate(automations()):
            name = f"test_door_open_light_{index}"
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

            async def run_actions(run_variables, skip_conditions=False, valid=valid, trigger_vars=trigger_vars, cond_fn=cond_fn, script=script):
                variables = valid["variables"].async_render(hass, {**trigger_vars, **run_variables}) if "variables" in valid else {**trigger_vars, **run_variables}
                if skip_conditions or cond_fn(variables):
                    await script.async_run(variables, core.Context())

            run_actions_list.append(run_actions)

            @core.callback
            def action(run_variables, context=None, run_actions=run_actions):
                pending.append(hass.async_create_task(run_actions(run_variables)))

            unsub = await async_initialize_triggers(
                hass, triggers, action, "automation", name, lambda level, msg, **kw: None, variables=trigger_vars,
            )
            if unsub:
                unsubs.append(unsub)
        try:
            if manual:
                for run_actions in run_actions_list:
                    await run_actions({}, skip_conditions=True)
                await hass.async_block_till_done()
            for entity_id, state, attrs in steps:
                hass.states.async_set(entity_id, state, attrs or {})
                await hass.async_block_till_done()
                if pending:
                    await asyncio.gather(*pending)  # raises if an action errored
                    pending.clear()
                await hass.async_block_till_done()
            return calls
        finally:
            for unsub in unsubs:
                unsub()
            for script in scripts:
                await script.async_stop()
            await hass.async_stop()


def base(**extra):
    """Doors closed, night on, lights off, plus extras."""
    return {
        DOOR_A: "off", DOOR_B: "off", DOOR_C: "off",
        LIGHT_A: "off", LIGHT_B: "off", LIGHT_C: "off",
        NIGHT: "on", **extra,
    }


def open_a():
    return [(DOOR_A, "on", None)]


async def legacy_groups(text, tag, ok):
    """Groups 1-8, unchanged expectations, run against one blueprint text."""
    one = bp(text, INST_A)

    # 1. Door off -> on, night on, all lights off: one turn_on, the lights as target, no data keys.
    calls = await run(one, base(), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    two_lights = bp(text, {**INST_A, "lights": [LIGHT_A, LIGHT_B]})
    calls = await run(two_lights, base(), open_a())
    assert calls == [{"entities": [LIGHT_A, LIGHT_B], "data": {}}], calls
    ok(f"[{tag}] door opens at night, lights off: one light.turn_on on the lights, no data")

    # 2. brightness_pct 40 -> data brightness_pct; 0 / unset -> no data.
    calls = await run(bp(text, {**INST_A, "brightness_pct": 40}), base(), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {"brightness_pct": 40}}], calls
    calls = await run(bp(text, {**INST_A, "brightness_pct": 0}), base(), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    ok(f"[{tag}] brightness_pct 40 sends brightness_pct 40; 0 sends nothing")

    # 3. Night off / unavailable / unknown -> no call; night_entity empty -> call.
    for night_state in ("off", "unavailable", "unknown"):
        calls = await run(one, base(**{NIGHT: night_state}), open_a())
        assert calls == [], (night_state, calls)
    no_night = bp(text, {"door_sensors": [DOOR_A], "lights": [LIGHT_A]})
    calls = await run(no_night, base(**{NIGHT: "off"}), open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    ok(f"[{tag}] night off/unavailable/unknown: no call; night_entity empty: call")

    # 4. Any light on / unavailable / unknown -> no call (also with two lights, one on).
    for light_state in ("on", "unavailable", "unknown"):
        calls = await run(one, base(**{LIGHT_A: light_state}), open_a())
        assert calls == [], (light_state, calls)
        calls = await run(two_lights, base(**{LIGHT_B: light_state}), open_a())
        assert calls == [], (light_state, calls)
    ok(f"[{tag}] any light on/unavailable/unknown: no call, including one on in a two-light list")

    # 5. Door edges that must not turn a light on.
    for start in ("unavailable", "unknown"):
        calls = await run(one, base(**{DOOR_A: start}), open_a())
        assert calls == [], (start, calls)
    calls = await run(one, base(**{DOOR_A: "on"}), [(DOOR_A, "off", None)])
    assert calls == [], calls
    calls = await run(one, base(), [(DOOR_A, "off", {"battery": "ok"})])
    assert calls == [], calls
    calls = await run(one, base(), [(DOOR_A, "unavailable", None), (DOOR_A, "on", None)])
    assert calls == [], calls
    ok(f"[{tag}] unavailable/unknown -> on, on -> off, off -> off attribute change: no call")

    # 6. Override, blocking entities, extra conditions.
    controlled = bp(text, {
        **INST_A,
        "automation_override": OVERRIDE,
        "blocking_entities": [BLOCK_1, BLOCK_2],
        "extra_conditions": [{"condition": "state", "entity_id": OTHER, "state": "on"}],
    })
    clear = base(**{OVERRIDE: "off", BLOCK_1: "off", BLOCK_2: "off", OTHER: "on"})
    calls = await run(controlled, clear, open_a())
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    for key, value in ((OVERRIDE, "on"), (BLOCK_1, "on"), (BLOCK_2, "on"), (OTHER, "off")):
        calls = await run(controlled, {**clear, key: value}, open_a())
        assert calls == [], (key, value, calls)
    # Unset overrides and blockers validate and do not block.
    calls = await run(one, base(), open_a())
    assert len(calls) == 1, calls
    ok(f"[{tag}] override on, blocker on (either), extra condition false: no call; all clear: call")

    # 7. Two door sensors in one instance: each off -> on triggers.
    doors = bp(text, {**INST_A, "door_sensors": [DOOR_A, DOOR_B]})
    calls = await run(doors, base(), [(DOOR_A, "on", None)])
    assert len(calls) == 1, calls
    calls = await run(doors, base(), [(DOOR_B, "on", None)])
    assert len(calls) == 1, calls
    calls = await run(doors, base(), [(DOOR_C, "on", None)])
    assert calls == [], calls
    ok(f"[{tag}] two door sensors: each triggers, an unlisted door does not")

    # 8. Manual run (no trigger, conditions skipped): call if all lights off, none if any on; no error.
    calls = await run(one, base(), [], manual=True)
    assert calls == [{"entities": [LIGHT_A], "data": {}}], calls
    calls = await run(one, base(**{NIGHT: "off"}), [], manual=True)
    assert len(calls) == 1, calls  # conditions are skipped by Run
    calls = await run(two_lights, base(**{LIGHT_B: "on"}), [], manual=True)
    assert calls == [], calls
    ok(f"[{tag}] manual run: turns the lights on if all off, nothing if any is on, no error")


VIRTUAL_AFTER = 1.0  # loop.call_later delays at/above this are test-driven, not real


class _VHandle:
    """Stand-in for an asyncio TimerHandle owned by the virtual clock."""

    def __init__(self, when):
        self._when = when
        self._cancelled = False

    def when(self):
        return self._when

    def cancelled(self):
        return self._cancelled

    def cancel(self):
        self._cancelled = True


class VirtualClock:
    """Drive minute-scale waits and the HA wall/template clocks together.

    loop.call_later delays at or above VIRTUAL_AFTER seconds for script wait/delay
    timeouts (matched by callback identity) are queued instead of scheduled;
    advance() fires the due ones through the real loop, so everything else
    stays real and the loop never stalls. time.time and the
    template now()/utcnow() track real elapsed time plus the test-controlled
    offset, so last_changed stamps and template arithmetic jump with advance().
    Long-lived script runs use background tasks so block_till_done settles
    while they park on queued timers.
    """

    def __init__(self, hass):
        self._hass = hass
        self._real_call_later = hass.loop.call_later
        self._real_create_task = hass.async_create_task_internal
        self._queue = []  # heap of (deadline, seq, callback, args, handle)
        self._seq = 0
        self.offset = 0.0
        self._real_time = time.time
        self._real_utcnow = dt_util.utcnow
        self._real_now = dt_util.now

    def vnow(self):
        return self._real_time() + self.offset

    def start(self):
        clock = self
        real_call_later = self._real_call_later
        real_time = self._real_time
        real_utcnow = self._real_utcnow
        real_now = self._real_now

        def call_later(delay, callback, *args, context=None):
            # Only script wait/delay timeouts (their own callback identity) go
            # virtual; everything else (asyncio.wait timeouts, sleeps, HA
            # internals) stays real so the loop never stalls.
            if not (float(delay) >= VIRTUAL_AFTER and callback is _SCRIPT_TIMEOUT_CB):
                return real_call_later(delay, callback, *args, context=context)
            handle = _VHandle(clock.vnow() + float(delay))
            clock._seq += 1
            heapq.heappush(clock._queue, (handle.when(), clock._seq, callback, args, handle))
            return handle

        self._hass.loop.call_later = call_later

        def create_task_internal(target, name=None, eager_start=True):
            # Only script sub-runs (nested sequences, repeat bodies: the
            # script.async_run coroutine) go to background tasks, so
            # block_till_done settles while they park on queued virtual
            # timers. Awaiting them still works the same. Everything else
            # (service calls included) stays tracked so block_till_done
            # waits for it: otherwise the test would race the service call.
            code = getattr(target, "cr_code", None)
            if (
                code is not None
                and code.co_name == "async_run"
                and code.co_filename.endswith("helpers/script.py")
            ):
                return self._hass.async_create_background_task(
                    target, name or "door-open-light-test", eager_start=eager_start
                )
            return self._real_create_task(target, name=name, eager_start=eager_start)

        self._hass.async_create_task_internal = create_task_internal

        def vtime():
            return real_time() + clock.offset

        def vutcnow():
            return real_utcnow() + timedelta(seconds=clock.offset)

        def vnow(time_zone=None):
            return real_now(time_zone) + timedelta(seconds=clock.offset)

        time.time = vtime
        dt_util.utcnow = vutcnow
        dt_util.now = vnow

    def stop(self):
        self._hass.loop.call_later = self._real_call_later
        self._hass.async_create_task_internal = self._real_create_task
        time.time = self._real_time
        dt_util.utcnow = self._real_utcnow
        dt_util.now = self._real_now

    def forward(self, seconds):
        self.offset += seconds

    def fire_due(self):
        """Send every due timer callback through the real loop. Returns the count."""
        now = self.vnow()
        due = []
        while self._queue and self._queue[0][0] <= now:
            _, _, callback, args, handle = heapq.heappop(self._queue)
            if not handle.cancelled():
                due.append((callback, args))
        for callback, args in due:
            self._hass.loop.call_soon(callback, *args)
        return len(due)


class VEnv:
    """Drive automations under the virtual clock; long-lived runs stay alive across steps."""

    def __init__(self, hass, config_dir, clock, calls, scripts, run_actions_list, unsubs):
        self.hass = hass
        self._config_dir = config_dir
        self.clock = clock
        self.calls = calls
        self._scripts = scripts
        self._run = run_actions_list
        self._unsubs = unsubs
        self.tasks = []
        self.errors = []

    def _note(self, task):
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                self.errors.append(exc)

    def _spawn(self, coro):
        # Background tasks: block_till_done does not wait for them, so the
        # loop settles while a run parks on a queued virtual timer.
        task = self.hass.async_create_background_task(coro, name="door-open-light-test")
        task.add_done_callback(self._note)
        self.tasks.append(task)
        return task

    async def _pump(self, rounds=500):
        # Background script runs are invisible to block_till_done, which can
        # return after a single loop pass while they still have steps queued.
        # Yield enough passes for every queued step to run to its next park
        # point (a queued virtual timer) or to completion.
        for _ in range(rounds):
            await asyncio.sleep(0)

    async def set(self, entity_id, state, attrs=None):
        self.hass.states.async_set(entity_id, state, attrs or {})
        await self.hass.async_block_till_done()
        await self._pump()

    async def advance(self, seconds):
        self.clock.forward(seconds)
        for _ in range(25):
            fired = self.clock.fire_due()
            await self.hass.async_block_till_done()
            await self._pump()
            if not fired:
                break

    async def manual(self):
        for run_actions in self._run:
            self._spawn(run_actions({}, skip_conditions=True))
        await self.hass.async_block_till_done()
        await self._pump()

    def on_calls(self):
        return [c for c in self.calls if c["service"] == "light.turn_on"]

    def off_calls(self):
        return [c for c in self.calls if c["service"] == "light.turn_off"]

    def alive(self):
        return [t for t in self.tasks if not t.done()]

    async def finish(self):
        for script in self._scripts:
            await script.async_stop()
        await self.hass.async_block_till_done()
        for task in self.tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        for unsub in self._unsubs:
            unsub()
        self.clock.stop()
        await self.hass.async_stop()
        self._config_dir.cleanup()


async def run_virtual(automations, initial):
    """Set up like run(), but return a VEnv: runs stay alive, time is virtual."""
    config_dir = tempfile.TemporaryDirectory(prefix="door-open-light-virtual-")
    hass = core.HomeAssistant(config_dir.name)
    core._hass.hass = hass
    hass.config.time_zone = "UTC"
    loader.async_setup(hass)
    await trigger_helper.async_setup(hass)
    clock = VirtualClock(hass)
    clock.start()

    calls = []

    @core.callback
    def capture(service):
        def handler(call):
            data = dict(call.data)
            entities = data.pop("entity_id")
            entities = [entities] if isinstance(entities, str) else list(entities)
            calls.append({"service": service, "entities": sorted(entities), "data": data})
        return handler

    hass.services.async_register("light", "turn_on", capture("light.turn_on"))
    hass.services.async_register("light", "turn_off", capture("light.turn_off"))
    for entity_id, state in initial.items():
        hass.states.async_set(entity_id, state)

    tasks = []
    errors = []

    def note(task):
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                errors.append(exc)

    unsubs = []
    scripts = []
    run_actions_list = []
    for index, valid in enumerate(automations()):
        name = f"test_door_open_light_{index}"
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

        async def run_actions(run_variables, skip_conditions=False, valid=valid, trigger_vars=trigger_vars, cond_fn=cond_fn, script=script):
            variables = valid["variables"].async_render(hass, {**trigger_vars, **run_variables}) if "variables" in valid else {**trigger_vars, **run_variables}
            if skip_conditions or cond_fn(variables):
                await script.async_run(variables, core.Context())

        run_actions_list.append(run_actions)

        @core.callback
        def action(run_variables, context=None, run_actions=run_actions):
            # Background task so block_till_done settles while the run waits.
            task = hass.async_create_background_task(run_actions(run_variables), name="door-open-light-test")
            task.add_done_callback(note)
            tasks.append(task)

        unsub = await async_initialize_triggers(
            hass, triggers, action, "automation", name, lambda level, msg, **kw: None, variables=trigger_vars,
        )
        if unsub:
            unsubs.append(unsub)
    env = VEnv(hass, config_dir, clock, calls, scripts, run_actions_list, unsubs)
    env.tasks = tasks
    env.errors = errors
    await hass.async_block_till_done()
    return env

AUTO10 = {"door_sensors": [DOOR_A], "lights": [LIGHT_A], "night_entity": NIGHT, "auto_off_minutes": 10}
OFF_AFTER_S = 10 * 60

OWN_CHECK = "and as_timestamp(st.last_changed) == item.changed and b_ok"
DOOR_CHECK = "{%- set due = closed_all and (now().timestamp() >= due_at) -%}"
FINAL_OVERRIDE = "{{ not (override_e != '' and is_state(override_e, 'on')) }}"


def mutant(text, old, new, count):
    found = text.count(old)
    assert found == count, (found, count, old)
    return text.replace(old, new)


async def main():
    texts = load_texts()
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    for tag, text in texts.items():
        await legacy_groups(text, tag, ok)

    text = texts["1.1.0"]

    # 9. Parity with the hand-written two-branch automation (two instances vs one automation),
    # both with default inputs and with an explicit auto_off_minutes 0.
    both = bp(text, INST_A, INST_B)
    both_zero = bp(text, {**INST_A, "auto_off_minutes": 0}, {**INST_B, "auto_off_minutes": 0})
    cases = {
        "front door at night": (base(), [(DOOR_A, "on", None)]),
        "back door at night": (base(), [(DOOR_B, "on", None)]),
        "both doors at night": (base(), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "day": (base(**{NIGHT: "off"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "night unavailable": (base(**{NIGHT: "unavailable"}), [(DOOR_A, "on", None)]),
        "night unknown": (base(**{NIGHT: "unknown"}), [(DOOR_B, "on", None)]),
        "front light on": (base(**{LIGHT_A: "on"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "back light on": (base(**{LIGHT_C: "on"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "light unavailable": (base(**{LIGHT_A: "unavailable", LIGHT_C: "unknown"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "door unavailable -> on": (base(**{DOOR_A: "unavailable", DOOR_B: "unknown"}), [(DOOR_A, "on", None), (DOOR_B, "on", None)]),
        "door closes": (base(**{DOOR_A: "on", DOOR_B: "on"}), [(DOOR_A, "off", None), (DOOR_B, "off", None)]),
        "attribute change": (base(), [(DOOR_A, "off", {"x": 1}), (DOOR_B, "off", {"x": 1})]),
    }
    for name, (init, steps) in cases.items():
        new = sorted(map(str, await run(both, init, steps)))
        new_zero = sorted(map(str, await run(both_zero, init, steps)))
        old = sorted(map(str, await run(baseline, init, steps)))
        assert new == old and new_zero == old, (name, old, new, new_zero)
    ok("two blueprint instances and the hand-written automation make identical calls (12 cases, default and explicit 0)")

    on1 = [{"service": "light.turn_on", "entities": [LIGHT_A], "data": {}}]
    off1 = [{"service": "light.turn_off", "entities": [LIGHT_A], "data": {}}]

    # 10. Off N minutes after the door closes.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    assert env.on_calls() == on1, env.calls
    assert len(env.alive()) == 1
    await env.set(LIGHT_A, "on")
    await env.advance(10)  # ramp passes, snapshot taken
    await env.set(DOOR_A, "off")
    await env.advance(540)  # 9 min of the 10: not due
    assert env.off_calls() == [], env.calls
    await env.advance(61)  # past due
    assert env.off_calls() == off1, env.calls
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("off 10 min after close; still on at 9 min")

    # 10b. Single-string door/lights inputs normalize to lists.
    str10 = {"door_sensors": DOOR_A, "lights": LIGHT_A, "night_entity": NIGHT, "auto_off_minutes": 10}
    env = await run_virtual(bp(text, str10), base())
    await env.set(DOOR_A, "on")
    assert env.on_calls() == on1, env.calls
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.advance(OFF_AFTER_S + 1)
    assert env.off_calls() == off1, env.calls
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("single-string door/lights inputs: off after close")

    # 11. A door left open for hours holds the lights on; the run stays alive.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.advance(3 * 3600)
    assert env.off_calls() == [], env.calls
    assert len(env.alive()) == 1 and env.errors == []
    await env.finish()
    ok("door left open for hours: lights stay on, run alive")

    # 12. Reopening during the countdown restarts it.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.advance(300)
    await env.set(DOOR_A, "on")
    await env.set(DOOR_A, "off")
    await env.advance(590)  # past the original due moment, before the restarted one
    assert env.off_calls() == [], env.calls
    await env.advance(15)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("reopen during countdown restarts it")

    # 13. Two doors: one still open holds; the second close starts the countdown.
    two_doors = {"door_sensors": [DOOR_A, DOOR_B], "lights": [LIGHT_A], "night_entity": NIGHT, "auto_off_minutes": 10}
    env = await run_virtual(bp(text, two_doors), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(DOOR_B, "on")  # rejected by mode: single, but watched by the wait
    assert len(env.on_calls()) == 1, env.calls
    await env.advance(600)
    assert env.off_calls() == [], env.calls
    await env.set(DOOR_B, "off")
    await env.advance(590)
    assert env.off_calls() == [], env.calls
    await env.advance(15)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("two doors: one open holds; countdown runs from the last close")

    # 14. A light that is already on is never taken over, even with auto-off on.
    env = await run_virtual(bp(text, AUTO10), base(**{LIGHT_A: "on"}))
    await env.set(DOOR_A, "on")
    assert env.on_calls() == [] and env.off_calls() == [], env.calls
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("already-on light is never taken over (auto-off on)")

    # 15. A light switched off by hand is left alone.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(LIGHT_A, "off")
    await env.advance(700)
    assert env.off_calls() == [], env.calls
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("light switched off by hand is left alone")

    # 16. Off-then-on by hand is not ours any more.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(LIGHT_A, "off")
    await env.set(LIGHT_A, "on")
    await env.advance(700)
    assert env.off_calls() == [], env.calls
    assert env.errors == []
    await env.finish()
    ok("light switched off and on again is left alone")

    # 17. Dimmed by hand is not ours any more.
    dim10 = {**AUTO10, "brightness_pct": 40}
    env = await run_virtual(bp(text, dim10), base())
    await env.set(DOOR_A, "on")
    assert env.on_calls() == [{"service": "light.turn_on", "entities": [LIGHT_A], "data": {"brightness_pct": 40}}], env.calls
    await env.set(LIGHT_A, "on", {"brightness": 102})
    await env.advance(10)  # snapshot sees brightness 102
    await env.set(DOOR_A, "off")
    await env.set(LIGHT_A, "on", {"brightness": 200})
    await env.advance(700)
    assert env.off_calls() == [], env.calls
    assert env.errors == []
    await env.finish()
    ok("light dimmed by hand is left alone")

    # 18. One of two lights changed: the other still goes off.
    ab10 = {"door_sensors": [DOOR_A], "lights": [LIGHT_A, LIGHT_B], "night_entity": NIGHT, "auto_off_minutes": 10}
    env = await run_virtual(bp(text, ab10), base())
    await env.set(DOOR_A, "on")
    assert len(env.on_calls()) == 1 and env.on_calls()[0]["entities"] == [LIGHT_A, LIGHT_B], env.calls
    await env.set(LIGHT_A, "on")
    await env.set(LIGHT_B, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(LIGHT_B, "off")
    await env.advance(700)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("one of two lights changed: the other still goes off")

    # 19. A brightness ramp inside the first 10 s still counts as ours.
    env = await run_virtual(bp(text, dim10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on", {"brightness": 50})
    await env.advance(5)
    await env.set(LIGHT_A, "on", {"brightness": 200})
    await env.advance(5)  # snapshot sees the settled brightness
    await env.set(DOOR_A, "off")
    await env.advance(OFF_AFTER_S + 1)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("brightness ramp inside the first 10 s still counts as ours")

    # 20. An unavailable door holds the lights on.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "unavailable")
    await env.advance(3600)
    assert env.off_calls() == [], env.calls
    assert len(env.alive()) == 1
    await env.set(DOOR_A, "off")
    await env.advance(OFF_AFTER_S + 1)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("unavailable door holds; off after it closes")

    # 21. An unavailable light has nothing left to turn off.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(LIGHT_A, "unavailable")
    await env.advance(700)
    assert env.off_calls() == [], env.calls
    assert env.errors == []
    await env.finish()
    ok("unavailable light is left alone")

    # 22. Override on at the off leaves the lights on.
    ovr10 = {**AUTO10, "automation_override": OVERRIDE}
    env = await run_virtual(bp(text, ovr10), base(**{OVERRIDE: "off"}))
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(OVERRIDE, "on")
    await env.advance(700)
    assert env.off_calls() == [], env.calls
    assert env.errors == []
    await env.finish()
    ok("override on at the off leaves the lights on")

    # 23. A blocking entity on at the off leaves the lights on.
    blk10 = {**AUTO10, "blocking_entities": [BLOCK_1]}
    env = await run_virtual(bp(text, blk10), base(**{BLOCK_1: "off"}))
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(BLOCK_1, "on")
    await env.advance(700)
    assert env.off_calls() == [], env.calls
    assert env.errors == []
    await env.finish()
    ok("blocking entity on at the off leaves the lights on")

    # 24. Manual Run with the door closed long ago still waits the full time.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.advance(5 * 3600)  # door last_changed is now long ago
    await env.manual()
    assert env.on_calls() == on1, env.calls
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.advance(599)
    assert env.off_calls() == [], env.calls
    await env.advance(5)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("manual run with the door closed long ago waits the full time")

    # 25. Night ending during the wait does not stop the off.
    env = await run_virtual(bp(text, AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(NIGHT, "off")
    await env.advance(700)
    assert env.off_calls() == off1, env.calls
    assert env.errors == []
    await env.finish()
    ok("night ending during the wait: still off")

    # 26. With auto-off off (default and explicit 0) the run ends at once.
    for label, inputs in (("default", INST_A), ("explicit 0", {**INST_A, "auto_off_minutes": 0})):
        env = await run_virtual(bp(text, inputs), base())
        await env.set(DOOR_A, "on")
        assert env.on_calls() == on1, (label, env.calls)
        assert env.off_calls() == [], env.calls
        assert env.alive() == [] and env.errors == [], label
        await env.finish()
    ok("auto-off off (default and explicit 0): same call, run ends at once")

    # 27. Mutant without the ownership check turns a dimmed light off.
    env = await run_virtual(bp(mutant(text, OWN_CHECK, "", 3), dim10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on", {"brightness": 102})
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(LIGHT_A, "on", {"brightness": 200})
    await env.advance(700)
    assert env.off_calls() == off1, env.calls  # wrong: a careful run leaves it on
    await env.finish()
    ok("mutant without the ownership check turns a dimmed light off")

    # 28. Mutant without the door-closed check turns the lights off with the door open.
    env = await run_virtual(bp(mutant(text, DOOR_CHECK, "{%- set due = (now().timestamp() >= due_at) -%}", 2), AUTO10), base())
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.advance(1900)  # door still open, past the 30 min slow recheck
    assert env.off_calls() == off1, env.calls  # wrong: a careful run holds while open
    await env.finish()
    ok("mutant without the door-closed check turns off with the door open")

    # 29. Mutant without the final override recheck turns the lights off anyway.
    env = await run_virtual(bp(mutant(text, FINAL_OVERRIDE, "{{ true }}", 1), ovr10), base(**{OVERRIDE: "off"}))
    await env.set(DOOR_A, "on")
    await env.set(LIGHT_A, "on")
    await env.advance(10)
    await env.set(DOOR_A, "off")
    await env.set(OVERRIDE, "on")
    await env.advance(700)
    assert env.off_calls() == off1, env.calls  # wrong: a careful run leaves them on
    await env.finish()
    ok("mutant without the final override recheck turns off anyway")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())

