"""Offline HA automation-runtime checks for smart_bulb_mode_keeper; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed. The blueprint's real
triggers (template with `for:`, state `dead` -> `alive` with `for:`, `homeassistant` start,
`automation_reloaded` event) are attached
to a bare Home Assistant core, so trigger wiring, the busy gate, the ping block, the write loop, the
bulb wait and the notifications all run. Fake services (`select`, `light`, `button`,
`persistent_notification`, one notify action) record every call and change fake device state the way a
real switch would, including cutting power to the bulbs when the select is written.
Usage: python tests/smart_bulb_mode_keeper_runtime.py
Fixtures use generic placeholder entities only. Times are real but small: every wait input is set to
a fraction of a second (the node trigger's fixed 10 s `for:` is tested at its real length).
Mutants at the end remove a check and must make the matching scenario fail.
"""

import asyncio
import logging
import tempfile
import time
from pathlib import Path

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import condition as condition_helper, trigger as trigger_helper
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_initialize_triggers, async_validate_trigger_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/smart_bulb_mode_keeper/v1/smart_bulb_mode_keeper.yaml"

SW = "light.example_switch"
SEL = "select.example_switch_smart_bulb_mode"
NODE = "sensor.example_switch_node_status"
PING = "button.example_switch_ping"
BULB = "light.example_bulb"
BULB2 = "light.example_bulb_two"
GROUP = "light.example_bulb_group"
OTHER = "light.example_other_light"
BUSY1 = "script.example_restart_pre"
BUSY2 = "script.example_restart_post"
NOTIFY_ID = "smart_bulb_mode_keeper_light_example_switch"

VZW31_OPTS = ["Disable", "Enable"]
ZEN71_OPTS = ["Local control disabled", "Local and Z-Wave control enabled", "Local and Z-Wave control disabled"]
USER_CTX = "user-context-id"

