# hair_ceiling_fan_send/

HAIR Ceiling Fan Send script blueprint.

## Current version

**v1 (`1.0.1`)** — see [`v1/README_hair_ceiling_fan_send_v1.md`](v1/README_hair_ceiling_fan_send_v1.md)

## Summary

Sends a HAIR (Home Assistant IR/RF) ceiling fan or fan-light button press on a main RF transmitter, falling back to an optional backup transmitter when the main board is offline or has no button configured for that command, and returning `{sent: true|false, remote: "main"|"backup"|null}` to callers.
