"""Offline HA Script-runtime checks for away_arm_check; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/away_arm_check_runtime.py
Fixtures use generic placeholder entities.
"""

import asyncio
from pathlib import Path
import tempfile

from homeassistant import core, loader
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/script/away_arm_check/v1/away_arm_check.yaml"

ALARM = "alarm_control_panel.home_alarm"
FRONT = "lock.front_door"
BACK = "lock.back_door"
GARAGE = "cover.garage_door"
NOTIFY = "notify.all_devices"


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    blueprint.validate()
    instance = {"use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    substituted = bound.async_substitute()
    substituted.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(substituted)


async def run(
    text,
    inputs,
    *,
    states=None,
    attrs=None,
    pre_delays=None,
    lock_transition=True,
    cover_transition=True,
    fail_services=(),
):
    with tempfile.TemporaryDirectory(prefix="away-arm-check-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)

        events = []
        calls = []

        for entity_id, state in (states or {}).items():
            hass.states.async_set(entity_id, state, (attrs or {}).get(entity_id, {}))

        for script_entity, delay_s in (pre_delays or {}).items():
            _, obj = script_entity.split(".", 1)

            def make_pre(name, d):
                async def _pre(call):
                    events.append(f"start:{name}")
                    await asyncio.sleep(d)
                    events.append(f"end:{name}")

                return _pre

            hass.services.async_register("script", obj, make_pre(script_entity, delay_s))

        async def handle_lock(call):
            calls.append(("lock.lock", dict(call.data)))
            events.append("lock.lock")
            if "lock.lock" in fail_services:
                raise RuntimeError("lock failure")
            if lock_transition:
                ids = call.data.get("entity_id", [])
                for eid in ([ids] if isinstance(ids, str) else ids):
                    cur = hass.states.get(eid)
                    hass.states.async_set(eid, "locked", cur.attributes if cur else {})

        async def handle_cover(call):
            calls.append(("cover.close_cover", dict(call.data)))
            events.append("cover.close_cover")
            if "cover.close_cover" in fail_services:
                raise RuntimeError("cover failure")
            if cover_transition:
                ids = call.data.get("entity_id", [])
                for eid in ([ids] if isinstance(ids, str) else ids):
                    cur = hass.states.get(eid)
                    hass.states.async_set(eid, "closed", cur.attributes if cur else {})

        @core.callback
        def record_other(call):
            svc = f"{call.domain}.{call.service}"
            calls.append((svc, dict(call.data)))
            events.append(svc)
            if svc in fail_services:
                raise RuntimeError(f"simulated error in {svc}")

        hass.services.async_register("lock", "lock", handle_lock)
        hass.services.async_register("cover", "close_cover", handle_cover)
        for mode in ("away", "home", "night"):
            hass.services.async_register("alarm_control_panel", f"alarm_arm_{mode}", record_other)
        hass.services.async_register("persistent_notification", "create", record_other)
        hass.services.async_register("notify", "send_message", record_other)

        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(
            hass,
            valid["sequence"],
            "test_away_arm_check",
            "script",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )
        try:
            await asyncio.wait_for(script.async_run({}, core.Context()), timeout=15)
            return events, calls
        finally:
            await script.async_stop()
            await hass.async_stop()


async def main():
    text = (ROOT / SOURCE).read_text(encoding="utf-8")
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    base_states = {
        FRONT: "unlocked",
        BACK: "unlocked",
        GARAGE: "open",
        ALARM: "disarmed",
    }
    base_attrs = {
        FRONT: {"friendly_name": "Main Entry Lock"},
        BACK: {"friendly_name": "Patio Entry Lock"},
        GARAGE: {"friendly_name": "Main Garage"},
    }
    display_names = {
        FRONT: "Front door",
        BACK: "Back door",
        GARAGE: "Garage door",
    }

    # 1. Pre-scripts run in order and each is awaited before the next and before lock/cover/arm.
    events, calls = await run(
        text,
        {
            "alarm_panel": ALARM,
            "locks": [FRONT, BACK],
            "covers": [GARAGE],
            "pre_scripts": ["script.pre_first", "script.pre_second"],
            "check_timeout": {"hours": 0, "minutes": 0, "seconds": 1},
        },
        states=base_states,
        pre_delays={"script.pre_first": 0.05, "script.pre_second": 0.01},
    )
    assert events == [
        "start:script.pre_first",
        "end:script.pre_first",
        "start:script.pre_second",
        "end:script.pre_second",
        "lock.lock",
        "cover.close_cover",
        "alarm_control_panel.alarm_arm_away",
    ], events
    ok("pre_scripts run in order and are awaited sequentially before securing")

    # 2. All OK -> arms with configured mode (away, home, night) and sends no notifications.
    for mode in ("away", "home", "night"):
        _, calls = await run(
            text,
            {
                "alarm_panel": ALARM,
                "arm_mode": mode,
                "locks": [FRONT, BACK],
                "covers": [GARAGE],
                "check_timeout": {"hours": 0, "minutes": 0, "seconds": 1},
            },
            states=base_states,
        )
        assert [c[0] for c in calls] == [
            "lock.lock",
            "cover.close_cover",
            f"alarm_control_panel.alarm_arm_{mode}",
        ], (mode, calls)
        assert calls[-1][1] == {"entity_id": [ALARM]}, calls
    ok("all OK -> arms with away/home/night mode and sends no notifications")

    # 3. All fail with display_names -> exact message, no arm, persistent + notify called.
    _, calls = await run(
        text,
        {
            "alarm_panel": ALARM,
            "locks": [FRONT, BACK],
            "covers": [GARAGE],
            "check_timeout": {"hours": 0, "minutes": 0, "seconds": 0},
            "display_names": display_names,
            "notify_entity": NOTIFY,
            "notification_title": "Leave and arm - alarm NOT armed",
            "persistent_notification_id": "away_arm_check_failed",
        },
        states=base_states,
        attrs=base_attrs,
        lock_transition=False,
        cover_transition=False,
    )
    assert [c[0] for c in calls] == [
        "lock.lock",
        "cover.close_cover",
        "persistent_notification.create",
        "notify.send_message",
    ], calls
    expected_msg = (
        "Front door is not locked; Back door is not locked; Garage door is not closed. "
        "The alarm was not armed."
    )
    assert calls[2][1] == {
        "title": "Leave and arm - alarm NOT armed",
        "notification_id": "away_arm_check_failed",
        "message": expected_msg,
    }, calls[2]
    assert calls[3][1] == {
        "entity_id": [NOTIFY],
        "title": "Leave and arm - alarm NOT armed",
        "message": expected_msg,
    }, calls[3]
    ok("all fail with display_names -> exact message, no arm, persistent + notify")

    # 4. One lock stuck (plus unavailable cover) -> no arm, exact message listing only unsecured items.
    _, calls = await run(
        text,
        {
            "alarm_panel": ALARM,
            "locks": [FRONT, BACK],
            "covers": [GARAGE],
            "check_timeout": {"hours": 0, "minutes": 0, "seconds": 0},
            "display_names": display_names,
        },
        states={FRONT: "locked", BACK: "unlocked", GARAGE: "closed", ALARM: "disarmed"},
        lock_transition=False,
        cover_transition=False,
    )
    assert [c[0] for c in calls] == [
        "lock.lock",
        "cover.close_cover",
        "persistent_notification.create",
    ], calls
    assert calls[2][1]["message"] == "Back door is not locked. The alarm was not armed.", calls[2]
    ok("one lock stuck + no notify_entity -> no arm, persistent notification only")

    # 5. Unavailable / unknown lock or cover fails safe (does not arm).
    _, calls = await run(
        text,
        {
            "alarm_panel": ALARM,
            "locks": [FRONT],
            "covers": [GARAGE],
            "check_timeout": {"hours": 0, "minutes": 0, "seconds": 0},
            "display_names": display_names,
        },
        states={FRONT: "unavailable", GARAGE: "unknown", ALARM: "disarmed"},
        lock_transition=False,
        cover_transition=False,
    )
    assert all(not c[0].startswith("alarm_control_panel.") for c in calls), calls
    assert calls[-1][1]["message"] == (
        "Front door is not locked; Garage door is not closed. The alarm was not armed."
    ), calls
    ok("unavailable/unknown lock or cover prevents arming")

    # 6. Default names when display_names empty: friendly_name, then entity_id fallback.
    _, calls = await run(
        text,
        {
            "alarm_panel": ALARM,
            "locks": [FRONT, BACK],
            "covers": [GARAGE],
            "check_timeout": {"hours": 0, "minutes": 0, "seconds": 0},
        },
        states=base_states,
        attrs={FRONT: {"friendly_name": "Main Entry Lock"}, GARAGE: {"friendly_name": "Main Garage"}},
        lock_transition=False,
        cover_transition=False,
    )
    assert calls[-1][1]["message"] == (
        f"Main Entry Lock is not locked; {BACK} is not locked; Main Garage is not closed. "
        "The alarm was not armed."
    ), calls
    ok("empty display_names falls back to friendly_name then entity_id")

    # 7. continue_on_error on lock.lock, cover.close_cover, and notify.send_message.
    _, calls = await run(
        text,
        {
            "alarm_panel": ALARM,
            "locks": [FRONT],
            "covers": [GARAGE],
            "check_timeout": {"hours": 0, "minutes": 0, "seconds": 0},
            "display_names": display_names,
            "notify_entity": NOTIFY,
        },
        states={FRONT: "unlocked", GARAGE: "open", ALARM: "disarmed"},
        lock_transition=False,
        cover_transition=False,
        fail_services=("lock.lock", "cover.close_cover", "notify.send_message"),
    )
    assert [c[0] for c in calls] == [
        "lock.lock",
        "cover.close_cover",
        "persistent_notification.create",
        "notify.send_message",
    ], calls
    ok("continue_on_error allows failure notification when lock/cover/notify fail")

    # 8. Empty locks, covers, and pre_scripts -> arms directly without lock/cover calls.
    _, calls = await run(text, {"alarm_panel": ALARM}, states={ALARM: "disarmed"})
    assert calls == [("alarm_control_panel.alarm_arm_away", {"entity_id": [ALARM]})], calls
    ok("empty pre_scripts/locks/covers arms directly")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
