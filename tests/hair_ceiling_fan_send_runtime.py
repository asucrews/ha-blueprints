"""Offline HA Script-runtime checks for hair_ceiling_fan_send; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/hair_ceiling_fan_send_runtime.py
Fixtures use generic entities. The 1.0.1 baseline is read from Git, never downloaded.
"""

import asyncio
from pathlib import Path
import subprocess
import tempfile

from homeassistant import core, loader
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.components.blueprint import BLUEPRINT_SCHEMA
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/script/hair_ceiling_fan_send/v1/hair_ceiling_fan_send.yaml"
BASELINE = "bdf8444"  # 1.0.1

MAIN = "binary_sensor.test_main_board"
BACKUP = "binary_sensor.test_backup_board"
HELPER = "input_select.test_fan_speed_preset"
NOTIFY = "notify.test_group"


def button(board, kind, n=None):
    return f"button.test_fan_{board}_{kind}" + (f"_{n}" if n else "")


def single_inputs(board):
    out = {
        f"{board}_power_button": button(board, "power"),
        f"{board}_direction_button": button(board, "direction"),
        f"{board}_light_button": button(board, "light"),
    }
    for n in range(1, 7):
        out[f"{board}_speed_{n}_button"] = button(board, "speed", n)
    return out


def variant_inputs(board, skip=()):
    out = {}
    for kind in ("power", "direction"):
        for n in range(1, 7):
            if (kind, n) not in skip:
                out[f"{board}_{kind}_{n}_button"] = button(board, kind, n)
    return out


def main_variants_only(skip=()):
    out = {}
    for n in range(1, 7):
        out[f"main_speed_{n}_button"] = button("main", "speed", n)
    out["main_light_button"] = button("main", "light")
    out.update(variant_inputs("main", skip))
    return out


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    blueprint.validate()
    instance = {"use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    substituted = bound.async_substitute()
    substituted.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(substituted)


async def run(text, inputs, command, *, states=None, label=""):
    with tempfile.TemporaryDirectory(prefix="hair-send-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)

        calls = []

        @core.callback
        def record(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data), call.data.get("entity_id")))

        hass.services.async_register("button", "press", record)
        hass.services.async_register("persistent_notification", "create", record)
        hass.services.async_register("notify", "send_message", record)
        for entity_id, state in (states or {}).items():
            hass.states.async_set(entity_id, state)

        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(
            hass,
            valid["sequence"],
            "test_hair_send",
            "script",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )
        try:
            result = await asyncio.wait_for(
                script.async_run({"command": command, "label": label}, core.Context()), timeout=15
            )
            return calls, result.service_response
        finally:
            await script.async_stop()
            await hass.async_stop()


def pressed(calls):
    # button.press is called with a target; HA merges it into call.data as entity_id.
    out = []
    for name, d, _ in calls:
        if name == "button.press":
            ids = d["entity_id"]
            out.extend([ids] if isinstance(ids, str) else list(ids))
    return out


def notifications(calls):
    return [(name, d) for name, d, _ in calls if name != "button.press"]


