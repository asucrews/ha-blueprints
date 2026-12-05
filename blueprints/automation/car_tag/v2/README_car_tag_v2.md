# Car Tag v2

Author: asucrews. [Blueprint](car_tag.yaml), [changelog](CHANGELOG_car_tag.md).

A powered car beacon opens the garage on either a BLE group rising edge or its
ESPHome Node Status going online. The cover must be exactly `closed`; unavailable,
unknown, opening and open covers cannot pass. There is no person/location gate.
There is no close action or timer: use a separate garage auto-close automation.

## Use cases

- Arriving: whichever transport reports first opens the closed door.
- Leaving: starting the car in the garage also opens the closed door.
- Parked: power off near a garage receiver; tag loss marks the optional helper on.
- Left: power or reception is lost away from the garage; weak last RSSI marks it off.
- Reappearing while marked home still opens the door; detection never changes the helper.
- HA restart: `unknown` transitions never open. `unavailable` to `on` opens only
  when a configured HA uptime sensor proves HA has been up longer than the grace.

## Inputs

Required: `esphome_ble` (prefer one aggregate group per car), `garage_door_cover`.
`wifi_backup_entity` selects Node Status and is optional despite its compatibility
name: it is a primary open trigger, without waiting for BLE.

`open_debounce` defaults to zero for both transports. `loss_delay` defaults to five
seconds after the BLE group's on-to-off transition (in addition to firmware's 15s
presence timeout). Node Status on-to-off classifies immediately. Only explicit
on-to-off loss transitions classify; an unavailable transport does not.

`ha_uptime_sensor` is optional: select HA's start timestamp sensor, or a numeric
uptime sensor measured in **seconds**, never the car's uptime. `restart_grace`
defaults to 120 seconds and applies only to unavailable-to-on reconnects. An empty
or invalid sensor suppresses those reconnect opens. Off-to-on edges remain enabled
even during grace. Consequently a reconnect after grace can open a closed door
while a powered car is already present. To suppress all unavailable reconnects,
leave this input empty, accepting a missed arrival if no off-to-on edge occurs.
This guard cannot distinguish a real arrival from an ordinary off-to-on radio
reconnect; powered tags make both an open intent. BBP startup represented as
unknown is ignored, but an ordinary off-to-on group edge is still actionable.

`car_home` optionally selects a restoring input_boolean. `garage_rssi` optionally
lists garage BLE RSSI sensors. On loss, any numeric last value at or above
`rssi_threshold` (default -75 dBm) marks home; otherwise marks out. Empty sensors
or all invalid values mean out. These helpers are advisory, never an open gate.
RSSI sensors must retain their last numeric value after beacon loss. Values are
not persisted by this automation or aged out: receiver reconnects, old retained
values and radio fades can misclassify. Node offline may happen before BLE loss;
the later BLE loss can update the decision. This is an estimate, not occupancy proof.

`open_after` and `open_before` both at midnight disable time restrictions. Otherwise
the inclusive window supports midnight crossing, as in v1. `notify_target` is an
optional notification action such as `notify.mobile_app_phone`.

## Tuning and execution

Record RSSI in the parked position and on departure; tune the threshold for each
garage and transmitter power. Use only garage receivers. Near-continuous scanning
and 50ms advertisements improve detection opportunities; radio coexistence still
affects latency. The three-sample median smooths RSSI without delaying presence.

Queued mode preserves closely spaced loss/open events. Debounce is in the triggers,
so it does not block the queue. Each opening rechecks the actual cover state;
normally the second transport sees opening. If the cover delays reporting motion,
two idempotent open commands can occur. Queue overflow is silent (maximum ten).

## Migration from v1

Import v2 alongside v1 and change each automation's blueprint path. Keep the BLE
group, cover, and Node Status inputs. Remove `garage_door_status_entity`,
`garage_door_timer_helper`, `person_entity`, and `close_debounce`. Remove the old
open debounce override to get immediate opening. Add the optional HA uptime,
car-home helper and garage RSSI inputs. Leave time/notify unset to keep defaults.
Keep the separate door auto-close automation. Review reconnect behavior above
before enabling. Re-importing v1 does not migrate existing instances automatically.
