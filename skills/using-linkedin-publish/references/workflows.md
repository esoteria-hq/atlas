# LinkedIn Publishing task procedures

## Publish a personal or company post

1. Call `get_me` to read the signed-in member's `sub` and construct `author: "urn:li:person:<sub>"`.
2. For a company page post, call `list_organizations` first to verify an approved `urn:li:organization:<id>` role.
3. For a multi-slide PDF carousel, call `initialize_document_upload` with `{"initializeUploadRequest": {"owner": "<author URN>"}}` to obtain the upload URL and document URN.
4. Call `create_post` with `author`, `commentary`, `visibility`, `distribution: {"feedDistribution": "MAIN_FEED"}`, `lifecycleState: "PUBLISHED"`, and optional `content`. Atlas holds `create_post` behind an approval card before publishing.
