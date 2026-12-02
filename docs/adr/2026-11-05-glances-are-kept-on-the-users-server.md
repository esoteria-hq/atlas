# Glances are kept on the user's server

A Glance, the text of the Mac's front window, is sent to the user's profile on the server and kept
there for 90 days, not kept on the Mac for the engine to ask for. The Rolodex reading and the memory
upkeep run on the server every hour, and the Round already leaves the Mac out because it may be
asleep; Glances kept on the Mac would reach none of them while the lid is shut. Minimi, the one
product we found that reads the screen continuously, also sends every capture to its server.

The Mac decides what leaves it: password fields, private windows and the built-in list (password
managers, banks, payroll, health, sign-in pages) are dropped before a Glance is sent. So is a
mail page of an app Atlas can connect (Gmail, Outlook on the web but for its calendar) unless its
title or address names an account the user connected on that app and no other address: a mailbox
that doesn't show which account it is counts as not connected, so a mailbox the user never
connected, open in a tab, never reaches the server (ESO-240). Mail apps are held to the same rule as
a group: a window of one goes only when it names a Google or Microsoft account the user connected
and no other address. A Mac mail app, which has no address, is known by its bundle id, and a mail
site that is no app Atlas connects by its host, so the next mail app is one more entry in the list
(ESO-567, ESO-572). In Apple Mail and Outlook for Mac the account is named by a mailbox window's
title alone, since a message opened in its own window is titled by its subject (ESO-571). Atlas
reads the user's own accounts through their connections anyway. Any other page of an app Atlas can
connect (`atlas/app_sites.py`'s `APP_SITES`) goes, as before ESO-240, unless its address clearly
names another account (decision B, Vivek, 2026-11-27; ESO-580): a workspace the user didn't connect
on that app (Slack's team id or workspace host, HubSpot's portal id, ESO-566; Linear's workspace
key, ESO-568), or an address the page carries as its account (Google's `authuser=` or
`/u/<address>/`, Microsoft's `login_hint=`) that isn't connected there. An address in its title or
text never counts, since CRM, calendar and document pages show other people's; a page with no sign
goes, GitHub's included, whose owner is whose repository it is, and so does a page of an app the
user connected nothing of. Glances wait in an outbox file on the Mac while the server can't be
reached and are sent until the server confirms them, as meeting audio is. They are stored like chat
messages, unsealed, so keyword search works; Forget, Forget everything and export include them.

## Considered options

- **Keep Glances on the Mac and let the engine ask for them over the device line**, as Minimi's
  server agent asks its Mac. Rejected: nothing hourly could read them while the Mac sleeps, and the
  device line has no push today either way.
- **Seal Glance text with the Vault key.** Not now: keyword search over sealed text needs its own
  design. It can follow if Glances need more than chat messages get.
