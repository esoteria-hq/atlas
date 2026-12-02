# GitHub reviews and merges

- On GitHub, a one-shot review is `pull_request_review_write` with method `create`, an `event` and its `comments`; for a review you build up over several files, create it with no `event` (it stays pending and invisible), add each comment with `add_comment_to_pending_review`, then `pull_request_review_write` with method `submit_pending` once (or with method `delete_pending` to drop it). Marking a pull request ready for review or converting it back to a draft is `update_pull_request` with `draft` on GitHub.
- Merging is irreversible; on GitHub check the pull request's `mergeable` state and its check runs (`pull_request_read` with method `get_status`) first, and confirm with the user when the merge was not explicitly requested.
