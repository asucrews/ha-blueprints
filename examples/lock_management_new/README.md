# Auto Lock Door When Closed Examples

Blueprint source:
- `blueprints/automation/lock_management_new/v1/lock_management_new.yaml`

Files:
- `side_door_automation.yaml` — generic automation instance for a smart lock, door contact sensor, and `timer` helper.

Prerequisite helper (YAML example, or create a Timer helper in the UI):

```yaml
timer:
  side_door_auto_lock:
    name: Side Door Auto Lock
    duration: "00:05:00"
```

How to use:
1. Create the `timer` helper in Home Assistant.
2. Copy `side_door_automation.yaml` into your Home Assistant automations configuration (or create an automation from `Auto Lock Door When Closed (0.1.1)` in the UI).
3. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import) and replace the placeholder entity IDs with your own lock, door contact sensor, and timer helper.
