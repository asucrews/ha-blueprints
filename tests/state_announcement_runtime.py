"""Offline HA Script-runtime checks; run with Home Assistant 2026.12.1 installed.

No live connection, physical services, pytest plugin, or HA startup is needed.
Usage: python tests/state_announcement_runtime.py
Fixtures use generic entities. The baseline is read from Git, never downloaded.
"""

import asyncio
import logging
from pathlib import Path
import subprocess
import tempfile

from homeassistant import core, loader
from homeassistant.components.automation.config import AUTOMATION_BLUEPRINT_SCHEMA, PLATFORM_SCHEMA
from homeassistant.components.blueprint.models import Blueprint, BlueprintInputs
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.helpers import (
    condition as condition_helper,
    device_registry as dr,
    entity as entity_helper,
    entity_registry as er,
    label_registry as lr,
    trigger as trigger_helper,
)
from homeassistant.helpers.script import Script, async_validate_actions_config
from homeassistant.helpers.trigger import async_validate_trigger_config
from homeassistant.util.yaml import parse_yaml

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "blueprints/automation/state_announcement/v1/state_announcement.yaml"
BASELINE = "7eba54d"  # v1.1.1

LOCK = "lock.test_door"
SPEAKER = "media_player.test_speaker"
SPEAKER_1 = "media_player.test_speaker_1"
SPEAKER_2 = "media_player.test_speaker_2"
SPEAKER_3 = "media_player.test_speaker_3"
SPEAKER_GROUP = "media_player.test_speaker_group"
MONITORED_GROUP = "media_player.test_monitored_group"
SPEAKER_GROUP_B = "media_player.test_speaker_group_b"
TTS = "tts.test_tts"


def expand(text, inputs):
    blueprint = Blueprint(
        parse_yaml(text),
        schema=AUTOMATION_BLUEPRINT_SCHEMA,
        expected_domain="automation",
    )
    blueprint.validate()
    instance = {
        "id": "test_state_announcement",
        "alias": "Test state announcement",
        "use_blueprint": {"path": "test.yaml", "input": inputs},
    }
    bound = BlueprintInputs(blueprint, instance)
    bound.validate()
    return PLATFORM_SCHEMA(bound.async_substitute())


def _state(entity_id, state, attributes=None):
    return core.State(entity_id, state, attributes or {})


