# Okta task procedures

## Audit idle SaaS seats (60+ days inactive)

1. Call `list_apps` with `q` or `filter` to locate target vendor apps (such as Figma, Notion, or DocuSign) and record each `id`.
2. Call `list_app_users` for each `appId` (paginating with `after`) to enumerate assigned seats.
3. Call `list_users` (paginating with `after`) and compare each user's top-level `lastLogin` ISO-8601 timestamp against the inactivity cutoff (`null` means never logged in).
4. When verifying recent SSO usage for borderline accounts, call `list_logs` with `since` and `filter='eventType eq "user.authentication.sso"'`.
5. Stage a summary or approval card for the user's IT owner rather than attempting any write or deactivation in Okta.
