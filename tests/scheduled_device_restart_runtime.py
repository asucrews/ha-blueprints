"""Offline HA automation-runtime checks for scheduled_device_restart; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. The blueprint
is expanded, its variables rendered and its actions run on a bare Home Assistant core with a
virtual clock, one scheduled run at a time (the time trigger itself cannot fire in a test, so
its config is validated and the run is started directly, exactly as a manual Run starts it).
Fake `button` services capture every `button.press` call and fake `notify` services capture the
summary notification; the test drives each button's state (present, unavailable, back) between
steps. Usage: python tests/scheduled_device_restart_runtime.py
Fixtures use generic entities.

Timeout and gap waits run under a virtual clock: loop.call_later delays at or above a
threshold are queued instead of scheduled and fired by advance(), while time.time and the
template now()/utcnow() track real elapsed time plus a test-controlled offset, so timeouts
jump on demand. Long-lived runs use background tasks and stay alive across steps instead of
being gathered. Three mutants (stop-after-no-return removed, already-offline check removed,
return wait removed) each make their scenario behave wrongly, proving the checks discriminate.
"""

import asyncio
import heapq
import logging
import tempfile
import time
from datetime import timedelta
from pathlib import Path

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import __version__ as HA_VERSION
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import condition as condition_helper, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.script import _set_result_unless_done as _SCRIPT_TIMEOUT_CB
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util import dt as dt_util
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/scheduled_device_restart/v1/scheduled_device_restart.yaml"

B1 = "button.example_restart_1"
B2 = "button.example_restart_2"
B3 = "button.example_restart_3"
BUTTONS = [B1, B2, B3]
NAMES = {B1: "Example Restart 1", B2: "Example Restart 2", B3: "Example Restart 3"}
BACK = "2026-12-23T04:01:00+00:00"
NOTIFY = "notify.test_phone"
OTHER = "binary_sensor.example_holding"


def base_inputs(**extra):
    """Small timeouts so every wait jumps on one advance()."""
    inputs = {
        "restart_buttons": list(BUTTONS),
        "restart_time": "04:00:00",
        "gap_seconds": 10,
        "offline_timeout_seconds": 5,
        "return_timeout_seconds": 10,
        "notify_action": NOTIFY,
        "notification_tag": "test-restart-tag",
    }
    inputs.update(extra)
    return inputs


def load_text():
    return (ROOT / SOURCE).read_text()


