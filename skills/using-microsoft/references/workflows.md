# Microsoft 365 task procedures

## Files and Office

Resolve tenant/account, drive/item/workbook IDs and inspect current content. Discover supported Graph methods for the requested edit; keep document, workbook and presentation identities distinct.

## Mail, calendar and Teams

Use native mail/calendar tools where they fit; discover additional supported Graph operations for Teams and other products. Preserve conversation, event, team and channel IDs and separate private preparation from outbound actions.

### Teams Graph consent and troubleshooting

- **Tenant admin consent vs user consent**: Teams Graph scopes such as `Team.ReadBasic.All`, `ChannelMessage.Read.All` and `Chat.ReadWrite` frequently require organization-wide admin consent in Microsoft Entra rather than individual user consent.
- **Admin-blocked or conditional-access scopes**: if Graph refuses a Teams call because tenant admin consent is missing, the scope is blocked by tenant policy, or conditional access denies the session, do not retry the call or ask the user to reconnect in a loop. Reconnecting the same account cannot bypass a tenant policy or missing admin grant.
- **Clear escalation**: tell the user which exact scope or operation Microsoft refused and that a Microsoft 365 tenant administrator (Teams Administrator or Global Administrator, with any Privileged Identity Management role activated before consenting) needs to grant consent or review conditional access in Microsoft Entra. Include any Microsoft error code, trace ID or correlation ID returned so the admin can diagnose it.

## Shared resources

Teams membership, channel access, SharePoint site permissions and OneDrive item grants are separate permissions in Microsoft 365. Having access to a team, channel or chat does not grant access to its linked SharePoint library or OneDrive files, and vice versa. A missing permission is a limitation to repair, not a reason to reuse another account or an unrelated workaround.
