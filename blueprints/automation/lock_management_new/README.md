# lock_management_new/

Auto Lock Door When Closed blueprint.

## Current version

**v1** — see [`v1/README_lock_management_new_v1.md`](v1/README_lock_management_new_v1.md)

## Summary

Automatically locks a door 5 seconds after it is unlocked when the door contact sensor reports closed (`off`), or starts a configurable `timer` helper when the door is open (`on`) and re-checks when the timer finishes until the door is closed. Requires one `timer` helper entity per door.
