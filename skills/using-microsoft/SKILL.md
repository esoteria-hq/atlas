---
name: using-microsoft
description: "When the user wants Microsoft 365 work beyond one quick read: editing a Word, Excel or PowerPoint file in OneDrive, moving or sharing files, Teams channels and messages, SharePoint, or working through many Outlook emails or Calendar events, read this before your first Microsoft step."
---

# Using Microsoft 365

Load using-connected-apps for account selection, permission, pagination and outcome rules.
Atlas reaches Microsoft 365 through Direct Microsoft Graph using Atlas-managed OAuth. The existing connection supplies authentication;
do not install another client or collect credentials to follow a source skill.

## Supported work

Use the email and calendar tools (SearchEmailThreads, ListCalendarEvents and the rest), FindContacts and SearchConnectedFiles, ReadConnectedFile and UploadFile for supported jobs. Discover additional methods with SearchMicrosoftMethods and RunMicrosoftMethod. Use the discovered Graph identifiers, parameters and body; tenant admin consent and mailbox, Teams and file product grants can differ.

Read references/workflows.md for the task procedure, including Teams Graph consent and permission boundaries. Discover the exact operation schema before
calling it and select the requested account. Describe missing capabilities honestly; guidance
cannot add a tool, grant or plan feature. Only tools offered in this run may execute.

## Results and repair

Keep native IDs, source/account identity, timestamps and any next-page or job handles. Separate
complete, partial and empty results. Read back a changed target or retain an authoritative
receipt before claiming completion. An uncertain write requires reconciliation before retry.

Use the returned distinction between reconnect, missing permissions, unavailable feature,
rate limit and temporary failure. Reconnecting does not repair a missing vendor app scope,
tenant admin block, conditional-access refusal or resource share by itself. When Microsoft blocks
a Teams Graph scope (such as `Team.ReadBasic.All`, `ChannelMessage.Read.All` or `Chat.ReadWrite`)
for admin consent or conditional access, do not retry in a loop: report the exact scope and error
so a Microsoft 365 tenant admin can grant consent in Microsoft Entra. Existing review, Compose
and routine-source rules remain authoritative.
