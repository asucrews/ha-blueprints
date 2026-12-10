# car_tag/

BLE car tag garage door automation.

## Current version

**v2** (current, 2.1.1) — see [`v2/README_car_tag_v2.md`](v2/README_car_tag_v2.md): dual primary open triggers, restart guard and optional parking estimate; no close timer.

**v1** (legacy, 1.7.1) — see [`v1/README_car_tag_v1.md`](v1/README_car_tag_v1.md)

## Summary

Automates garage door opening from a BLE iBeacon car tag wired to the car's ignition. In v2 either the BLE group or the tag node's Node Status coming on opens the closed door; there is no close timer. In v1 the rising edge (car on) opens the door, the falling edge (car off) starts the auto-close timer, and a WiFi backup trigger catches missed BLE edges when the car tag's own ESPHome node (not the garage BLE scanner) was temporarily offline.
