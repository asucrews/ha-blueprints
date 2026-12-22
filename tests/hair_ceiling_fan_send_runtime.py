"""Offline HA Script-runtime checks for hair_ceiling_fan_send; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/hair_ceiling_fan_send_runtime.py
Fixtures use generic entities. The 1.0.1 and 1.1.0 baselines are read from Git, never downloaded.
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
BASELINE_101 = "bdf8444"  # 1.0.1
BASELINE_110 = "origin/main"  # 1.1.0

MAIN = "binary_sensor.test_main_board"
BACKUP = "binary_sensor.test_backup_board"
HELPER = "input_select.test_fan_speed_preset"
LEVEL_HELPER = "input_number.test_fan_light_level"
COLOR_HELPER = "input_number.test_fan_light_color"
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


def light_variant_inputs(board, skip=(), kinds=("light_on", "light_up", "light_down", "light_color")):
    out = {}
    for kind in kinds:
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


async def run(
    text,
    inputs,
    command,
    *,
    states=None,
    label="",
    level=None,
    color=None,
    on_press=None,
):
    with tempfile.TemporaryDirectory(prefix="hair-send-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)

        calls = []
        press_count = 0

        @core.callback
        def record_press(call):
            nonlocal press_count
            calls.append((f"{call.domain}.{call.service}", dict(call.data), call.data.get("entity_id")))
            press_count += 1
            if on_press is not None:
                on_press(hass, press_count, call)

        @core.callback
        def record_other(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data), call.data.get("entity_id")))

        @core.callback
        def handle_set_value(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data), call.data.get("entity_id")))
            ids = call.data["entity_id"]
            ids = [ids] if isinstance(ids, str) else list(ids)
            for entity_id in ids:
                hass.states.async_set(entity_id, str(call.data["value"]))

        hass.services.async_register("button", "press", record_press)
        hass.services.async_register("input_number", "set_value", handle_set_value)
        hass.services.async_register("persistent_notification", "create", record_other)
        hass.services.async_register("notify", "send_message", record_other)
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
        run_data = {"command": command, "label": label}
        if level is not None:
            run_data["level"] = level
        if color is not None:
            run_data["color"] = color
        try:
            result = await asyncio.wait_for(
                script.async_run(run_data, core.Context()), timeout=15
            )
            final_states = {
                entity_id: hass.states.get(entity_id).state
                for entity_id in (LEVEL_HELPER, COLOR_HELPER)
                if hass.states.get(entity_id) is not None
            }
            return calls, result.service_response, final_states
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


def helper_updates(calls):
    out = []
    for name, d, _ in calls:
        if name == "input_number.set_value":
            ids = d["entity_id"]
            entity_id = ids if isinstance(ids, str) else list(ids)[0]
            out.append((entity_id, float(d["value"])))
    return out


def notifications(calls):
    return [(name, d) for name, d, _ in calls if name in ("persistent_notification.create", "notify.send_message")]


async def main():
    candidate = (ROOT / SOURCE).read_text()
    baseline_101 = subprocess.check_output(["git", "show", f"{BASELINE_101}:{SOURCE}"], cwd=ROOT, text=True)
    baseline_110 = subprocess.check_output(["git", "show", f"{BASELINE_110}:{SOURCE}"], cwd=ROOT, text=True)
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
            calls, resp, _ = await run(
                candidate,
                {"fan_name": "Test Fan", "main_remote_status": MAIN, "speed_helper": HELPER, **main_variants_only()},
                kind,
                states={**online, HELPER: str(n)},
            )
            assert pressed(calls) == [button("main", kind, n)], (kind, n, calls)
            assert resp == {"sent": True, "remote": "main", "speed": n, "presses": 1}, resp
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
            calls, resp, _ = await run(candidate, inputs, "power", states=states)
            assert pressed(calls) == [button("main", "power", expect)], (label, fallback, calls)
            assert resp["speed"] == expect and resp["sent"] is True and resp["presses"] == 1, (label, resp)
    ok("off/unknown/unavailable/no helper -> fallback_speed (default 1, and 4)")

    # 3. Variants set but N empty -> not sent, notification names the variant, never borrows.
    for kind, skip_n in [("power", 3), ("direction", 5)]:
        calls, resp, _ = await run(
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
        assert resp == {"sent": False, "remote": None, "speed": None, "presses": 0}, resp
        notes = notifications(calls)
        assert [n for n, _ in notes] == ["persistent_notification.create", "notify.send_message"], notes
        expected = f"No {kind.capitalize()} {skip_n} button configured"
        assert all(expected in d["message"] for _, d in notes), notes
    ok("variant N missing -> not sent, names the variant, no borrowing, {sent: false}")

    # 4. No variants set -> single button, and 1.0.1 / 1.1.0 instances match baselines.
    for command in ("power", "direction", "light_on", "speed_3"):
        old_calls, old_resp, _ = await run(baseline_101, base_inputs, command, states=online)
        new_calls, new_resp, _ = await run(candidate, base_inputs, command, states=online)
        assert pressed(new_calls) == pressed(old_calls), (command, old_calls, new_calls)
        assert new_resp["sent"] == old_resp["sent"] and new_resp["remote"] == old_resp["remote"]
        assert new_resp["presses"] == (1 if new_resp["sent"] else 0)

    v110_inputs = {"fan_name": "Test Fan", "main_remote_status": MAIN, "speed_helper": HELPER, **main_variants_only()}
    for command in ("power", "direction", "light_on", "speed_4"):
        old_calls, old_resp, _ = await run(baseline_110, v110_inputs, command, states={**online, HELPER: "4"})
        new_calls, new_resp, _ = await run(candidate, v110_inputs, command, states={**online, HELPER: "4"})
        assert pressed(new_calls) == pressed(old_calls), (command, old_calls, new_calls)
        assert new_resp == {**old_resp, "presses": 1}, (old_resp, new_resp)
    ok("no variants / 1.1.0 instance -> same presses and response as 1.0.1 / 1.1.0")

    # 4b. Single-button boards with a helper set still use the single button.
    calls, resp, _ = await run(
        candidate, {**base_inputs, "speed_helper": HELPER}, "power", states={**online, HELPER: "4"}
    )
    assert pressed(calls) == [button("main", "power")], calls
    ok("helper set but no variants -> single button")

    # 5. Per-board rule: variants on main only, main offline, backup single button only.
    calls, resp, _ = await run(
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
    assert resp == {"sent": True, "remote": "backup", "speed": 2, "presses": 1}, resp
    ok("main variants offline -> backup single button (per-board rule)")

    # 5b. Main online but variant N missing -> backup used, never another main speed.
    calls, resp, _ = await run(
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
    calls, resp, _ = await run(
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
    assert resp == {"sent": True, "remote": "backup", "speed": 5, "presses": 1}, resp
    ok("backup per-speed variants")

    # 6. speed_N and light_on unchanged; report speed number / null.
    inputs = {"fan_name": "Test Fan", "main_remote_status": MAIN, "speed_helper": HELPER, **main_variants_only()}
    for n in range(1, 7):
        calls, resp, _ = await run(candidate, inputs, f"speed_{n}", states={**online, HELPER: "3"})
        assert pressed(calls) == [button("main", "speed", n)], calls
        assert resp == {"sent": True, "remote": "main", "speed": n, "presses": 1}, resp
    calls, resp, _ = await run(candidate, inputs, "light_on", states={**online, HELPER: "3"})
    assert pressed(calls) == [button("main", "light")], calls
    assert resp == {"sent": True, "remote": "main", "speed": None, "presses": 1}, resp
    ok("speed_N and light_on unchanged; speed reported as number / null")

    # 7. Unknown command and both-offline paths as in 1.0.1 (and not sent -> speed null, presses 0).
    for run_text, speed_expected in ((baseline_101, "absent"), (candidate, None)):
        calls, resp, _ = await run(run_text, base_inputs, "bogus", states=online)
        assert pressed(calls) == [] and resp["sent"] is False and resp["remote"] is None, resp
        assert 'Unknown HAIR command "bogus"' in notifications(calls)[0][1]["message"]
        if speed_expected != "absent":
            assert resp["speed"] is None and resp["presses"] == 0, resp
    both = {
        **base_inputs,
        "backup_remote_status": BACKUP,
        "backup_remote_name": "Backup board",
        "main_remote_name": "Main board",
        **single_inputs("backup"),
    }
    off_states = {MAIN: "off", BACKUP: "off"}
    old_calls, old_resp, _ = await run(baseline_101, both, "power", states=off_states)
    new_calls, new_resp, _ = await run(candidate, both, "power", states=off_states)
    assert notifications(new_calls) == notifications(old_calls), (old_calls, new_calls)
    assert new_resp == {**old_resp, "speed": None, "presses": 0}, (old_resp, new_resp)
    assert "Main board and Backup board are both offline" in notifications(new_calls)[0][1]["message"]
    ok("unknown command and both-offline paths match 1.0.1")

    # 8. 1.2.0 Per-speed light pick (main & backup) and light_on fallback to main_light_button.
    light_inputs = {
        "fan_name": "Test Fan",
        "main_remote_status": MAIN,
        "backup_remote_status": BACKUP,
        "speed_helper": HELPER,
        "fallback_speed": 2,
        "light_level_helper": LEVEL_HELPER,
        "light_color_helper": COLOR_HELPER,
        "press_gap": 10,
        **main_variants_only(),
        **light_variant_inputs("main"),
        **light_variant_inputs("backup"),
        **single_inputs("backup"),
    }
    for n in range(1, 7):
        for cmd in ("light_on", "light_up", "light_down", "light_color"):
            calls, resp, _ = await run(
                candidate,
                light_inputs,
                cmd,
                states={**online, HELPER: str(n), LEVEL_HELPER: "7", COLOR_HELPER: "2"},
            )
            assert pressed(calls) == [button("main", cmd, n)], (cmd, n, calls)
            assert resp == {"sent": True, "remote": "main", "speed": None, "presses": 1}, resp

    # Backup per-speed light pick when main offline.
    calls, resp, _ = await run(
        candidate,
        light_inputs,
        "light_color",
        states={MAIN: "off", BACKUP: "on", HELPER: "4", COLOR_HELPER: "2"},
    )
    assert pressed(calls) == [button("backup", "light_color", 4)], calls
    assert resp == {"sent": True, "remote": "backup", "speed": None, "presses": 1}, resp

    # Fallback_speed used for light variants when speed_helper is off/unavailable.
    calls, resp, _ = await run(
        candidate,
        light_inputs,
        "light_up",
        states={**online, HELPER: "off", LEVEL_HELPER: "7"},
    )
    assert pressed(calls) == [button("main", "light_up", 2)], calls

    # light_on falls back to main_light_button when light_on_N is empty, even if other speeds are set.
    partial_on = {
        "fan_name": "Test Fan",
        "main_remote_status": MAIN,
        "speed_helper": HELPER,
        **main_variants_only(),
        **light_variant_inputs("main", skip=(("light_on", 1),)),
    }
    calls, resp, _ = await run(candidate, partial_on, "light_on", states={**online, HELPER: "1"})
    assert pressed(calls) == [button("main", "light")], calls
    assert resp == {"sent": True, "remote": "main", "speed": None, "presses": 1}, resp

    # Up/Down/Color with no variant and no fallback -> nothing sent, sent False, presses 0.
    no_up = {
        "fan_name": "Test Fan",
        "main_remote_status": MAIN,
        "speed_helper": HELPER,
        "notify_entity": NOTIFY,
        **main_variants_only(),
        **light_variant_inputs("main", skip=(("light_up", 3),)),
    }
    calls, resp, _ = await run(candidate, no_up, "light_up", states={**online, HELPER: "3"})
    assert pressed(calls) == [], calls
    assert resp == {"sent": False, "remote": None, "speed": None, "presses": 0}, resp
    assert "No Light up 3 button configured" in notifications(calls)[0][1]["message"]

    calls, resp, _ = await run(candidate, base_inputs, "light_color", states=online)
    assert pressed(calls) == [] and resp == {"sent": False, "remote": None, "speed": None, "presses": 0}, resp
    assert notifications(calls), calls
    ok("per-speed light pick, light_on fallback, missing up/down/color fails cleanly")

    # 9. Single-press light_up / light_down / light_color step helpers (clamped / wrapping) or skip when helper invalid.
    calls, resp, final = await run(
        candidate, light_inputs, "light_up", states={**online, HELPER: "1", LEVEL_HELPER: "14"}
    )
    assert pressed(calls) == [button("main", "light_up", 1)] and final[LEVEL_HELPER] == "15"
    calls, resp, final = await run(
        candidate, light_inputs, "light_up", states={**online, HELPER: "1", LEVEL_HELPER: "15"}
    )
    assert pressed(calls) == [button("main", "light_up", 1)] and final[LEVEL_HELPER] == "15"

    calls, resp, final = await run(
        candidate, light_inputs, "light_down", states={**online, HELPER: "1", LEVEL_HELPER: "1"}
    )
    assert pressed(calls) == [button("main", "light_down", 1)] and final[LEVEL_HELPER] == "1"

    calls, resp, final = await run(
        candidate, light_inputs, "light_color", states={**online, HELPER: "1", COLOR_HELPER: "3"}
    )
    assert pressed(calls) == [button("main", "light_color", 1)] and final[COLOR_HELPER] == "1"

    # Empty or unavailable helper -> single-press commands still send but do not update helper.
    for h_state in ("unavailable", "unknown", None):
        states = {**online, HELPER: "1"}
        if h_state is not None:
            states[LEVEL_HELPER] = h_state
            states[COLOR_HELPER] = h_state
        calls, resp, _ = await run(candidate, light_inputs, "light_up", states=states)
        assert pressed(calls) == [button("main", "light_up", 1)] and resp["sent"] is True and resp["presses"] == 1
        assert helper_updates(calls) == []
        calls, resp, _ = await run(candidate, light_inputs, "light_color", states=states)
        assert pressed(calls) == [button("main", "light_color", 1)] and resp["sent"] is True and resp["presses"] == 1
        assert helper_updates(calls) == []
    ok("single-press light_up/down/color step helpers and tolerate missing/unavailable helpers")

    # 10. light_set_level: up, down, clamping, already at target, missing helper/field.
    calls, resp, final = await run(
        candidate, light_inputs, "light_set_level", level=5, states={**online, HELPER: "2", LEVEL_HELPER: "2"}
    )
    assert pressed(calls) == [button("main", "light_up", 2)] * 3, calls
    assert [v for _, v in helper_updates(calls)] == [3.0, 4.0, 5.0]
    assert final[LEVEL_HELPER] == "5"
    assert resp == {"sent": True, "remote": "main", "speed": None, "presses": 3}, resp

    calls, resp, final = await run(
        candidate, light_inputs, "light_set_level", level=1, states={**online, HELPER: "4", LEVEL_HELPER: "4.0"}
    )
    assert pressed(calls) == [button("main", "light_down", 4)] * 3, calls
    assert [v for _, v in helper_updates(calls)] == [3.0, 2.0, 1.0]
    assert resp == {"sent": True, "remote": "main", "speed": None, "presses": 3}, resp

    # Clamp target to 1..levels (20 -> 15, 0 -> 1).
    calls, resp, final = await run(
        candidate, light_inputs, "light_set_level", level=20, states={**online, HELPER: "1", LEVEL_HELPER: "13"}
    )
    assert pressed(calls) == [button("main", "light_up", 1)] * 2 and final[LEVEL_HELPER] == "15"
    assert resp["presses"] == 2

    calls, resp, final = await run(
        candidate, light_inputs, "light_set_level", level=0, states={**online, HELPER: "1", LEVEL_HELPER: "3"}
    )
    assert pressed(calls) == [button("main", "light_down", 1)] * 2 and final[LEVEL_HELPER] == "1"
    assert resp["presses"] == 2

    # Already at target -> 0 presses, sent true, no notification.
    calls, resp, final = await run(
        candidate, light_inputs, "light_set_level", level=7, states={**online, HELPER: "1", LEVEL_HELPER: "7"}
    )
    assert pressed(calls) == [] and notifications(calls) == []
    assert resp == {"sent": True, "remote": None, "speed": None, "presses": 0}, resp

    # Unavailable/empty helper or missing field -> sent false, 0 presses.
    for extra_states, lvl in [
        ({LEVEL_HELPER: "unavailable"}, 5),
        ({}, 5),
        ({LEVEL_HELPER: "5"}, None),
    ]:
        calls, resp, _ = await run(
            candidate, light_inputs, "light_set_level", level=lvl, states={**online, HELPER: "1", **extra_states}
        )
        assert pressed(calls) == [] and resp == {"sent": False, "remote": None, "speed": None, "presses": 0}, resp
        assert notifications(calls), calls
    ok("light_set_level up, down, clamp, zero-press, and guard paths")

    # 11. light_set_color: forward-only wrapping, custom colors count, zero-press, guard paths.
    for cur, tgt, expect_presses, expect_seq in [
        ("1", 2, 1, [2.0]),
        ("1", 3, 2, [2.0, 3.0]),
        ("3", 1, 1, [1.0]),
        ("3", 2, 2, [1.0, 2.0]),
        ("2", 2, 0, []),
    ]:
        calls, resp, final = await run(
            candidate, light_inputs, "light_set_color", color=tgt, states={**online, HELPER: "3", COLOR_HELPER: cur}
        )
        assert pressed(calls) == [button("main", "light_color", 3)] * expect_presses, (cur, tgt, calls)
        assert [v for _, v in helper_updates(calls)] == expect_seq
        assert resp["sent"] is True and resp["presses"] == expect_presses, resp

    # Unavailable helper or missing color field -> sent false, 0 presses.
    for extra_states, clr in [({COLOR_HELPER: "unknown"}, 2), ({COLOR_HELPER: "2"}, None)]:
        calls, resp, _ = await run(
            candidate, light_inputs, "light_set_color", color=clr, states={**online, HELPER: "1", **extra_states}
        )
        assert pressed(calls) == [] and resp == {"sent": False, "remote": None, "speed": None, "presses": 0}, resp
        assert notifications(calls), calls

    # Custom levels/colors bounds are respected.
    calls, resp, final = await run(
        candidate,
        {**light_inputs, "levels": 5, "colors": 4},
        "light_set_level",
        level=9,
        states={**online, HELPER: "1", LEVEL_HELPER: "3"},
    )
    assert pressed(calls) == [button("main", "light_up", 1)] * 2 and final[LEVEL_HELPER] == "5"
    calls, resp, final = await run(
        candidate,
        {**light_inputs, "levels": 5, "colors": 4},
        "light_set_color",
        color=1,
        states={**online, HELPER: "1", COLOR_HELPER: "3"},
    )
    assert pressed(calls) == [button("main", "light_color", 1)] * 2 and final[COLOR_HELPER] == "1"
    ok("light_set_color forward wrap, custom bounds, zero-press, and guard paths")

    # 12. Multi-press stops on first failed send and leaves helper at actual sent presses.
    def drop_after_two(hass, press_num, _call):
        if press_num == 2:
            hass.states.async_set(MAIN, "off")

    no_backup_light = {k: v for k, v in light_inputs.items() if not k.startswith("backup_")}
    calls, resp, final = await run(
        candidate,
        no_backup_light,
        "light_set_level",
        level=6,
        states={MAIN: "on", HELPER: "2", LEVEL_HELPER: "2"},
        on_press=drop_after_two,
    )
    assert pressed(calls) == [button("main", "light_up", 2)] * 2, calls
    assert [v for _, v in helper_updates(calls)] == [3.0, 4.0]
    assert final[LEVEL_HELPER] == "4"
    assert resp == {"sent": False, "remote": None, "speed": None, "presses": 2}, resp
    assert notifications(calls), calls
    ok("multi-press stops on first failed send and preserves partial helper progress")

    print(f"{count} scenario groups passed")


if __name__ == "__main__":
    asyncio.run(main())
