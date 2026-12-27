# Restart Hook Test (v1.0.0)

Script blueprint (`domain: script`) that exercises the Restart Hooks integration's hook contract: it writes one log line with the variables the integration passes, sleeps a configurable time, then returns `{"ok": ...}`.

## Files

- [`restart_hook_test.yaml`](restart_hook_test.yaml) (`v1.0.0`, min HA `2026.12.1`)
- [`CHANGELOG_restart_hook_test.md`](CHANGELOG_restart_hook_test.md)

## How It Works

1. Copies the `label`, `delay_seconds` and `succeed` inputs into script variables.
2. Calls `system_log.write` (level `warning`, logger `restart_hooks.test`) with a one-line message holding the label and the hook variables `reason`, `clean` and `previous_version` (each `n/a` when the run has none, as with pre-restart hooks).
3. Sleeps `delay_seconds` (`0` confirms at once).
4. Ends with `stop` + `response_variable` returning `{"ok": succeed}`.

## Standards Notes

- `mode: parallel` (`max_exceeded: silent`): the integration serializes hook calls, so this only affects overlapping manual runs, which proceed instead of queueing behind a sleeping test run.
- Controls & Gating (`automation_override`, `blocking_entities`, `extra_conditions`, `respect_others`) are omitted because this script acts on no devices; it only writes a log line, sleeps, and confirms.
- Manual runs (Run from the UI) work: with no hook variables the log line shows `n/a` throughout and the script confirms `{"ok": succeed}`.