async def main():
    candidate = (ROOT / SOURCE).read_text()
    baseline = subprocess.check_output(["git", "show", f"{BASELINE}:{SOURCE}"], cwd=ROOT, text=True)
    online = {MAIN: "on"}
    count = 0

    def ok(name):
        nonlocal count
        count += 1
        print("PASS", name, flush=True)

    base_inputs = {"fan_name": "Test Fan", "main_remote_status": MAIN, **single_inputs("main")}

    # 1. Preset 1..6 selects power_N / direction_N and reports speed N.
    for n in range(1, 7):
        for kind in ("power", "direction"):
            calls, resp = await run(
                candidate,
                {"fan_name": "Test Fan", "main_remote_status": MAIN, "speed_helper": HELPER, **main_variants_only()},
                kind,
                states={**online, HELPER: str(n)},
            )
            assert pressed(calls) == [button("main", kind, n)], (kind, n, calls)
            assert resp == {"sent": True, "remote": "main", "speed": n}, resp
            assert notifications(calls) == []
    ok("preset 1..6 -> power_N / direction_N, speed N")

    # 2. Off / unknown / unavailable / not set -> fallback (default 1; non-default 4).
    base = {"fan_name": "Test Fan", "main_remote_status": MAIN, **main_variants_only()}
    for label, extra, helper_state in [
        ("off", {"speed_helper": HELPER}, "off"),
        ("unknown", {"speed_helper": HELPER}, "unknown"),
        ("unavailable", {"speed_helper": HELPER}, "unavailable"),
        ("no helper", {}, None),
        ("helper entity missing", {"speed_helper": HELPER}, None),
    ]:
        states = dict(online)
        if helper_state is not None:
            states[HELPER] = helper_state
        for fallback, expect in [(None, 1), (4, 4)]:
            inputs = {**base, **extra}
            if fallback is not None:
                inputs["fallback_speed"] = fallback
            calls, resp = await run(candidate, inputs, "power", states=states)
            assert pressed(calls) == [button("main", "power", expect)], (label, fallback, calls)
            assert resp["speed"] == expect and resp["sent"] is True, (label, resp)
    ok("off/unknown/unavailable/no helper -> fallback_speed (default 1, and 4)")

    # 3. Variants set but N empty -> not sent, notification names the variant, never borrows.
    for kind, skip_n in [("power", 3), ("direction", 5)]:
        calls, resp = await run(
            candidate,
            {
                "fan_name": "Test Fan",
                "main_remote_status": MAIN,
                "speed_helper": HELPER,
                "notify_entity": NOTIFY,
                # Single button also set: it must not be borrowed.
                f"main_{kind}_button": button("main", kind),
                **main_variants_only(skip=((kind, skip_n),)),
            },
            kind,
            states={**online, HELPER: str(skip_n)},
        )
        assert pressed(calls) == [], calls
        assert resp == {"sent": False, "remote": None, "speed": None}, resp
        notes = notifications(calls)
        assert [n for n, _ in notes] == ["persistent_notification.create", "notify.send_message"], notes
        expected = f"No {kind.capitalize()} {skip_n} button configured"
        assert all(expected in d["message"] for _, d in notes), notes
    ok("variant N missing -> not sent, names the variant, no borrowing, {sent: false}")

    # 4. No variants set -> single button, and a 1.0.1-style instance matches the baseline.
    for command in ("power", "direction", "light_on", "speed_3"):
        old_calls, old_resp = await run(baseline, base_inputs, command, states=online)
        new_calls, new_resp = await run(candidate, base_inputs, command, states=online)
        assert pressed(new_calls) == pressed(old_calls), (command, old_calls, new_calls)
        assert new_resp["sent"] == old_resp["sent"] and new_resp["remote"] == old_resp["remote"]
    ok("no variants -> single button, same presses as 1.0.1")

    # 4b. Single-button boards with a helper set still use the single button.
    calls, resp = await run(
        candidate, {**base_inputs, "speed_helper": HELPER}, "power", states={**online, HELPER: "4"}
    )
    assert pressed(calls) == [button("main", "power")], calls
    ok("helper set but no variants -> single button")

    # 5. Per-board rule: variants on main only, main offline, backup single button only.
    calls, resp = await run(
        candidate,
        {
            "fan_name": "Test Fan",
            "main_remote_status": MAIN,
            "backup_remote_status": BACKUP,
            "speed_helper": HELPER,
            **main_variants_only(),
            **single_inputs("backup"),
        },
        "power",
        states={MAIN: "off", BACKUP: "on", HELPER: "2"},
    )
    assert pressed(calls) == [button("backup", "power")], calls
    assert resp == {"sent": True, "remote": "backup", "speed": 2}, resp
    ok("main variants offline -> backup single button (per-board rule)")

    # 5b. Main online but variant N missing -> backup used, never another main speed.
    calls, resp = await run(
        candidate,
        {
            "fan_name": "Test Fan",
            "main_remote_status": MAIN,
            "backup_remote_status": BACKUP,
            "speed_helper": HELPER,
            **main_variants_only(skip=(("power", 2),)),
            **single_inputs("backup"),
        },
        "power",
        states={MAIN: "on", BACKUP: "on", HELPER: "2"},
    )
    assert pressed(calls) == [button("backup", "power")], calls
    ok("main variant missing, backup ready -> backup")

    # 5c. Backup variants work the same way.
    calls, resp = await run(
        candidate,
        {
            "fan_name": "Test Fan",
            "main_remote_status": MAIN,
            "backup_remote_status": BACKUP,
            "speed_helper": HELPER,
            **main_variants_only(),
            **variant_inputs("backup"),
        },
        "direction",
        states={MAIN: "off", BACKUP: "on", HELPER: "5"},
    )
    assert pressed(calls) == [button("backup", "direction", 5)], calls
    assert resp == {"sent": True, "remote": "backup", "speed": 5}, resp
    ok("backup per-speed variants")

    # 6. speed_N and light_on unchanged; report speed number / null.
    inputs = {"fan_name": "Test Fan", "main_remote_status": MAIN, "speed_helper": HELPER, **main_variants_only()}
    for n in range(1, 7):
        calls, resp = await run(candidate, inputs, f"speed_{n}", states={**online, HELPER: "3"})
        assert pressed(calls) == [button("main", "speed", n)], calls
        assert resp == {"sent": True, "remote": "main", "speed": n}, resp
    calls, resp = await run(candidate, inputs, "light_on", states={**online, HELPER: "3"})
    assert pressed(calls) == [button("main", "light")], calls
    assert resp == {"sent": True, "remote": "main", "speed": None}, resp
    ok("speed_N and light_on unchanged; speed reported as number / null")

    # 7. Unknown command and both-offline paths as in 1.0.1 (and not sent -> speed null).
    for run_text, speed_expected in ((baseline, "absent"), (candidate, None)):
        calls, resp = await run(run_text, base_inputs, "bogus", states=online)
        assert pressed(calls) == [] and resp["sent"] is False and resp["remote"] is None, resp
        assert 'Unknown HAIR command "bogus"' in notifications(calls)[0][1]["message"]
        if speed_expected != "absent":
            assert resp["speed"] is None, resp
    both = {
        **base_inputs,
        "backup_remote_status": BACKUP,
        "backup_remote_name": "Backup board",
        "main_remote_name": "Main board",
        **single_inputs("backup"),
    }
    off_states = {MAIN: "off", BACKUP: "off"}
    old_calls, old_resp = await run(baseline, both, "power", states=off_states)
    new_calls, new_resp = await run(candidate, both, "power", states=off_states)
    assert notifications(new_calls) == notifications(old_calls), (old_calls, new_calls)
    assert new_resp == {**old_resp, "speed": None}, (old_resp, new_resp)
    assert "Main board and Backup board are both offline" in notifications(new_calls)[0][1]["message"]
    ok("unknown command and both-offline paths match 1.0.1")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
