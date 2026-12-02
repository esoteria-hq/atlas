# The Rolodex reads a fixed list of sources

The Rolodex's readings read a fixed list: mail and calendar (Google, Microsoft), a CRM (any app on
the Connectors page's CRM shelf), the Mac's iMessage and documents, and Slack. The first four are
read back when connected and then each night; Slack is read each night only, never before the
day it was connected. Every other app (Linear, Notion, GitHub, a custom MCP server and the rest)
is never part of a first fill or a night's reading; chat, Compose and a routine still reach it
when the work needs it, and write what they learn about a person onto their page. The list is
`atlas.rolodex_sources`, and in a reading the app tools reach only a CRM.

The first version read every connection but Slack. On 2026-10-23 and 24 both live profiles had
Linear connected, which the reading had no tool to read: each first fill ended "Linear blocked"
and the next began a minute later, 760 times on one profile and 644 on the other, about $0.40 an
hour each and a log.md grown to 852 KB. So a first fill that got nowhere (every source owed as
far back as when it began, the Mac as it was) now waits a day before the next, unless a source is
connected or the Mac comes or goes.

This reverses the 2026-10-23 call to leave Slack out of the readings. Slack's limits still hold
(its history is read too slowly for an app outside its Marketplace to read years of it, and its
terms forbid keeping copies), so it is read from the day it was connected only, and its source
notes keep where, when and what was said in Atlas's words.

## Considered options

- **Every connection but a deny list** (as built). Rejected: each new app joined the readings
  whether or not a reading could read it or it held the user's relationships.
- **Every connection whose provider has a read tool in the reading.** Rejected: Notion and Linear
  could be read, but they mostly hold teammates and work, and the first fill's limit is better
  spent on mail, meetings and the CRM.
- **Slack back three years like mail.** Rejected: slow to read and against Slack's terms.

Superseded in part by `2026-10-30-the-rolodex-is-read-hourly-when-something-is-new.md`: after the read back, mail, calendar, the CRM and iMessage are read hourly when something is new; Slack stays once a day, in the day's reading.
