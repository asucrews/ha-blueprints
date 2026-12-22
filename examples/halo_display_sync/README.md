# Halo Display Sync Examples

Blueprint source:
- `blueprints/automation/halo_display_sync/v1/halo_display_sync.yaml`

Files:
- `example_halo_display_sync_automation.yaml` — one automation instance using placeholder entities.

How to use:
1. Copy `example_halo_display_sync_automation.yaml` into your automations. Replace the WHOLE `use_blueprint.path` with the installed path (for a standard GitHub import: `asucrews/halo_display_sync.yaml`), and replace the placeholder entities.
2. Create one automation instance per display device. Leave `online_entity`, `night_mode_select`, and `dim_entity` empty if your device does not use them.
