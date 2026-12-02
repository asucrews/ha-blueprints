# state_announcement/

State Announcement blueprint.

## Current version

**v1** — see [`v1/README_state_announcement_v1.md`](v1/README_state_announcement_v1.md)

## Summary

Speaks a configured TTS message via `tts.speak` when a monitored entity (any domain) enters State A or an optional State B, ignoring transitions from `unavailable` or `unknown` so restarts do not speak, with optional extra conditions (such as quiet hours or presence gates).