def expand(text, bp_inputs, index=0):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": f"test_scheduled_device_restart_{index}",
        "alias": f"Test scheduled device restart {index}",
        "use_blueprint": {"path": "test.yaml", "input": bp_inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def bp(text, *inputs):
    return lambda: [expand(text, item, index) for index, item in enumerate(inputs)]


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
    offset, so timeout arithmetic jumps with advance(). Long-lived script runs
    use background tasks so block_till_done settles while they park on queued
    timers.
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
            # Only script sub-runs (the script.async_run coroutine) go to
            # background tasks, so block_till_done settles while they park on
            # queued virtual timers. Everything else stays tracked.
            code = getattr(target, "cr_code", None)
            if (
                code is not None
                and code.co_name == "async_run"
                and code.co_filename.endswith("helpers/script.py")
            ):
                return self._hass.async_create_background_task(
                    target, name or "scheduled-device-restart-test", eager_start=eager_start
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
    """Drive one scheduled run under the virtual clock; it stays alive across steps."""

    def __init__(self, hass, config_dir, clock, presses, notifies, raise_on, run_task,
                 allow_down=()):
        self.hass = hass
        self._config_dir = config_dir
        self.clock = clock
        self.presses = presses
        self.notifies = notifies
        self._raise_on = raise_on
        self.task = run_task
        self.allow_down = set(allow_down)
        self.errors = []
        if run_task is not None:
            run_task.add_done_callback(self._note)

    def _note(self, task):
        if not task.cancelled():
            exc = task.exception()
            if exc is not None:
                self.errors.append(exc)

    async def _pump(self, rounds=500):
        # The background run is invisible to block_till_done, which can
        # return after a single loop pass while it still has steps queued.
        # Yield enough passes for every queued step to run to its next park
        # point (a queued virtual timer) or to completion.
        for _ in range(rounds):
            await asyncio.sleep(0)

    async def set(self, entity_id, state):
        self.hass.states.async_set(entity_id, state)
        await self.hass.async_block_till_done()
        await self._pump()
        self.check_single()

    async def advance(self, seconds):
        self.clock.forward(seconds)
        for _ in range(25):
            fired = self.clock.fire_due()
            await self.hass.async_block_till_done()
            await self._pump()
            if not fired:
                break
        self.check_single()

    async def wait_for_presses(self, count):
        for _ in range(200):
            await self._pump(50)
            if len(self.presses) >= count:
                return
        raise AssertionError(f"only {len(self.presses)} presses, wanted {count}")

    def check_single(self):
        """The run never takes two devices down at once (pre-existing offline excluded)."""
        down = [e for e in BUTTONS if self.hass.states.get(e) is not None
                and self.hass.states.get(e).state == "unavailable"]
        assert len([e for e in down if e not in self.allow_down]) <= 1, down

    def alive(self):
        if self.task is None:
            return []
        return [] if self.task.done() else [self.task]

    async def finish(self):
        self.clock.stop()
        if self.task is not None and not self.task.done():
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        await self.hass.async_block_till_done()
        await self.hass.async_stop()
        self._config_dir.cleanup()


async def start_run(automations, initial, *, skip_conditions=False, raise_on=(), allow_down=()):
    """Validate the blueprint, check the trigger, gate on conditions, start the run.

    The daily time trigger cannot fire in a test, so its config is validated
    (proving `at` wiring) and the run starts directly, exactly as a manual Run
    starts it. skip_conditions mirrors the UI Run (conditions skipped).
    """
    config_dir = tempfile.TemporaryDirectory(prefix="scheduled-device-restart-")
    hass = core.HomeAssistant(config_dir.name)
    core._hass.hass = hass
    hass.config.time_zone = "UTC"
    loader.async_setup(hass)
    await trigger_helper.async_setup(hass)
    clock = VirtualClock(hass)
    clock.start()

    presses = []
    notifies = []

    @core.callback
    def press(call):
        entities = call.data.get("entity_id")
        entities = [entities] if isinstance(entities, str) else list(entities)
        presses.extend(entities)  # the attempt counts even if the press raises
        for entity in entities:
            if entity in raise_on:
                raise HomeAssistantError(f"test press failure for {entity}")

    hass.services.async_register("button", "press", press)

    @core.callback
    def notify(call):
        notifies.append(dict(call.data))

    hass.services.async_register("notify", "test_phone", notify)
    for entity_id, state in initial.items():
        hass.states.async_set(entity_id, state, {"friendly_name": NAMES.get(entity_id, entity_id)})

    valid = automations()[0]
    triggers = await async_validate_trigger_config(hass, valid["triggers"])
    assert any(t.get("id") == "scheduled_time" for t in triggers), triggers
    await async_validate_actions_config(hass, valid["actions"])
    conditions = await condition_helper.async_validate_conditions_config(
        hass, valid.get("conditions", []))
    variables = valid["variables"].async_render(hass, {})
    cond_fn = await condition_helper.async_conditions_from_config(
        hass, conditions, logging.getLogger(__name__), "test_scheduled_device_restart_0")
    script = Script(hass, valid["actions"], "test_scheduled_device_restart_0",
                    "automation", script_mode="single")
    run_task = None
    if skip_conditions or cond_fn(variables):
        run_task = hass.async_create_background_task(
            script.async_run(variables, core.Context()), name="scheduled-device-restart-test")
    await hass.async_block_till_done()
    env = VEnv(hass, config_dir, clock, presses, notifies, raise_on, run_task,
               allow_down=allow_down)
    await env._pump()
    return env


def present(**extra):
    """Every button present with a friendly name; extras override."""
    states = {e: BACK for e in BUTTONS}
    states.update(extra)
    return states


def mutant(text, old, new, count):
    found = text.count(old)
    assert found == count, (found, count, old)
    return text.replace(old, new)


async def main():
    text = load_text()
    print(f"Home Assistant {HA_VERSION}", flush=True)
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    # 1. All succeed in order with the gap; no notification; never two down at once.
    env = await start_run(bp(text, base_inputs()), present())
    await env.wait_for_presses(1)
    assert env.presses == [B1], env.presses
    await env.set(B1, "unavailable")
    assert env.presses == [B1], env.presses  # offline wait done, return wait parking
    await env.set(B1, BACK)
    await env.advance(9)  # gap of 10 not yet over: no next press
    assert env.presses == [B1], env.presses
    await env.advance(2)
    await env.wait_for_presses(2)
    assert env.presses == [B1, B2], env.presses
    await env.set(B2, "unavailable")
    await env.set(B2, BACK)
    await env.advance(11)
    await env.wait_for_presses(3)
    assert env.presses == [B1, B2, B3], env.presses
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert env.notifies == [], env.notifies
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("all succeed in order with the gap, no notification, never two down at once")

    # 2. One button offline before its turn: not pressed, recorded, the rest proceed.
    env = await start_run(bp(text, base_inputs()), present(**{B2: "unavailable"}),
                          allow_down=(B2,))
    await env.wait_for_presses(1)
    assert env.presses == [B1], env.presses
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)  # B1's gap passes; B2 recorded as skipped, B2's gap starts
    await env.advance(11)  # B2's gap passes; B3 pressed
    await env.wait_for_presses(2)  # B2 skipped without a press, B3 pressed
    assert env.presses == [B1, B3], env.presses
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert len(env.notifies) == 1, env.notifies
    note = env.notifies[0]
    assert note["title"] == "Device restart issues", note
    assert "Example Restart 2 (offline, not restarted)" in note["message"], note
    assert note["data"]["tag"] == "test-restart-tag", note
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("offline-before-turn skipped without press, named in one notification")

    # 3. One button never goes unavailable: recorded as did-not-restart, the rest proceed.
    env = await start_run(bp(text, base_inputs()), present())
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)
    await env.wait_for_presses(2)
    assert env.presses == [B1, B2], env.presses
    await env.advance(6)  # offline timeout of 5 passes with B2 never unavailable
    await env.advance(11)  # B2's gap passes; B3 pressed
    await env._pump()
    await env.wait_for_presses(3)
    assert env.presses == [B1, B2, B3], env.presses
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert len(env.notifies) == 1, env.notifies
    assert "Example Restart 2 (did not restart)" in env.notifies[0]["message"], env.notifies
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("never-unavailable recorded as did-not-restart, rest proceed")

    # 4. One button never returns: recorded, the rest skipped without presses.
    env = await start_run(bp(text, base_inputs()), present())
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)
    await env.wait_for_presses(2)
    await env.set(B2, "unavailable")
    await env.advance(11)  # return timeout of 10 passes with B2 still down
    await env.advance(11)  # B2's gap passes; B3 recorded as skipped, summary sent
    await env._pump()
    assert env.presses == [B1, B2], env.presses  # B3 never pressed
    assert len(env.notifies) == 1, env.notifies
    message = env.notifies[0]["message"]
    assert "Example Restart 2 (did not come back)" in message, message
    assert "Example Restart 3 (skipped)" in message, message
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("never-returns stops the run, rest skipped, all named")

    # 5. `unknown` on return counts as back: no notification.
    env = await start_run(bp(text, base_inputs()), present())
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, "unknown")
    await env.advance(11)
    await env.wait_for_presses(2)
    assert env.presses == [B1, B2], env.presses
    await env.set(B2, "unavailable")
    await env.set(B2, BACK)
    await env.advance(11)
    await env.wait_for_presses(3)
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert env.notifies == [], env.notifies
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("unknown on return counts as back")

    # 6. A press that raises does not abort the run.
    env = await start_run(bp(text, base_inputs()), present(), raise_on=(B2,))
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)
    await env.wait_for_presses(2)  # the raising press still counts as attempted
    await env.advance(6)  # B2 never goes unavailable: did-not-restart
    await env.advance(11)  # B2's gap passes; B3 pressed
    await env._pump()
    await env.wait_for_presses(3)
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert len(env.notifies) == 1, env.notifies
    assert "Example Restart 2 (did not restart)" in env.notifies[0]["message"], env.notifies
    assert env.errors == [], env.errors
    await env.finish()
    ok("press failure recorded as did-not-restart, run continues")

    # 7. Extra condition false: scheduled run does nothing.
    cond = [{"condition": "state", "entity_id": OTHER, "state": "on"}]
    env = await start_run(
        bp(text, base_inputs(extra_conditions=cond)), {**present(), OTHER: "off"})
    await env._pump()
    assert env.presses == [] and env.notifies == [], (env.presses, env.notifies)
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("extra condition false: scheduled run does nothing")

    # 8. No notify action set: failures recorded but nothing sent, no error.
    env = await start_run(
        bp(text, base_inputs(notify_action="")), present(**{B2: "unavailable"}),
        allow_down=(B2,))
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)  # B1's gap passes; B2 skipped without notify set
    await env.advance(11)  # B2's gap passes; B3 pressed
    await env.wait_for_presses(2)
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert env.presses == [B1, B3], env.presses
    assert env.notifies == [], env.notifies
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("no notify action: failures recorded, nothing sent, no error")

    # 9. A single button given as a string is restarted.
    env = await start_run(bp(text, base_inputs(restart_buttons=B1)), present())
    await env.wait_for_presses(1)
    assert env.presses == [B1], env.presses
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env._pump()
    assert env.notifies == [], env.notifies
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("single button as a string: restarted, no trailing gap")

    # 10. Manual run skips the conditions and does the same work.
    env = await start_run(
        bp(text, base_inputs(extra_conditions=cond)), {**present(), OTHER: "off"},
        skip_conditions=True)
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)
    await env.wait_for_presses(2)
    await env.set(B2, "unavailable")
    await env.set(B2, BACK)
    await env.advance(11)
    await env.wait_for_presses(3)
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert env.presses == [B1, B2, B3], env.presses
    assert env.notifies == [], env.notifies
    assert env.errors == []
    await env.finish()
    ok("manual run skips conditions and restarts everything")

    # 11. Blueprint defaults validate and run end to end.
    env = await start_run(bp(text, {"restart_buttons": list(BUTTONS)}), present())
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(61)  # default gap of 60
    await env.wait_for_presses(2)
    await env.set(B2, "unavailable")
    await env.set(B2, BACK)
    await env.advance(61)
    await env.wait_for_presses(3)
    await env.set(B3, "unavailable")
    await env.set(B3, BACK)
    await env._pump()
    assert env.notifies == [], env.notifies
    assert env.alive() == [] and env.errors == []
    await env.finish()
    ok("defaults validate and run end to end with no notification")

    # 12. Mutant without the stop: the rest are pressed after a no-return.
    stopped = mutant(text, "stopped: true", "stopped: false", 1)
    env = await start_run(bp(stopped, base_inputs()), present())
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)
    await env.wait_for_presses(2)
    await env.set(B2, "unavailable")
    await env.advance(11)  # return timeout passes; mutant keeps going, B2's gap starts
    await env.advance(11)  # B2's gap passes; B3 pressed
    await env._pump()
    await env.wait_for_presses(3)  # wrong: a careful run never presses B3
    assert env.presses == [B1, B2, B3], env.presses
    await env.finish()
    ok("mutant without the stop presses the rest after a no-return")

    # 13. Mutant without the already-offline check presses the offline button.
    no_precheck = mutant(
        text,
        "{{ (device_missing | bool(false)) or (device_state == 'unavailable') }}",
        "{{ false }}",
        1,
    )
    env = await start_run(bp(no_precheck, base_inputs()), present(**{B1: "unavailable"}))
    await env.wait_for_presses(1)  # wrong: a careful run never presses B1
    assert env.presses == [B1], env.presses
    await env.finish()
    ok("mutant without the offline check presses the offline button")

    # 14. Mutant without the return wait reports success for a device still down.
    no_return_wait = mutant(text, "{{ not is_state(current, 'unavailable') }}", "{{ true }}", 1)
    env = await start_run(bp(no_return_wait, base_inputs()), present())
    await env.wait_for_presses(1)
    await env.set(B1, "unavailable")
    await env.set(B1, BACK)
    await env.advance(11)
    await env.wait_for_presses(2)
    await env.set(B2, "unavailable")  # still down, but the mutant sees it back
    await env.advance(11)  # mutant's instant return plus B2's gap pass; B3 pressed
    await env._pump()
    await env.wait_for_presses(3)  # wrong: a careful run stops here
    assert env.presses == [B1, B2, B3], env.presses
    await env.finish()
    ok("mutant without the return wait treats a down device as back")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