async def scenario(
    text,
    *,
    entity=LOCK,
    entity_attrs=None,
    from_state="locked",
    to_state="unlocked",
    state_a="unlocked",
    message_a="Door unlocked",
    state_b="locked",
    message_b="Door locked",
    media_player=None,
    speaker_states=None,
    play_on_speak=False,
    speaker_verify=None,
    speaker_verify_timeout=None,
    urgent_notifications=None,
    include_phone=True,
    check_conditions=True,
):
    if media_player is None:
        media_player = [SPEAKER]
    if speaker_states is None:
        speaker_states = {SPEAKER: ("idle", {})}

    with tempfile.TemporaryDirectory(prefix="state-announcement-runtime-") as config:
        hass = core.HomeAssistant(config)
        core._hass.hass = hass
        hass.config.time_zone = "UTC"
        loader.async_setup(hass)
        hass.config_entries = ConfigEntries(hass, {})
        await hass.config_entries.async_initialize()
        dr.async_setup(hass)
        await dr.async_load(hass, load_empty=True)
        await er.async_load(hass, load_empty=True)
        await lr.async_load(hass, load_empty=True)
        await trigger_helper.async_setup(hass)

        dreg = dr.async_get(hass)
        ereg = er.async_get(hass)

        entry = ConfigEntry(
            version=1,
            minor_version=1,
            domain="mobile_app",
            title="Test Phone",
            data={},
            source="user",
            unique_id="test_phone_1",
            discovery_keys={},
            options={},
            subentries_data=(),
        )
        hass.config_entries._entries[entry.entry_id] = entry
        phone_dev = dreg.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("mobile_app", "test_phone_1")},
            name="Test Phone",
        )
        phone_ent = ereg.async_get_or_create(
            "sensor",
            "mobile_app",
            "test_phone_1_battery",
            config_entry=entry,
            device_id=phone_dev.id,
        )
        entity_helper.entity_sources(hass)[phone_ent.entity_id] = {"domain": "mobile_app"}

        calls = []
        delayed_tasks = []

        @core.callback
        def tts_speak(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data)))
            if play_on_speak:
                async def start_playing():
                    await asyncio.sleep(0.05)
                    hass.states.async_set(SPEAKER, "playing")

                delayed_tasks.append(asyncio.create_task(start_playing()))

        @core.callback
        def notify_phone(call):
            calls.append((f"{call.domain}.{call.service}", dict(call.data)))

        hass.services.async_register("tts", "speak", tts_speak)
        hass.services.async_register("notify", "mobile_app_test_phone", notify_phone)

        hass.states.async_set(TTS, "unknown")
        entity_attributes = {"friendly_name": "Test Entity", **(entity_attrs or {})}
        hass.states.async_set(entity, to_state, entity_attributes)
        for mp_id, (mp_state, mp_attrs) in speaker_states.items():
            hass.states.async_set(mp_id, mp_state, mp_attrs)

        inputs = {
            "entity": entity,
            "state_a": state_a,
            "message_a": message_a,
            "state_b": state_b,
            "message_b": message_b,
            "tts_entity": TTS,
            "media_player": media_player,
        }
        if include_phone:
            inputs["notify_device"] = [phone_dev.id]
        if speaker_verify is not None:
            inputs["speaker_verify"] = speaker_verify
        if speaker_verify_timeout is not None:
            inputs["speaker_verify_timeout"] = speaker_verify_timeout
        if urgent_notifications is not None:
            inputs["urgent_notifications"] = urgent_notifications

        valid = expand(text, inputs)
        await async_validate_actions_config(hass, valid["actions"])
        await async_validate_trigger_config(hass, valid["triggers"])
        validated_conds = await condition_helper.async_validate_conditions_config(
            hass, valid.get("conditions", [])
        )

        trigger_data = {
            "trigger": {
                "id": "state_changed",
                "entity_id": entity,
                "from_state": _state(entity, from_state, entity_attributes),
                "to_state": _state(entity, to_state, entity_attributes),
            }
        }
        variables = dict(trigger_data)
        if "trigger_variables" in valid:
            variables = valid["trigger_variables"].async_render(hass, variables, limited=True)
        variables = valid["variables"].async_render(hass, variables)

        if check_conditions and validated_conds:
            cond_fn = await condition_helper.async_conditions_from_config(
                hass, validated_conds, logging.getLogger(__name__), "test_state_announcement"
            )
            assert cond_fn(variables), ("top-level conditions did not pass", variables)

        script = Script(
            hass,
            valid["actions"],
            "test_state_announcement",
            "automation",
            script_mode=valid["mode"],
            max_exceeded=valid["max_exceeded"],
        )

        started = hass.loop.time()
        try:
            await asyncio.wait_for(script.async_run(variables, core.Context()), timeout=15)
            elapsed = hass.loop.time() - started
            return calls, variables, valid, elapsed
        finally:
            for task in delayed_tasks:
                if not task.done():
                    task.cancel()
            if delayed_tasks:
                await asyncio.gather(*delayed_tasks, return_exceptions=True)
            await script.async_stop()
            await hass.async_stop()


def call_names(calls):
    return [name for name, _ in calls]


