---
name: using-instagram
description: "When the user wants to inspect an Instagram Business account, published media, post insights, comments, stories, or publish posts and reply to comments, read this before your first Instagram step."
requires_tools: [SearchAppActions, RunAppAction]
---

# Instagram

Use `SearchAppActions` with `app="instagram"` for exact action schemas and `RunAppAction` against the user's connected Instagram Business account. Never ask for a Meta or Instagram Graph API token in chat.

## Common workflows

1. **Account and media review:** Call `get_account`, `list_media`, `get_media`, and `list_stories` to inspect profile stats, recent posts, captions, and active stories.
2. **Performance insights:** Call `get_media_insights` with `media_id` and requested `metric` names (such as `impressions,reach,saved,likes,comments,shares`) to evaluate engagement.
3. **Community management:** Call `list_comments` to review audience comments on a media post.
4. **Approved publishing and replies:** Use `publish_media` or `reply_to_comment` only when the user explicitly requests publishing or replying; every write is public and runs behind an approval card.

## Boundaries

- Reads run immediately without approval.
- Writes (`publish_media`, `reply_to_comment`) are publicly visible on Instagram and always require explicit user approval before running.
