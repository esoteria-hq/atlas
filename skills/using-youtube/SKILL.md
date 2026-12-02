---
name: using-youtube
description: "When the user wants YouTube research beyond one quick lookup: finding videos or channels on a topic, going through a playlist, reading a video's comments, or a transcript; searches use the YouTube quota, read this before your first YouTube step."
---

# Using YouTube Data API

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches YouTube Data API through YouTube Data API v3. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use SearchYouTube, ReadYouTubeItem, ListYouTubePlaylistVideos and ListYouTubeComments. Pass video/channel/playlist IDs rather than treating them interchangeably. Search consumes project quota. ReadYouTubeTranscript uses a separate eligible provider; a YouTube API key alone does not grant transcripts.

Read references/workflows.md for the task procedure. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page or job handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative
receipt before claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature,
rate limit and temporary failure. Reconnecting does not repair a missing vendor app scope or
resource share by itself. Existing review, Compose and routine-source rules remain authoritative.
