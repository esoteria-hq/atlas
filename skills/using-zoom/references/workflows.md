# Zoom task procedures

## Meetings, recordings, summaries, and attendance reads

1. Call `SearchAppActions` with `app="zoom"` to confirm exact action schemas.
2. Call `get_current_user`, `list_meetings`, and `get_meeting` to review meeting schedules and IDs.
3. Call `list_recordings`, `get_meeting_summary`, and `list_past_participants` for cloud recordings, AI summaries, and attendance lists.

## Approval-gated writes

1. Read the current meeting details with `get_meeting` before proposing an update.
2. Before running `create_meeting` or `update_meeting`, present the exact meeting ID, topic, start time, and changes through Atlas's action review and wait for explicit user approval.
3. Never attempt to delete meetings or recordings through Atlas.
