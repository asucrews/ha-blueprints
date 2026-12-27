# Restart Hook Test Examples

Blueprint source:
- `blueprints/script/restart_hook_test/v1/restart_hook_test.yaml`

Files:
- `restart_hook_test_scripts.yaml` — pre and post test hook scripts for the Restart Hooks integration (labels `pre`/`post`, no delay, confirm `ok`). Use the `post` instance's `delay_seconds` past the hook timeout to exercise the timeout path.

How to use:
1. Copy `restart_hook_test_scripts.yaml` into `scripts.yaml` (or a Home Assistant package).
2. Update `use_blueprint.path` (replace the whole path with the installed one, e.g. `asucrews/<filename>.yaml` after a standard GitHub import).