# Every wait is a fraction of a second so a scenario takes about a second.
BASE = {
    "switch_entity": SW,
    "sbm_select": SEL,
    "node_status": NODE,
    "ping_button": PING,
    "bulbs": [BULB],
    "bulb_groups": [GROUP],
    "busy_entities": [BUSY1, BUSY2],
    "busy_wait_timeout_s": 3,
    "busy_settle_s": 0.2,
    "out_of_sbm_for_s": 0.3,
    "start_delay_s": 0.3,
    "write_attempts": 3,
    "write_retry_s": 0.1,
    "write_verify_timeout_s": 0.6,
    "ping_attempts": 2,
    "ping_timeout_s": 0.4,
    "ping_retry_delay_s": 0.05,
    "bulb_wait_s": 2,
    "bulb_boot_grace_s": 0.2,
    "notify_service": "",
}


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=AUTOMATION_BLUEPRINT_SCHEMA, expected_domain="automation")
    blueprint.validate()
    instance = {
        "id": "test_smart_bulb_mode_keeper",
        "alias": "Test smart bulb mode keeper",
        "use_blueprint": {"path": "test.yaml", "input": inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


class World:
    """Fake switch, bulbs and services. Writing the select cuts power to `cycle` bulbs."""

    def __init__(self, hass):
        self.hass = hass
        self.calls = []  # {svc, data, t, user}
        self.drop_writes = 0  # next N select writes are silently lost
        self.raise_writes = 0  # next N select writes raise (no ack)
        self.stuck = set()  # selects that never change
        self.deaf = set()  # bulbs that ignore light commands
        self.cycle = [BULB]  # bulbs that lose power on a select write
        self.boot = {}  # bulb -> state it comes back in
        self.boot_then = {}  # bulb -> (state, delay): changes again this long after it came back
        self.boot_delay = 0.3
        self.scheduled = []
        self.on_ping = None

    def set(self, entity_id, state, attrs=None, age=0):
        """Set a state; `age` backdates last_changed (seconds) for a state that changes."""
        old = self.hass.states.get(entity_id)
        self.hass.states.async_set(
            entity_id, state, attrs if attrs is not None else (dict(old.attributes) if old else {}),
            timestamp=(time.time() - age) if age else None,
        )

    def log(self, svc, call):
        self.calls.append({
            "svc": svc, "data": dict(call.data), "t": time.monotonic(),
            "user": call.context.id == USER_CTX,
        })

    def where(self, svc, user=False):
        return [c for c in self.calls if c["svc"] == svc and c["user"] == user]

    def targets(self, svc):
        out = []
        for c in self.where(svc):
            out += as_list(c["data"].get("entity_id"))
        return out

    def register(self):
        async def select_option(call):
            self.log("select.select_option", call)
            if self.raise_writes > 0:
                self.raise_writes -= 1
                raise HomeAssistantError("Failed to send request: device did not respond")
            if self.drop_writes > 0:
                self.drop_writes -= 1
                return
            for eid in as_list(call.data.get("entity_id")):
                st = self.hass.states.get(eid)
                if eid in self.stuck or st is None or st.state == "unavailable":
                    continue
                self.set(eid, call.data["option"])
                if call.data["option"] in ("Enable", "Local and Z-Wave control disabled"):
                    for b in self.cycle:
                        self.set(b, "unavailable")
                        self.scheduled.append(asyncio.ensure_future(self._boot(b)))

        async def _noop(call):
            self.log(f"{call.domain}.{call.service}", call)

        def light(state, name=None):
            async def handler(call):
                self.log(name or f"light.turn_{state}", call)
                for eid in as_list(call.data.get("entity_id")):
                    st = self.hass.states.get(eid)
                    if eid not in self.deaf and st is not None and st.state != "unavailable":
                        self.set(eid, state)
            return handler

        async def press(call):
            self.log("button.press", call)
            if self.on_ping:
                self.on_ping()

        self.hass.services.async_register("select", "select_option", select_option)
        self.hass.services.async_register("light", "turn_on", light("on"))
        self.hass.services.async_register("light", "turn_off", light("off"))
        self.hass.services.async_register("light", "toggle", _noop)
        # homeassistant.* forwards to the light the way the real service does (same context).
        for svc, state in (("turn_on", "on"), ("turn_off", "off")):
            self.hass.services.async_register("homeassistant", svc, light(state, f"homeassistant.{svc}"))
        self.hass.services.async_register("homeassistant", "toggle", _noop)
        self.hass.services.async_register("button", "press", press)
        self.hass.services.async_register("persistent_notification", "create", _noop)
        self.hass.services.async_register("persistent_notification", "dismiss", _noop)
        self.hass.services.async_register("notify", "test_notify", _noop)

    async def _boot(self, bulb):
        await asyncio.sleep(self.boot_delay)
        self.set(bulb, self.boot.get(bulb, "on"))
        if bulb in self.boot_then:
            state, delay = self.boot_then[bulb]
            await asyncio.sleep(delay)
            self.set(bulb, state)

    async def user(self, svc, entity_id, state=None):
        """A deliberate light command from someone else (own context, recorded as user)."""
        domain, service = svc.split(".")
        await self.hass.services.async_call(domain, service, {"entity_id": entity_id}, blocking=True, context=core.Context(id=USER_CTX))


class Env:
    def __init__(self, hass, config_dir, world, scripts, unsubs, tasks, errors, run_actions):
        self.hass = hass
        self.world = world
        self._config_dir = config_dir
        self._scripts = scripts
        self._unsubs = unsubs
        self.tasks = tasks
        self.errors = errors
        self._run = run_actions

    def running(self):
        return [t for t in self.tasks if not t.done()]

    async def until(self, cond, timeout=6.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return True
            await asyncio.sleep(0.02)
        return cond()

    async def idle(self, timeout=8.0, settle=0.15, start_wait=1.0):
        """Wait until no run is alive, then a little longer for a late trigger.

        A run that has not started yet (the `for:` timer is still counting) is waited for
        up to start_wait seconds.
        """
        begin = time.monotonic()
        end = begin + timeout
        quiet_since = None
        while time.monotonic() < end:
            if self.running() or (not self.tasks and time.monotonic() - begin < start_wait):
                quiet_since = None
            elif quiet_since is None:
                quiet_since = time.monotonic()
            elif time.monotonic() - quiet_since >= settle:
                return True
            await asyncio.sleep(0.02)
        return False

    def manual(self):
        for run in self._run:
            task = self.hass.async_create_background_task(run({}, True), name="sbm-keeper-test")
            task.add_done_callback(self._note)
            self.tasks.append(task)

    def _note(self, task):
        if not task.cancelled() and task.exception() is not None:
            self.errors.append(task.exception())

    async def finish(self):
        for script in self._scripts:
            await script.async_stop()
        for task in self.tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        for unsub in self._unsubs:
            unsub()
        for task in self.world.scheduled:
            task.cancel()
        await self.hass.async_stop()
        self._config_dir.cleanup()


def initial_states(world, **over):
    w = world
    w.set(SW, "on")
    w.set(SEL, "Enable", {"options": VZW31_OPTS})
    w.set(NODE, "alive")
    w.set(PING, "2026-12-29T00:00:00+00:00")
    w.set(BULB, "on")
    w.set(BULB2, "on")
    w.set(GROUP, "on", {"entity_id": [BULB]})
    w.set(OTHER, "on")
    w.set(BUSY1, "off")
    w.set(BUSY2, "off")
    for eid, state in over.items():
        w.set(eid, *(state if isinstance(state, tuple) else (state,)))


async def start(text, extra=None, setup=None, remove=(), trig=True, out_age=0):
    """Attach the blueprint's triggers on a fresh bare core; return an Env.

    A template trigger only fires on a false -> true change, so a select that `setup` leaves out of SBM
    is put back first and flipped out after the triggers are attached (trig=False: it stays as set and
    the scenario starts the run itself, with a manual run or the start event). `out_age` backdates the
    select's last_changed when it is flipped out again (the reload trigger checks how long it has been out).
    """
    config_dir = tempfile.TemporaryDirectory(prefix="sbm-keeper-runtime-")
    hass = core.HomeAssistant(config_dir.name)
    core._hass.hass = hass
    hass.config.time_zone = "UTC"
    loader.async_setup(hass)
    await trigger_helper.async_setup(hass)
    world = World(hass)
    world.register()
    initial_states(world)
    if setup:
        setup(world)
    flip = None
    pre = hass.states.get(SEL)
    if trig and pre.state not in ("unavailable", "unknown"):
        opts = pre.attributes.get("options", [])
        sbm = "Enable" if "Enable" in opts else ("Local and Z-Wave control disabled" if "Local and Z-Wave control disabled" in opts else None)
        if sbm and pre.state != sbm:
            flip = (pre.state, dict(pre.attributes))
            world.set(SEL, sbm)
    inputs = {**BASE, **(extra or {})}
    for key in remove:
        inputs.pop(key, None)
    valid = expand(text, inputs)
    name = "test_smart_bulb_mode_keeper"
    await async_validate_actions_config(hass, valid["actions"])
    triggers = await async_validate_trigger_config(hass, valid["triggers"])
    conditions = await condition_helper.async_validate_conditions_config(hass, valid.get("conditions", []))
    cond_fn = await condition_helper.async_conditions_from_config(hass, conditions, logging.getLogger(__name__), name)
    trigger_vars = valid["trigger_variables"].async_render(hass, {}, limited=True) if "trigger_variables" in valid else {}
    script = Script(hass, valid["actions"], name, "automation", script_mode=valid["mode"], max_exceeded=valid["max_exceeded"])
    tasks, errors, unsubs = [], [], []

    async def run_actions(run_variables, skip_conditions=False):
        variables = valid["variables"].async_render(hass, {**trigger_vars, **run_variables})
        if skip_conditions or cond_fn(variables):
            await script.async_run(variables, core.Context())

    def note(task):
        if not task.cancelled() and task.exception() is not None:
            errors.append(task.exception())

    @core.callback
    def action(run_variables, context=None):
        task = hass.async_create_background_task(run_actions(run_variables), name="sbm-keeper-test")
        task.add_done_callback(note)
        tasks.append(task)

    unsub = await async_initialize_triggers(
        hass, triggers, action, "automation", name, lambda level, msg, **kw: None, variables=trigger_vars,
    )
    if unsub:
        unsubs.append(unsub)
    env = Env(hass, config_dir, world, [script], unsubs, tasks, errors, [run_actions])
    await hass.async_block_till_done()
    if flip:
        world.set(SEL, flip[0], flip[1], age=out_age)
    return env


def mutant(text, old, new, count):
    found = text.count(old)
    assert found == count, (found, count, old)
    return text.replace(old, new)


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    failures = []
    total = {"n": 0}

    def check(label, cond, detail=""):
        total["n"] += 1
        print(("PASS " if cond else "FAIL ") + label + (f"  {detail}" if not cond else ""))
        if not cond:
            failures.append(label)

    def keeper_lights(w):
        return w.targets("light.turn_on"), w.targets("light.turn_off")

    # ---- 1. T1 (select out of SBM for out_of_sbm_for_s) and the bulb restore -------------------
    async def t1(label, bulb_start, boot, expect_on, expect_off, extra=None, setup=None):
        def prep(w):
            w.set(BULB, bulb_start)
            w.boot[BULB] = boot
            if setup:
                setup(w)
        env = await start(text, extra, prep)
        env.world.set(SEL, "Disable")
        await asyncio.sleep(0.15)
        check(f"{label}: no write before the select has been out for out_of_sbm_for_s", env.world.where("select.select_option") == [])
        await env.until(lambda: env.world.where("select.select_option"), 3)
        ok = await env.idle(10)
        w = env.world
        on, off = keeper_lights(w)
        writes = w.where("select.select_option")
        check(f"{label}: one write of the SBM option", len(writes) == 1 and writes[0]["data"].get("option") == "Enable", str(writes))
        check(f"{label}: select reads Enable", w.hass.states.get(SEL).state == "Enable")
        check(f"{label}: bulb turned on {expect_on}, off {expect_off}", (on, off) == (expect_on, expect_off), f"{on} {off}")
        check(f"{label}: run finished, no errors, no failure notification",
              ok and env.errors == [] and w.where("persistent_notification.create") == [], f"{ok} {env.errors}")
        dismiss = w.where("persistent_notification.dismiss")
        check(f"{label}: success dismisses the per-switch notification",
              dismiss and dismiss[-1]["data"].get("notification_id") == NOTIFY_ID, str(dismiss))
        await env.finish()
        return w

    await t1("T1 bulb on, comes back off", "on", "off", [BULB], [])
    await t1("T1 bulb off, boots on", "off", "on", [], [BULB])
    await t1("T1 bulb unavailable at start counts off, boots on", "unavailable", "on", [], [BULB])
    await t1("T1 bulb on, comes back on: no light call", "on", "on", [], [])
    await t1("T1 bulb off, comes back off: no light call", "off", "off", [], [])
    await t1("T1 bulb unknown at start, comes back off: no light call", "unknown", "off", [], [])

    # T1 must not fire for unavailable/unknown, or when the select comes back before the timer ends.
    for bad in ("unavailable", "unknown"):
        env = await start(text)
        env.world.set(SEL, bad)
        await asyncio.sleep(0.7)
        check(f"T1 does not fire for a select reading {bad}", env.tasks == [] and env.world.calls == [], str(env.world.calls))
        await env.finish()
    env = await start(text)
    env.world.set(SEL, "Disable")
    await asyncio.sleep(0.15)
    env.world.set(SEL, "Enable")
    await asyncio.sleep(0.6)
    check("T1: select back in SBM inside the timer: no run, no calls", env.tasks == [] and env.world.calls == [], str(env.world.calls))
    await env.finish()

    # ZEN71 option; the select's own options decide the model.
    env = await start(text, setup=lambda w: (w.set(SEL, "Local and Z-Wave control enabled", {"options": ZEN71_OPTS}), w.boot.update({BULB: "on"})))
    await env.until(lambda: env.world.where("select.select_option"), 3)
    await env.idle(8)
    writes = env.world.where("select.select_option")
    check("ZEN71: out option -> writes 'Local and Z-Wave control disabled'",
          len(writes) == 1 and writes[0]["data"].get("option") == "Local and Z-Wave control disabled", str(writes))
    check("ZEN71: select reads the SBM option", env.world.hass.states.get(SEL).state == "Local and Z-Wave control disabled")
    await env.finish()
    env = await start(text, setup=lambda w: w.set(SEL, "Local control disabled", {"options": ZEN71_OPTS}))
    await env.until(lambda: env.world.where("select.select_option"), 3)
    await env.idle(8)
    check("ZEN71: any state other than the SBM option is fixed", len(env.world.where("select.select_option")) == 1)
    await env.finish()

    # Unsupported model: nothing written, notification, no light calls.
    env = await start(text, setup=lambda w: w.set(SEL, "Fast", {"options": ["Slow", "Fast"]}), trig=False)
    env.manual()
    await env.idle(5)
    w = env.world
    created = w.where("persistent_notification.create")
    check("unsupported model: no select write, no light call, no ping",
          w.where("select.select_option") == [] and w.targets("light.turn_on") == [] and w.targets("light.turn_off") == []
          and w.where("button.press") == [], str(w.calls))
    check("unsupported model: persistent notification mentions it, id per switch",
          len(created) == 1 and "unsupported" in created[0]["data"]["message"] and created[0]["data"]["notification_id"] == NOTIFY_ID, str(created))
    await env.finish()

    # ---- 2. T2 (node dead -> alive for 10 s), T3 (homeassistant start) ---------------------------
    # T1 off (huge timer) so only T2 can start the run. The unavailable -> alive case runs in parallel.
    async def t2_positive():
        env = await start(text, {"out_of_sbm_for_s": 3600}, lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead"), w.set(BULB, "on"), w.boot.update({BULB: "off"})))
        await asyncio.sleep(0.3)
        env.world.set(NODE, "alive")
        await asyncio.sleep(3)
        mid = list(env.world.where("select.select_option"))
        await env.until(lambda: env.world.where("select.select_option"), 12)
        t_write = time.monotonic()
        await env.idle(8)
        return env, mid, t_write

    async def t2_negative():
        env = await start(text, {"out_of_sbm_for_s": 3600}, lambda w: (w.set(SEL, "Disable"), w.set(NODE, "unavailable")))
        await asyncio.sleep(0.3)
        env.world.set(NODE, "alive")
        await asyncio.sleep(11.5)
        return env

    t0 = time.monotonic()
    (env, mid, t_write), env_neg = await asyncio.gather(t2_positive(), t2_negative())
    w = env.world
    check("T2: no write before the node has been alive for 10 s", mid == [])
    check("T2: write about 10 s after the node came back (10-11.5 s from start)", 10.0 <= (t_write - t0) <= 11.8, f"{t_write - t0:.2f}")
    check("T2: select back in SBM, bulb restored (on)", w.hass.states.get(SEL).state == "Enable" and w.targets("light.turn_on") == [BULB], str(w.calls))
    check("T2: no pings when the node was already alive", w.where("button.press") == [])
    check("T2 negative: unavailable -> alive does not start a run", env_neg.tasks == [] and env_neg.world.calls == [], str(env_neg.world.calls))
    await env.finish()
    await env_neg.finish()

    # T3: HA start waits start_delay_s, then checks; already in SBM at the end of the delay: nothing.
    env = await start(text, {"out_of_sbm_for_s": 3600}, lambda w: (w.set(SEL, "Disable"), w.boot.update({BULB: "off"})))
    env.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await asyncio.sleep(0.15)
    check("T3: no write during the start delay", env.world.where("select.select_option") == [])
    await env.until(lambda: env.world.where("select.select_option"), 3)
    await env.idle(8)
    check("T3: writes after the delay and restores the bulb", env.world.hass.states.get(SEL).state == "Enable" and env.world.targets("light.turn_on") == [BULB], str(env.world.calls))
    await env.finish()
    env = await start(text, {"out_of_sbm_for_s": 3600}, lambda w: w.set(SEL, "Disable"))
    env.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await asyncio.sleep(0.1)
    env.world.set(SEL, "Enable")  # restart hooks finished the job during the delay
    await env.idle(5)
    check("T3: select back in SBM during the delay: no write, no light call",
          env.world.where("select.select_option") == [] and env.world.targets("light.turn_on") == [], str(env.world.calls))
    await env.finish()
    env = await start(text, {"out_of_sbm_for_s": 3600})
    env.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await env.idle(5)
    check("T3: already in SBM at start: no select write, no light call", env.world.where("select.select_option") == [] and env.world.targets("light.turn_off") == [], str(env.world.calls))
    await env.finish()

    # ---- 3. Already in SBM -> no-op (manual run) ----------------------------------------------
    env = await start(text)
    env.manual()
    await env.idle(5)
    w = env.world
    dismiss = w.where("persistent_notification.dismiss")
    check("already in SBM: no write, no light call, no ping, no failure notification",
          w.where("select.select_option") == [] and w.targets("light.turn_on") + w.targets("light.turn_off") == []
          and w.where("button.press") == [] and w.where("persistent_notification.create") == [], str(w.calls))
    check("already in SBM: still dismisses the old notification", len(dismiss) == 1 and dismiss[0]["data"]["notification_id"] == NOTIFY_ID, str(dismiss))
    check("already in SBM: manual run has no errors", env.errors == [], str(env.errors))
    await env.finish()

    # ---- 4. Busy entities --------------------------------------------------------------------
    # Busy at the start: no write while on; after it goes off, settle, then write.
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on"), w.boot.update({BULB: "off"})))
    await asyncio.sleep(1.0)
    w = env.world
    check("busy on: no write while a restart script runs", w.where("select.select_option") == [], str(w.calls))
    t_off = time.monotonic()
    w.set(BUSY1, "off")
    await env.until(lambda: w.where("select.select_option"), 3)
    gap = w.where("select.select_option")[0]["t"] - t_off if w.where("select.select_option") else 99
    check("busy off: write only after the settle time", 0.18 <= gap <= 0.9, f"{gap:.2f}")
    await env.idle(8)
    check("busy: select ends in SBM, no failure notification", w.hass.states.get(SEL).state == "Enable" and w.where("persistent_notification.create") == [])
    await env.finish()

    # A second busy entity alone also blocks.
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), w.set(BUSY2, "on")))
    await asyncio.sleep(0.9)
    check("busy: the second busy entity alone also blocks the write", env.world.where("select.select_option") == [])
    await env.finish()

    # Busy never clears: the run stops quietly at the timeout.
    env = await start(text, {"busy_wait_timeout_s": 0.6}, lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on")))
    ok = await env.idle(8)
    w = env.world
    check("busy timeout: run ends, no write, no notification, no light call",
          ok and w.calls == [] and env.errors == [], f"{ok} {w.calls} {env.errors}")
    await env.finish()

    # A ping brings the node back, a restart script starts right after it, and the select goes
    # unavailable during that wait and stays: the loop never writes, the message says so.
    def late_busy(w):
        w.set(SEL, "Disable")
        w.set(NODE, "dead")

        def ping():
            w.set(NODE, "alive")
            w.set(BUSY1, "on")
        w.on_ping = ping
    env = await start(text, {"write_attempts": 2, "write_retry_s": 0.1}, late_busy)
    await asyncio.sleep(0.8)
    env.world.set(SEL, "unavailable")
    env.world.set(BUSY1, "off")
    await env.idle(8)
    w = env.world
    created = w.where("persistent_notification.create")
    msg = " ".join(created[0]["data"]["message"].split()) if created else ""
    check("select unavailable in the write loop: no write, message says nothing was written",
          w.where("select.select_option") == [] and len(created) == 1 and "stayed unavailable for 2 checks and nothing was written" in msg and "write attempts" not in msg, f"{msg} {w.calls}")
    await env.finish()

    # The restart script puts the switch back itself while we wait: the keeper does not write.
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on")))
    await asyncio.sleep(0.6)
    env.world.set(SEL, "Enable")
    env.world.set(BUSY1, "off")
    await env.idle(8)
    w = env.world
    check("busy: select back in SBM after the wait -> no write, no light call, notification dismissed",
          w.where("select.select_option") == [] and w.targets("light.turn_on") + w.targets("light.turn_off") == []
          and len(w.where("persistent_notification.dismiss")) == 1, str(w.calls))
    await env.finish()

    # Busy checked right before every write: first write is lost, a script starts during the retry delay.
    def lost_first(w):
        w.set(SEL, "Disable")
        w.drop_writes = 1
        w.boot.update({BULB: "off"})
    env = await start(text, {"write_retry_s": 0.5}, lost_first)
    await env.until(lambda: len(env.world.where("select.select_option")) >= 1, 3)
    env.world.set(BUSY2, "on")
    await asyncio.sleep(1.3)
    w = env.world
    check("busy before every write: second write waits while the script runs", len(w.where("select.select_option")) == 1, str(w.calls))
    env.world.set(BUSY2, "off")
    await env.idle(8)
    check("busy before every write: second write goes out after the script ends", len(w.where("select.select_option")) == 2 and w.hass.states.get(SEL).state == "Enable", str(w.calls))
    await env.finish()

    # No busy entities configured: no busy handling at all.
    env = await start(text, {"busy_entities": []}, lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on")))
    await env.idle(8)
    check("empty busy_entities: ignores a running script and writes", env.world.hass.states.get(SEL).state == "Enable")
    await env.finish()

    # ---- 5. Reachability, ping, dead node -----------------------------------------------------
    # Dead after the pings: no write, notification, ping attempts as configured, notify action called.
    env = await start(text, {"notify_service": "notify.test_notify"}, lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")))
    await env.idle(10)
    w = env.world
    created = w.where("persistent_notification.create")
    check("dead after pings: ping pressed ping_attempts times", len(w.where("button.press")) == 2, str(len(w.where("button.press"))))
    check("dead after pings: no select write, no light call", w.where("select.select_option") == [] and w.targets("light.turn_on") + w.targets("light.turn_off") == [], str(w.calls))
    check("dead after pings: persistent notification and the notify action", len(created) == 1 and len(w.where("notify.test_notify")) == 1, str(w.calls))
    check("dead after pings: no errors", env.errors == [], str(env.errors))
    await env.finish()
    # Empty notify_service: persistent only.
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")))
    await env.idle(10)
    check("empty notify_service: no notify action called", env.world.where("notify.test_notify") == [] and len(env.world.where("persistent_notification.create")) == 1)
    await env.finish()

    # A ping that brings the node back: write goes ahead.
    def revive(w):
        w.set(SEL, "Disable")
        w.set(NODE, "dead")
        w.boot.update({BULB: "off"})
        w.on_ping = lambda: w.set(NODE, "alive")
    env = await start(text, setup=revive)
    await env.idle(10)
    w = env.world
    check("ping revives the node: one ping, then the write", len(w.where("button.press")) == 1 and len(w.where("select.select_option")) == 1, str(w.calls))
    check("ping revives the node: select in SBM, bulb restored", w.hass.states.get(SEL).state == "Enable" and w.targets("light.turn_on") == [BULB])
    await env.finish()

    # Switch unavailable with a ping that brings it back.
    def back_up(w):
        w.set(SEL, "unavailable")
        w.set(SW, "unavailable")

        def ping():
            w.set(SW, "on")
            w.set(SEL, "Disable", {"options": VZW31_OPTS})
        w.on_ping = ping
    env = await start(text, setup=back_up, trig=False)
    env.manual()
    await env.idle(10)
    check("switch unavailable, ping brings it back as out of SBM: written", env.world.hass.states.get(SEL).state == "Enable" and len(env.world.where("select.select_option")) == 1, str(env.world.calls))
    await env.finish()

    # No node status and no ping: node counts as not dead; entities available -> write.
    env = await start(text, remove=("node_status", "ping_button"), setup=lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")))
    await env.idle(8)
    w = env.world
    check("no node status, no ping: node ignored, writes", w.where("button.press") == [] and w.hass.states.get(SEL).state == "Enable" and env.errors == [], f"{w.calls} {env.errors}")
    await env.finish()
    # ...but a switch that is unavailable still blocks the write and notifies.
    env = await start(text, remove=("node_status", "ping_button"), setup=lambda w: (w.set(SEL, "Disable"), w.set(SW, "unavailable")))
    await env.idle(8)
    w = env.world
    check("no node status, no ping, switch unavailable: no write, notification",
          w.where("select.select_option") == [] and len(w.where("persistent_notification.create")) == 1 and env.errors == [], f"{w.calls} {env.errors}")
    await env.finish()
    # Select unavailable (no ping): nothing to read the model from -> still no write.
    env = await start(text, remove=("ping_button",), setup=lambda w: w.set(SEL, "unavailable"), trig=False)
    env.manual()
    await env.idle(8)
    check("select unavailable, no ping: no write, notification, no error",
          env.world.where("select.select_option") == [] and len(env.world.where("persistent_notification.create")) == 1 and env.errors == [], f"{env.world.calls} {env.errors}")
    await env.finish()
    # Node dead but no ping button: no ping, no write.
    env = await start(text, remove=("ping_button",), setup=lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")))
    await env.idle(8)
    check("node dead, no ping button: no write, notification", env.world.where("select.select_option") == [] and len(env.world.where("persistent_notification.create")) == 1)
    await env.finish()
    # ping_attempts 0 turns the ping off.
    env = await start(text, {"ping_attempts": 0}, lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")))
    await env.idle(8)
    check("ping_attempts 0: no ping, no write, notification", env.world.where("button.press") == [] and env.world.where("select.select_option") == [] and len(env.world.where("persistent_notification.create")) == 1)
    await env.finish()

    # ---- 6. Write retry ---------------------------------------------------------------------
    def retry_setup(w):
        w.set(SEL, "Disable")
        w.drop_writes = 1
        w.boot.update({BULB: "off"})
    env = await start(text, setup=retry_setup)
    await env.idle(10)
    w = env.world
    check("write retry: first write lost, second lands", len(w.where("select.select_option")) == 2 and w.hass.states.get(SEL).state == "Enable", str(len(w.where("select.select_option"))))
    check("write retry: then the bulb is restored, no notification", w.targets("light.turn_on") == [BULB] and w.where("persistent_notification.create") == [])
    await env.finish()
    # A write that raises (no ack) is retried too.
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), setattr(w, "raise_writes", 1)))
    await env.idle(10)
    check("write that raises: retried, lands, no run error", len(env.world.where("select.select_option")) == 2 and env.world.hass.states.get(SEL).state == "Enable" and env.errors == [], f"{len(env.world.where('select.select_option'))} {env.errors}")
    await env.finish()
    # All attempts fail: exactly write_attempts writes, notification, no light call.
    env = await start(text, {"write_attempts": 3, "notify_service": "notify.test_notify"}, lambda w: (w.set(SEL, "Disable"), w.stuck.add(SEL)))
    await env.idle(10)
    w = env.world
    created = w.where("persistent_notification.create")
    check("all writes fail: write_attempts writes, notification names the select state, no bulb call",
          len(w.where("select.select_option")) == 3 and len(created) == 1 and "Disable" in created[0]["data"]["message"]
          and w.targets("light.turn_on") + w.targets("light.turn_off") == [] and env.errors == [], f"{len(w.where('select.select_option'))} {created} {env.errors}")
    check("all writes fail: notify action called once", len(w.where("notify.test_notify")) == 1)
    check("all writes fail: message says write attempts", "after 3 write attempts" in created[0]["data"]["message"] and "nothing was written" not in created[0]["data"]["message"], created[0]["data"]["message"])
    await env.finish()
    env = await start(text, {"write_attempts": 1}, lambda w: (w.set(SEL, "Disable"), w.stuck.add(SEL)))
    await env.idle(10)
    check("write_attempts 1: a single write", len(env.world.where("select.select_option")) == 1)
    await env.finish()

    # ---- 7. Bulb handling ---------------------------------------------------------------------
    # Bulb never comes back within bulb_wait_s: reported, no light call to it.
    env = await start(text, {"bulb_wait_s": 0.6}, lambda w: (w.set(SEL, "Disable"), w.boot.update({BULB: "unavailable"})))
    await env.idle(10)
    w = env.world
    created = w.where("persistent_notification.create")
    check("bulb unavailable past bulb_wait_s: reported, no light call", len(created) == 1 and BULB in created[0]["data"]["message"] and w.targets("light.turn_on") + w.targets("light.turn_off") == [] and env.errors == [], f"{created} {env.errors}")
    check("bulb unavailable: select still ended in SBM", w.hass.states.get(SEL).state == "Enable")
    await env.finish()
    # Deaf bulb: one command, one retry, then reported.
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), w.boot.update({BULB: "off"}), w.deaf.add(BULB)))
    await env.idle(10)
    w = env.world
    created = w.where("persistent_notification.create")
    check("bulb ignores commands: one retry only, then reported",
          w.targets("light.turn_on") == [BULB, BULB] and len(created) == 1 and BULB in created[0]["data"]["message"] and "wanted on" in created[0]["data"]["message"], f"{w.targets('light.turn_on')} {created}")
    await env.finish()
    # No bulbs listed: SBM only.
    env = await start(text, {"bulbs": [], "bulb_groups": []}, lambda w: w.set(SEL, "Disable"))
    await env.idle(8)
    w = env.world
    check("no bulbs: SBM restored, no light call, notification dismissed", w.hass.states.get(SEL).state == "Enable" and w.targets("light.turn_on") + w.targets("light.turn_off") == [] and len(w.where("persistent_notification.dismiss")) == 1)
    await env.finish()
    # Two bulbs: each goes back to its own state.
    env = await start(text, {"bulbs": [BULB, BULB2]}, lambda w: (w.set(SEL, "Disable"), w.set(BULB, "on"), w.set(BULB2, "off"), w.cycle.__iadd__([BULB2]), w.boot.update({BULB: "off", BULB2: "on"})))
    await env.idle(10)
    on, off = keeper_lights(env.world)
    check("two bulbs: on one turned on, off one turned off", on == [BULB] and off == [BULB2], f"{on} {off}")
    await env.finish()

    # Deliberate light command while waiting for the bulb: that bulb is left alone.
    async def deliberate(label, svc, target, expect_left_alone, extra=None, start_state="on", boot="off", other_bulb=False):
        # The bulb comes back in the opposite state, so a keeper that did not hear the call would act on it.
        def prep(w):
            w.set(SEL, "Disable")
            w.set(BULB, start_state)
            w.boot.update({BULB: boot, BULB2: "on"})
            w.boot_delay = 1.0
            if other_bulb:
                w.set(BULB2, "off")
                w.cycle.append(BULB2)
        env = await start(text, {"bulb_wait_s": 3, **(extra or {})}, prep)
        w = env.world
        await env.until(lambda: w.where("select.select_option"), 3)
        await asyncio.sleep(0.4)  # the bulb is unavailable now
        await w.user(svc, target)
        await env.idle(10)
        on, off = keeper_lights(w)
        if expect_left_alone:
            check(f"deliberate {label}: bulb left alone (no keeper light call to it)", BULB not in on + off, f"{on} {off}")
        else:
            check(f"deliberate {label}: bulb still restored", BULB in on + off, f"{on} {off}")
        check(f"deliberate {label}: no errors", env.errors == [], str(env.errors))
        await env.finish()
        return w

    await deliberate("turn_off, string entity_id", "light.turn_off", BULB, True)
    await deliberate("turn_on, list entity_id", "light.turn_on", [OTHER, BULB], True, start_state="off", boot="on")
    await deliberate("turn_off on a listed group", "light.turn_off", GROUP, True)
    await deliberate("unlisted group (bulb_groups empty)", "light.turn_off", GROUP, False, {"bulb_groups": []})
    await deliberate("command to an unrelated light", "light.turn_off", OTHER, False)
    w = await deliberate("deliberate call for one of two bulbs", "light.turn_off", BULB, True, {"bulbs": [BULB, BULB2]}, other_bulb=True)
    check("deliberate call for one of two bulbs: the other bulb is still restored (turned off)", w.targets("light.turn_off").count(BULB2) >= 1 and BULB2 not in w.targets("light.turn_on"), str(w.calls))
    # toggle is deliberate too (it is heard; toggle service is a recorder only).
    await deliberate("toggle", "light.toggle", BULB, True)

    # Homeassistant.* calls count as deliberate too (same as light.*).
    await deliberate("homeassistant.turn_off, string entity_id", "homeassistant.turn_off", BULB, True)
    await deliberate("homeassistant.turn_on, list entity_id", "homeassistant.turn_on", [OTHER, BULB], True, start_state="off", boot="on")
    await deliberate("homeassistant.turn_off on a listed group", "homeassistant.turn_off", GROUP, True)
    await deliberate("homeassistant.turn_off to an unrelated light", "homeassistant.turn_off", OTHER, False)
    await deliberate("homeassistant.toggle", "homeassistant.toggle", BULB, True)

    # ---- 7b. Bulb boot grace --------------------------------------------------------------------
    # The bulb comes back reporting its old (stale) state, then reboots into its power-on state.
    async def stale(src, grace, user_call=None, start_state="off", boot="off", then=("on", 0.4)):
        def prep(w):
            w.set(SEL, "Disable")
            w.set(BULB, start_state)
            w.boot.update({BULB: boot})
            w.boot_then.update({BULB: then})
        env = await start(src, {"bulb_boot_grace_s": grace}, prep)
        w = env.world
        await env.until(lambda: w.where("select.select_option"), 3)
        t_write = w.where("select.select_option")[0]["t"] if w.where("select.select_option") else time.monotonic()
        if user_call:
            await env.until(lambda: w.hass.states.get(BULB).state == "unavailable", 2)
            await env.until(lambda: w.hass.states.get(BULB).state != "unavailable", 2)
            await asyncio.sleep(0.2)
            await w.user(*user_call)
        ok = await env.idle(10)
        await asyncio.sleep(0.7)  # let a late reboot of the fake bulb finish
        out = {"on": w.targets("light.turn_on"), "off": w.targets("light.turn_off"), "state": w.hass.states.get(BULB).state,
               "late": [c["t"] - t_write for c in w.where("light.turn_off") + w.where("light.turn_on")],
               "notified": w.where("persistent_notification.create"), "ok": ok, "errors": env.errors}
        await env.finish()
        return out

    r = await stale(text, 1.2)
    check("grace: stale off, then reboots on, snapshot off -> turned off after the grace",
          r["off"] == [BULB] and r["on"] == [] and r["state"] == "off" and r["notified"] == [] and r["errors"] == [], str(r))
    check("grace: the bulb is compared only after bulb_boot_grace_s (first call >= 1.3 s after the write)", r["late"] and min(r["late"]) >= 1.3, str(r["late"]))
    r = await stale(text, 0)
    check("grace 0: compares at once, so the later reboot to on is not caught (documents the input)", r["off"] == [] and r["state"] == "on", str(r))
    r = await stale(text, 1.2, start_state="on", boot="on", then=("on", 0.1), user_call=("light.turn_off", BULB))
    check("grace: deliberate light.turn_off during the grace -> bulb left alone", r["on"] == [] and r["off"] == [] and r["state"] == "off" and r["errors"] == [], str(r))
    r = await stale(text, 1.2, start_state="on", boot="on", then=("on", 0.1), user_call=("homeassistant.turn_off", BULB))
    check("grace: deliberate homeassistant.turn_off during the grace -> bulb left alone", r["on"] == [] and r["off"] == [] and r["state"] == "off", str(r))
    r = await stale(text, 1.2, start_state="on", boot="on", then=("on", 0.1), user_call=("light.turn_off", OTHER))
    check("grace: a call to an unrelated light during the grace is not deliberate (bulb still restored)", r["on"] == [BULB] or r["state"] == "on", str(r))

    # The bulb phase stays bounded by bulb_wait_s + bulb_boot_grace_s + the check waits (bulb never returns).
    env = await start(text, {"bulb_wait_s": 0.6, "bulb_boot_grace_s": 0.5}, lambda w: (w.set(SEL, "Disable"), w.boot.update({BULB: "unavailable"})))
    await env.until(lambda: env.world.where("select.select_option"), 3)
    t_write = env.world.where("select.select_option")[0]["t"]
    await env.idle(10)
    t_end = time.monotonic()
    created = env.world.where("persistent_notification.create")
    check("grace: total bulb phase bounded by bulb_wait_s + grace + check wait (1.7 s + slack)", (t_end - t_write) <= 3.0 and len(created) == 1 and env.errors == [], f"{t_end - t_write:.2f} {created} {env.errors}")
    await env.finish()

    # ---- 7c. automation_reloaded trigger -------------------------------------------------------
    def out_setup(w):
        w.set(SEL, "Disable")
        w.boot.update({BULB: "off"})
    env = await start(text, {"out_of_sbm_for_s": 3600}, out_setup, out_age=4000)
    await asyncio.sleep(0.4)
    check("reload: nothing happens before the event (out-of-SBM timer is long)", env.world.calls == [], str(env.world.calls))
    env.hass.bus.async_fire("automation_reloaded")
    await env.until(lambda: env.world.where("select.select_option"), 3)
    await env.idle(8)
    w = env.world
    check("reload while out of SBM: written, select reads Enable, bulb restored, no notification, no errors",
          len(w.where("select.select_option")) == 1 and w.hass.states.get(SEL).state == "Enable" and w.targets("light.turn_on") == [BULB]
          and w.where("persistent_notification.create") == [] and env.errors == [], str(w.calls))
    await env.finish()

    env = await start(text, {"out_of_sbm_for_s": 3600}, lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on")), out_age=4000)
    env.hass.bus.async_fire("automation_reloaded")
    await asyncio.sleep(0.9)
    check("reload while busy: waits, no write", env.world.where("select.select_option") == [], str(env.world.calls))
    t_off = time.monotonic()
    env.world.set(BUSY1, "off")
    await env.until(lambda: env.world.where("select.select_option"), 3)
    gap = env.world.where("select.select_option")[0]["t"] - t_off if env.world.where("select.select_option") else 99
    check("reload while busy: writes only after the settle time", 0.18 <= gap <= 0.9, f"{gap:.2f}")
    await env.idle(8)
    check("reload while busy: ends in SBM", env.world.hass.states.get(SEL).state == "Enable")
    await env.finish()

    env = await start(text, {"out_of_sbm_for_s": 3600})
    env.hass.bus.async_fire("automation_reloaded")
    await env.idle(5)
    w = env.world
    dismiss = w.where("persistent_notification.dismiss")
    check("reload while already in SBM: no write, no light call, no failure notification, dismisses the old one",
          w.where("select.select_option") == [] and w.targets("light.turn_on") + w.targets("light.turn_off") == []
          and w.where("persistent_notification.create") == [] and len(dismiss) == 1 and env.errors == [], str(w.calls))
    await env.finish()

    env = await start(text, {"out_of_sbm_for_s": 3600}, lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")), out_age=4000)
    env.hass.bus.async_fire("automation_reloaded")
    await env.idle(10)
    check("reload with a dead node: pinged, no write, notification (same gates as the other triggers)",
          len(env.world.where("button.press")) == 2 and env.world.where("select.select_option") == []
          and len(env.world.where("persistent_notification.create")) == 1)
    await env.finish()

    # A reload does not push the optional notify action (the persistent notification is replaced, not stacked);
    # the same failure from a manual run does push it.
    env = await start(text, {"out_of_sbm_for_s": 3600, "notify_service": "notify.test_notify"},
                      lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")), out_age=4000)
    env.hass.bus.async_fire("automation_reloaded")
    await env.idle(10)
    check("reload with a dead node: persistent notification yes, notify push no",
          len(env.world.where("persistent_notification.create")) == 1 and env.world.where("notify.test_notify") == [], str(env.world.calls))
    await env.finish()
    env = await start(text, {"out_of_sbm_for_s": 3600, "notify_service": "notify.test_notify"},
                      lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")), out_age=4000, trig=False)
    env.manual()
    await env.idle(10)
    check("manual run with a dead node: notify push is sent (only a reload skips it)",
          len(env.world.where("persistent_notification.create")) == 1 and len(env.world.where("notify.test_notify")) == 1, str(env.world.calls))
    await env.finish()

    # The reload honours the out_of_sbm_for_s rule: a select that left SBM only just now is not written until
    # it has been out that long (the template trigger will not fire for a state that was already true).
    t_before = time.monotonic()
    env = await start(text, {"out_of_sbm_for_s": 1.5}, out_setup, trig=False)
    env.hass.bus.async_fire("automation_reloaded")
    await asyncio.sleep(0.9)
    check("reload 0.9 s after the select left SBM (rule 1.5 s): no write yet", env.world.where("select.select_option") == [], str(env.world.calls))
    await env.until(lambda: env.world.where("select.select_option"), 3)
    gap = env.world.where("select.select_option")[0]["t"] - t_before if env.world.where("select.select_option") else 0
    await env.idle(8)
    w = env.world
    check("reload honours the rule: written once the select has been out for 1.5 s", gap >= 1.5, f"{gap:.2f}")
    check("reload honours the rule: select reads Enable, bulb restored, no notification, no errors",
          len(w.where("select.select_option")) == 1 and w.hass.states.get(SEL).state == "Enable" and w.targets("light.turn_on") == [BULB]
          and w.targets("light.turn_off") == [] and w.where("persistent_notification.create") == [] and env.errors == [], str(w.calls))
    await env.finish()

    # Back in SBM during that wait: the run stops quietly (no write, no light call, no notification).
    env = await start(text, {"out_of_sbm_for_s": 1.5}, out_setup, trig=False)
    env.hass.bus.async_fire("automation_reloaded")
    await asyncio.sleep(0.4)
    env.world.set(SEL, "Enable")
    await env.idle(8)
    w = env.world
    check("reload, select back in SBM during the 2-minute wait: no write, no light call, no notification",
          w.calls == [] and env.errors == [], str(w.calls))
    await env.finish()

    # ---- 7d. The bulb snapshot is taken at the first write, not before the busy gate ---------------
    # A restart script turns busy on after the first busy gate (during the ping wait); the run waits at the
    # per-write gate. What happens to the switch and the bulb while it waits must decide what is restored.
    def late_busy(w):
        w.set(SEL, "Disable")
        w.set(NODE, "dead")
        w.set(BULB, "on")

        def ping():
            w.set(NODE, "alive")
            w.set(BUSY1, "on")
        w.on_ping = ping

    async def late_busy_run(src, back_in_sbm):
        env = await start(src, {"ping_retry_delay_s": 0.5}, late_busy)
        w = env.world
        await env.until(lambda: w.where("button.press"), 3)
        await asyncio.sleep(0.9)  # past the ping block: the run is waiting at the per-write busy gate
        w.set(BULB, "off")  # someone turns the bulb off during the wait
        if back_in_sbm:
            w.set(SEL, "Enable")  # the restart script put the switch back itself
        w.set(BUSY1, "off")
        ok = await env.idle(10)
        out = {"writes": w.where("select.select_option"), "on": w.targets("light.turn_on"), "off": w.targets("light.turn_off"),
               "dismiss": w.where("persistent_notification.dismiss"), "create": w.where("persistent_notification.create"),
               "ok": ok, "errors": env.errors, "calls": w.calls}
        await env.finish()
        return out

    r = await late_busy_run(text, True)
    check("busy after step 1, select back in SBM during the wait: zero select writes, zero light calls",
          r["writes"] == [] and r["on"] == [] and r["off"] == [] and r["create"] == [] and r["ok"] and r["errors"] == [], str(r["calls"]))
    check("busy after step 1, select back in SBM during the wait: old notification dismissed", len(r["dismiss"]) >= 1, str(r["dismiss"]))
    r = await late_busy_run(text, False)
    check("bulb changes during the busy wait, then a write: the bulb is recorded after the wait (off), so it is turned off again",
          len(r["writes"]) == 1 and r["off"] == [BULB] and r["on"] == [] and r["create"] == [] and r["errors"] == [], str(r["calls"]))

    # ---- 8. mode single and trigger loss ---------------------------------------------------------
    env = await start(text, setup=lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on"), w.boot.update({BULB: "off"})), trig=False)
    env.manual()
    await asyncio.sleep(0.2)
    env.manual()  # a second run while the first waits on the busy gate is dropped silently
    await asyncio.sleep(0.3)
    env.world.set(BUSY1, "off")
    await env.idle(10)
    check("mode single: a second run during the first is dropped (one write, no errors)", len(env.world.where("select.select_option")) == 1 and env.errors == [], f"{len(env.world.where('select.select_option'))} {env.errors}")
    await env.finish()

    # Per-switch notification id: it comes from the switch entity.
    env = await start(text, {"switch_entity": "light.example_other_switch"}, lambda w: (w.set(SEL, "Disable"), w.stuck.add(SEL)))
    await env.idle(10)
    created = env.world.where("persistent_notification.create")
    check("notification id is per switch", len(created) == 1 and created[0]["data"]["notification_id"] == "smart_bulb_mode_keeper_light_example_other_switch", str(created))
    await env.finish()

    # ---- 9. Mutants: removing a check must break the matching scenario ------------------------
    async def busy_scenario(src):
        env = await start(src, setup=lambda w: (w.set(SEL, "Disable"), w.set(BUSY1, "on")))
        await asyncio.sleep(0.9)
        writes = env.world.where("select.select_option")
        await env.finish()
        return writes

    base = await busy_scenario(text)
    check("mutant baseline: busy blocks the write", base == [])
    gate_if = "value_template: \"{{ busy_list | select('is_state', 'on') | list | length > 0 }}\"\n        then:\n          - variables:\n              busy_deadline"
    broken = mutant(text, gate_if, "value_template: \"{{ false }}\"\n        then:\n          - variables:\n              busy_deadline", 1)
    mutated = await busy_scenario(broken)
    check("mutant without the busy gate writes while a restart script runs", mutated != [], "mutant was not caught")

    async def dead_scenario(src):
        env = await start(src, setup=lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")))
        await env.idle(10)
        writes = env.world.where("select.select_option")
        await env.finish()
        return writes

    broken = mutant(text, '"{{ node_dead or ents_down }}"', '"{{ false }}"', 1)
    check("mutant without the dead-node stop writes to a dead node", await dead_scenario(broken) != [], "mutant was not caught")

    async def deliberate_scenario(src, svc="light.turn_off"):
        def prep(w):
            w.set(SEL, "Disable")
            w.set(BULB, "on")
            w.boot.update({BULB: "off"})
            w.boot_delay = 1.0
        env = await start(src, {"bulb_wait_s": 3}, prep)
        await env.until(lambda: env.world.where("select.select_option"), 3)
        await asyncio.sleep(0.4)
        await env.world.user(svc, BULB)
        await env.idle(10)
        on, off = keeper_lights(env.world)
        await env.finish()
        return on, off

    check("mutant baseline: deliberate turn_off leaves the bulb alone", await deliberate_scenario(text) == ([], []))
    broken = mutant(text, "{% set ns.found = ns.found + (bulb_list | select('in', named.ids) | list) %}", "{% set ns.found = ns.found %}", 1)
    on, off = await deliberate_scenario(broken)
    check("mutant without the deliberate-call match turns the bulb on again", on == [BULB], f"{on} {off}")

    async def reload_scenario(src):
        env = await start(src, {"out_of_sbm_for_s": 3600}, out_setup, out_age=4000)
        env.hass.bus.async_fire("automation_reloaded")
        await asyncio.sleep(1.0)
        writes = env.world.where("select.select_option")
        await env.finish()
        return writes

    check("mutant baseline: a reload fixes a switch that is out of SBM", await reload_scenario(text) != [])
    broken = mutant(text, "event_type: automation_reloaded", "event_type: automation_reloaded_x", 1)
    check("mutant without the reload trigger does nothing at a reload", await reload_scenario(broken) == [], "mutant was not caught")

    broken = mutant(text, "domain: homeassistant\n", "domain: homeassistant_x\n", 3)
    on, off = await deliberate_scenario(broken, "homeassistant.turn_off")
    check("mutant without the homeassistant triggers turns the bulb on again after homeassistant.turn_off", on == [BULB], f"{on} {off}")
    check("mutant baseline: deliberate homeassistant.turn_off leaves the bulb alone", await deliberate_scenario(text, "homeassistant.turn_off") == ([], []))

    broken = mutant(text, "listen_until: \"{{ now().timestamp() + (cfg_grace_s | float(0)) }}\"", "listen_until: \"{{ now().timestamp() }}\"", 1)
    r = await stale(broken, 1.2)
    check("mutant without the boot grace misses the stale-off bulb that reboots on", r["off"] == [] and r["state"] == "on", str(r))

    broken = mutant(text, "      sequence: *listen_step", "      sequence:\n        - delay:\n            seconds: 0.1", 1)
    r = await stale(broken, 1.2, start_state="on", boot="on", then=("on", 0.1), user_call=("light.turn_off", BULB))
    check("mutant whose grace does not listen turns the bulb on again after a deliberate call", r["on"] == [BULB], str(r))

    early = mutant(text, "      wrote: false\n      bulb_snap: []\n", """      wrote: false
      bulb_snap: >-
        {% set ns = namespace(items=[]) %}
        {% for b in bulb_list %}
          {% set ns.items = ns.items + [dict(entity=b, was_on=is_state(b, 'on'))] %}
        {% endfor %}
        {{ (ns.items | to_json) | from_json }}
""", 1)
    broken = mutant(early, '"{{ not wrote }}"', '"{{ false }}"', 1)
    r = await late_busy_run(broken, False)
    check("mutant with the snapshot before the busy gate misses the change made during the wait", r["off"] == [], str(r["calls"]))
    broken = mutant(early, '"{{ not wrote and states(cfg_select) == sbm_option }}"', '"{{ false }}"', 1)
    r = await late_busy_run(broken, True)
    check("mutant with the early snapshot and no no-write stop (the old behaviour) runs the bulb phase although nothing was written", r["on"] != [] or r["off"] != [], str(r["calls"]))

    async def reload_rule_scenario(src):
        env = await start(src, {"out_of_sbm_for_s": 1.5}, out_setup, trig=False)
        env.hass.bus.async_fire("automation_reloaded")
        await asyncio.sleep(0.9)
        writes = env.world.where("select.select_option")
        await env.finish()
        return writes

    check("mutant baseline: a reload 0.9 s after Disable waits for the 1.5 s rule", await reload_rule_scenario(text) == [])
    broken = mutant(text, "{{ trig_id == 'reloaded' and sbm != ''", "{{ false and sbm != ''", 1)
    check("mutant without the reload wait writes at once", await reload_rule_scenario(broken) != [], "mutant was not caught")

    async def reload_notify_scenario(src):
        env = await start(src, {"out_of_sbm_for_s": 3600, "notify_service": "notify.test_notify"},
                          lambda w: (w.set(SEL, "Disable"), w.set(NODE, "dead")), out_age=4000)
        env.hass.bus.async_fire("automation_reloaded")
        await env.idle(10)
        pushes = env.world.where("notify.test_notify")
        await env.finish()
        return pushes

    check("mutant baseline: a reload sends no notify push", await reload_notify_scenario(text) == [])
    broken = mutant(text, " and trig_id != 'reloaded' }}", " }}", 1)
    check("mutant that pushes on a reload is caught", await reload_notify_scenario(broken) != [], "mutant was not caught")

    print()
    if failures:
        print(f"{len(failures)} of {total['n']} FAILED")
        for item in failures:
            print("  -", item)
        raise SystemExit(1)
    print(f"All {total['n']} checks passed")


if __name__ == "__main__":
    asyncio.run(main())
