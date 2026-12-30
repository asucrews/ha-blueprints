
# smart_bulb_mode_keeper/

Smart Bulb Mode Keeper blueprint.

## Current version

**v1** — see [`v1/README_smart_bulb_mode_keeper_v1.md`](v1/README_smart_bulb_mode_keeper_v1.md)

## Summary

Keeps one Z-Wave wall switch (Inovelli VZW31-SN or Zooz ZEN71) in smart bulb mode (SBM). When the switch's mode select stays out of SBM, it writes SBM back through the select, then puts each bulb back in the on/off state it had before. One automation per switch. It waits for busy entities such as the restart pre/post scripts, pings a dead node, retries the write, leaves bulbs that someone commanded on purpose alone, and reports failures in a per-switch persistent notification.