async def main():
    candidate = (ROOT / SOURCE).read_text()
    baseline = subprocess.check_output(["git", "show", f"{BASELINE}:{SOURCE}"], cwd=ROOT, text=True)
    count = 0

    # 1. Monitored entity == speaker -> no tts.speak, phones still sent (list & scalar, verify on).
    for label, mp_input in [("list", [SPEAKER]), ("scalar", SPEAKER)]:
        calls, variables, _, elapsed = await scenario(
            candidate,
            entity=SPEAKER,
            from_state="playing",
            to_state="idle",
            state_a="idle",
            message_a="Speaker idle",
            state_b="",
            message_b="",
            media_player=mp_input,
            speaker_states={SPEAKER: ("idle", {"friendly_name": "Test Speaker"})},
            speaker_verify=True,
            speaker_verify_timeout=3,
        )
        assert call_names(calls) == ["notify.mobile_app_test_phone"], (label, calls)
        assert variables["speaker_targets"] == [SPEAKER], variables["speaker_targets"]
        assert variables["speaker_self_target"] is True, variables
        assert elapsed < 1.0, ("verify wait should be skipped on self-trigger", elapsed)
        count += 1
        print("PASS monitored entity == speaker", label, call_names(calls), flush=True)

    # 2. Monitored entity == member of a speaker group -> no tts.speak, phones still sent.
    calls, variables, _, elapsed = await scenario(
        candidate,
        entity=SPEAKER_1,
        from_state="playing",
        to_state="idle",
        state_a="idle",
        message_a="Group member idle",
        state_b="",
        message_b="",
        media_player=[SPEAKER_GROUP],
        speaker_states={
            SPEAKER_GROUP: ("idle", {"entity_id": (SPEAKER_1, SPEAKER_2)}),
            SPEAKER_1: ("idle", {"friendly_name": "Test Speaker 1"}),
            SPEAKER_2: ("idle", {"friendly_name": "Test Speaker 2"}),
        },
        speaker_verify=True,
        speaker_verify_timeout=3,
    )
    assert call_names(calls) == ["notify.mobile_app_test_phone"], calls
    assert variables["speaker_targets"] == [SPEAKER_GROUP, SPEAKER_1, SPEAKER_2], variables[
        "speaker_targets"
    ]
    assert variables["speaker_self_target"] is True, variables
    assert elapsed < 1.0, ("verify wait should be skipped for group member", elapsed)
    count += 1
    print("PASS monitored entity == speaker group member", call_names(calls), flush=True)

    # 2b. Monitored group whose members include the target speaker -> no tts.speak, phone sent.
    calls, variables, _, elapsed = await scenario(
        candidate,
        entity=MONITORED_GROUP,
        entity_attrs={"entity_id": (SPEAKER, SPEAKER_2)},
        from_state="playing",
        to_state="idle",
        state_a="idle",
        message_a="Monitored group idle",
        state_b="",
        message_b="",
        media_player=[SPEAKER],
        speaker_states={
            SPEAKER: ("idle", {"friendly_name": "Test Speaker"}),
            SPEAKER_2: ("idle", {"friendly_name": "Test Speaker 2"}),
        },
        speaker_verify=True,
        speaker_verify_timeout=3,
    )
    assert call_names(calls) == ["notify.mobile_app_test_phone"], calls
    assert variables["monitored_targets"] == [MONITORED_GROUP, SPEAKER, SPEAKER_2], variables[
        "monitored_targets"
    ]
    assert variables["speaker_targets"] == [SPEAKER], variables["speaker_targets"]
    assert variables["speaker_self_target"] is True, variables
    assert elapsed < 1.0, ("verify wait should be skipped when monitored group includes speaker", elapsed)
    count += 1
    print("PASS monitored group includes speaker", call_names(calls), flush=True)

    # 2c. Monitored group A and speaker group B sharing one member -> no tts.speak, phone sent.
    calls, variables, _, elapsed = await scenario(
        candidate,
        entity=MONITORED_GROUP,
        entity_attrs={"entity_id": (SPEAKER_1, SPEAKER_2)},
        from_state="playing",
        to_state="idle",
        state_a="idle",
        message_a="Shared member group idle",
        state_b="",
        message_b="",
        media_player=[SPEAKER_GROUP_B],
        speaker_states={
            SPEAKER_GROUP_B: ("idle", {"entity_id": (SPEAKER_2, SPEAKER_3)}),
            SPEAKER_1: ("idle", {"friendly_name": "Test Speaker 1"}),
            SPEAKER_2: ("idle", {"friendly_name": "Test Speaker 2"}),
            SPEAKER_3: ("idle", {"friendly_name": "Test Speaker 3"}),
        },
        speaker_verify=True,
        speaker_verify_timeout=3,
    )
    assert call_names(calls) == ["notify.mobile_app_test_phone"], calls
    assert variables["monitored_targets"] == [MONITORED_GROUP, SPEAKER_1, SPEAKER_2], variables[
        "monitored_targets"
    ]
    assert variables["speaker_targets"] == [SPEAKER_GROUP_B, SPEAKER_2, SPEAKER_3], variables[
        "speaker_targets"
    ]
    assert variables["speaker_self_target"] is True, variables
    assert elapsed < 1.0, ("verify wait should be skipped when monitored and speaker groups share a member", elapsed)
    count += 1
    print("PASS monitored group and speaker group share member", call_names(calls), flush=True)

    # 3. Lock-style entity -> one speak, verify timeout -> one retry; and no retry when playing.
    calls, variables, valid, elapsed = await scenario(
        candidate,
        entity=LOCK,
        media_player=[SPEAKER],
        speaker_states={SPEAKER: ("idle", {})},
        play_on_speak=False,
        speaker_verify=True,
        speaker_verify_timeout=3,
    )
    assert call_names(calls) == ["tts.speak", "notify.mobile_app_test_phone", "tts.speak"], calls
    assert calls[0] == calls[2], ("retry tts.speak payload mismatch", calls[0], calls[2])
    assert 2.5 < elapsed < 5.0, ("expected 3s verify timeout", elapsed)
    assert valid["mode"] == "queued" and valid["max"] == 5 and valid["max_exceeded"] == "SILENT", (
        valid["mode"],
        valid["max"],
        valid["max_exceeded"],
    )
    count += 1
    print("PASS lock-style verify timeout -> one retry", call_names(calls), flush=True)

    calls, _, _, elapsed = await scenario(
        candidate,
        entity=LOCK,
        media_player=[SPEAKER],
        speaker_states={SPEAKER: ("idle", {})},
        play_on_speak=True,
        speaker_verify=True,
        speaker_verify_timeout=3,
    )
    assert call_names(calls) == ["tts.speak", "notify.mobile_app_test_phone"], calls
    assert elapsed < 1.5, ("playing speaker should finish without waiting full timeout", elapsed)
    count += 1
    print("PASS lock-style verify playing -> no retry", call_names(calls), flush=True)

    # 4. Defaults off -> payload equal to 1.1.1 keys (for omitted and explicit-false options).
    for label, extra in [
        ("omitted defaults", {}),
        ("explicit false", {"urgent_notifications": False, "speaker_verify": False}),
    ]:
        old_calls, _, _, _ = await scenario(baseline, entity=LOCK)
        new_calls, _, _, _ = await scenario(candidate, entity=LOCK, **extra)
        assert old_calls == new_calls, (label, old_calls, new_calls)
        notify_payload = new_calls[1][1]
        assert set(notify_payload["data"].keys()) == {
            "tag",
            "group",
            "channel",
            "clickAction",
            "url",
        }, notify_payload["data"]
        assert notify_payload["data"]["channel"] == "State announcements", notify_payload["data"]
        count += 1
        print("PASS 1.1.1 payload equivalence", label, call_names(new_calls), flush=True)

    # Bonus check: urgent_notifications=True adds urgent keys and urgent channel.
    calls, _, _, _ = await scenario(candidate, entity=LOCK, urgent_notifications=True)
    assert call_names(calls) == ["tts.speak", "notify.mobile_app_test_phone"], calls
    urgent_data = calls[1][1]["data"]
    assert urgent_data["channel"] == "State announcements (urgent)", urgent_data
    assert urgent_data["importance"] == "high"
    assert urgent_data["ttl"] == 0
    assert urgent_data["priority"] == "high"
    assert urgent_data["push"] == {"interruption-level": "time-sensitive"}
    count += 1
    print("PASS urgent phone payload", call_names(calls), flush=True)

    print(f"PASS {count} scenarios on HA runtime", flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.ERROR)
    asyncio.run(main())
