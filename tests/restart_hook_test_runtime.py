"""Offline HA Script-runtime checks for restart_hook_test; needs Home Assistant installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/restart_hook_test_runtime.py
Fixtures use generic placeholder labels; no real entity IDs appear.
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
SOURCE = "blueprints/script/restart_hook_test/v1/restart_hook_test.yaml"


def expand(text, inputs):
    blueprint = Blueprint(parse_yaml(text), schema=BLUEPRINT_SCHEMA, expected_domain="script")
    blueprint.validate()
    instance = {"use_blueprint": {"path": "test.yaml", "input": inputs}}
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    substituted = bound.async_substitute()
    substituted.pop("use_blueprint", None)
    return SCRIPT_ENTITY_SCHEMA(substituted)


async def run(text, inputs, variables):
    with tempfile.TemporaryDirectory(prefix="restart-hook-test-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)

        calls = []

        @core.callback
        def record(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        hass.services.async_register("system_log", "write", record)
        hass.services.async_register("light", "turn_on", record)
        hass.services.async_register("light", "turn_off", record)

        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["sequence"])
        script = Script(
            hass,
            valid["sequence"],
            "test_restart_hook_test",
            "script",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )
        try:
            result = await asyncio.wait_for(
                script.async_run(variables, core.Context()), timeout=15
            )
            return calls, result.service_response if result is not None else None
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

    post_vars = {
        "reason": "restart",
        "clean": True,
        "previous_version": "2026.12.2",
    }

    # 1. Post-style run with all variables: logs label + values, confirms ok.
    calls, response = await run(
        text,
        {"label": "post", "delay_seconds": 0, "succeed": True},
        dict(post_vars),
    )
    assert len(calls) == 1, calls
    assert calls[0][0] == "system_log.write", calls
    message = calls[0][1]["message"]
    for needle in ("post", "reason=restart", "clean=True", "previous_version=2026.12.2"):
        assert needle in message, (needle, message)
    assert response == {"ok": True}, response
    assert response["ok"] is True, response
    ok("post run logs variables and confirms ok:true")

    # 2. succeed false: same log line, confirms ok:false.
    calls, response = await run(
        text,
        {"label": "post", "delay_seconds": 0, "succeed": False},
        dict(post_vars),
    )
    assert len(calls) == 1, calls
    assert "post" in calls[0][1]["message"], calls
    assert response == {"ok": False}, response
    assert response["ok"] is False, response
    ok("succeed false confirms ok:false")

    # 3. Pre-style run with no variables: every variable logs as n/a.
    calls, response = await run(
        text, {"label": "pre", "delay_seconds": 0, "succeed": True}, {}
    )
    assert len(calls) == 1, calls
    message = calls[0][1]["message"]
    for needle in ("pre", "reason=n/a", "clean=n/a", "previous_version=n/a"):
        assert needle in message, (needle, message)
    assert response == {"ok": True}, response
    assert response["ok"] is True, response
    ok("pre run with no variables logs n/a and confirms ok:true")

    # 3b. None variables (first start) log as n/a, but False stays False.
    calls, response = await run(
        text,
        {"label": "post", "delay_seconds": 0, "succeed": True},
        {"reason": "first_start", "clean": None, "previous_version": None},
    )
    assert len(calls) == 1, calls
    message = calls[0][1]["message"]
    for needle in ("reason=first_start", "clean=n/a", "previous_version=n/a"):
        assert needle in message, (needle, message)
    assert response["ok"] is True, response
    ok("None variables log as n/a")

    calls, response = await run(
        text,
        {"label": "post", "delay_seconds": 0, "succeed": True},
        {"reason": "restart", "clean": False, "previous_version": "2026.12.1"},
    )
    assert len(calls) == 1, calls
    assert "clean=False" in calls[0][1]["message"], calls
    assert response["ok"] is True, response
    ok("clean=false logs as False, not n/a")

    # 4. A short delay still confirms afterwards.
    calls, response = await run(
        text,
        {"label": "post", "delay_seconds": 1, "succeed": True},
        dict(post_vars),
    )
    assert len(calls) == 1, calls
    assert response == {"ok": True}, response
    assert response["ok"] is True, response
    ok("delayed run confirms after the sleep")

    # 5. No inputs at all: blueprint defaults apply (empty label, no
    # delay, succeed true) and the run confirms ok.
    calls, response = await run(text, {}, {})
    assert len(calls) == 1, calls
    message = calls[0][1]["message"]
    assert "Restart hook test '':" in message, message
    for needle in ("reason=n/a", "clean=n/a", "previous_version=n/a"):
        assert needle in message, (needle, message)
    assert response == {"ok": True}, response
    assert response["ok"] is True, response
    ok("no inputs uses defaults and confirms ok:true")

    # 6. turn_on with lights calls light.turn_on on exactly those lights.
    test_lights = ["light.example_a", "light.example_b"]
    calls, response = await run(
        text,
        {
            "label": "pre",
            "delay_seconds": 0,
            "succeed": True,
            "lights": test_lights,
            "light_action": "turn_on",
        },
        {},
    )
    assert ("light.turn_on", {"entity_id": test_lights}) in calls, calls
    assert response["ok"] is True, response
    ok("turn_on calls light.turn_on on the given lights")

    # 7. turn_off with lights calls light.turn_off on exactly those lights.
    calls, response = await run(
        text,
        {
            "label": "post",
            "delay_seconds": 0,
            "succeed": True,
            "lights": test_lights,
            "light_action": "turn_off",
        },
        dict(post_vars),
    )
    assert ("light.turn_off", {"entity_id": test_lights}) in calls, calls
    assert response["ok"] is True, response
    ok("turn_off calls light.turn_off on the given lights")

    # 8. Action none with lights, or an action with empty lights: no call.
    for extra in (
        {"lights": test_lights, "light_action": "none"},
        {"lights": [], "light_action": "turn_on"},
    ):
        calls, response = await run(
            text,
            {"label": "pre", "delay_seconds": 0, "succeed": True, **extra},
            {},
        )
        assert len(calls) == 1, (extra, calls)
        assert calls[0][0] == "system_log.write", (extra, calls)
        assert response["ok"] is True, response
    ok("none action and empty lights make no light call")

    # 9. Manual lights: null is treated as empty, not an error.
    calls, response = await run(
        text,
        {
            "label": "pre",
            "delay_seconds": 0,
            "succeed": True,
            "lights": None,
            "light_action": "turn_on",
        },
        {},
    )
    assert len(calls) == 1, calls
    assert calls[0][0] == "system_log.write", calls
    assert response["ok"] is True, response
    ok("lights null makes no light call")

    print(f"DONE {count} checks", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
