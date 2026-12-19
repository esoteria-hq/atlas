# Instagram task procedures

## Account, media, insights, and comment reads

1. Call `SearchAppActions` with `app="instagram"` to confirm exact action schemas.
2. Call `get_account`, `list_media`, `get_media`, `list_stories`, `get_media_insights`, and `list_comments` to gather profile, engagement, and audience context.

## Approval-gated writes

1. Inspect the target media or comment before proposing a public post or reply.
2. Before running `publish_media` or `reply_to_comment`, present exact media URLs, captions, comment IDs, and reply text through Atlas's action review and wait for explicit user approval.
