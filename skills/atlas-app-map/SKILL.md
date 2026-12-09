---
name: atlas-app-map
description: "Read this before telling the user where something is in the Atlas app, or how to reach a setting, page or button in it: the surfaces of the app's map, which ReadUiMap looks up."
requires_tools:
  - ReadUiMap
---

# Where things are in the Atlas app

When the user asks where something is in Atlas, how to change a setting, or how to get to a page,
look it up with `ReadUiMap` before answering. Never describe a path from memory: the map is the app as
it is drawn now. Answer with the path in words ("Settings › Vault › Add a login") and, when the
row has one, its link as a markdown link, such as
`[Settings › Vault › Add a login](#atlas/settings/vault/add-login)`, which opens that page
or Settings section in the app, scrolled to the row and marked for a moment. A row inside one item
(a connector's sheet, one routine) links to its page; say the rest of the path in words.

Call `ReadUiMap` with a surface id below; add `item` (a row's anchor or label) for one row. If it
answers with the valid ids, pick one of them; if it answers with the closest row, say it is the
closest match. If the map has nothing for what was asked, say so plainly rather than guess.

The website has no Voice and keys, This Mac or Updates sections; Windows has every surface but
This Mac.

## Surfaces

- `sidebar`: the column on the left: Search or ask (⌘K), the pages, the chats, What Atlas did,
  Connectors, Settings, folding it.
- `home`: Home: asking Atlas, and what is holding Atlas's work up.
- `needs-you`: Needs you: every card waiting on the user.
- `chat`: a chat: the message box, Stop, the Cloud computer entry beside its title, and the card
  for a step Atlas asks of the user on its cloud computer.
- `side-pane`: the pane beside a chat: the Screen (Take over, Hand back) and file previews.
- `calendar`: Calendar.
- `rolodex`: Rolodex: finding someone.
- `routines`: Routines: the user's routines, templates, suggestions, and the morning brief's switch
  and time on its own row.
- `connectors`: Connectors: connected accounts, adding apps, each account's Actions (Always allow,
  Auto-review, Needs approval, Drafts off), Disconnect, custom MCP connections, Monitoring.
- `settings/account`: Settings › Account: name, email, on the website the browser's
  notifications, mailboxes, devices, sign out, delete the account.
- `settings/reach`: Settings › Auto-review: what Atlas can do without asking: the user's rules,
  what always asks, texts (Text anyone without asking, People Atlas can text without asking), apps
  on the Mac.
- `settings/bringing`: Settings › What Atlas brings you: how much Atlas brings (Quiet, Balanced,
  Eager), the hours and the number a day it may write first, standing checks, the user's
  Preferences, what Atlas noticed (Remove, Correct) and this week with Undo.
- `settings/keys`: Settings › Voice and keys: the two keys, microphone, Sounds, the capsule in
  recordings, open at login.
- `settings/billing`: Settings › Billing: plan, Atlas balance and its history, card, invoices,
  cancelling. Not on a self-hosted Atlas, which has no plan or balance.
- `settings/invite`: Settings › Invite: the user's invite link as a QR code and a link to copy,
  its places left, On your phone (Put it on my phone shows a code that opens the invite's phone
  page, its QR filling the phone's screen with no sign-in; Email it to me emails that page), who
  joined and whether their free week started. Not on a self-hosted Atlas.
- `settings/model`: Settings › Language: whose AI Atlas runs on: Atlas's or the user's own key, and
  on a self-hosted Atlas the user's Claude or ChatGPT plan.
- `settings/speech`: Settings › Speech: what Atlas hears the user with (free local models on this
  computer by default, or cloud services with the user's own key).
- `settings/search`: Settings › Search (a self-hosted Atlas): where Atlas searches the web and
  reads pages: DuckDuckGo in Atlas's own browser for free, or the user's own key for Tavily,
  Perplexity, Exa, Brave Search or Firecrawl.
- `settings/image`: Settings › Image: who makes Atlas's pictures, each provider on the user's own
  key; with nobody set up, Atlas makes none.
- `settings/coding`: Settings › Coding: default coding harness (Atlas's OpenCode, Pi, or custom
  open-source ACP harnesses) and ACP harness configuration.
- `settings/skills`: Settings › Skills: installed bundled and personal skills, enable/disable,
  inspect, import, and remove.
- `settings/vault`: Settings › Vault: saved logins, addresses, phones and people, secrets.
- `settings/privacy`: Settings › Privacy: what Atlas knows and did, export, forget everything,
  Glances on a Mac.
- `settings/permissions`: Settings › This Mac (a Mac): every permission macOS gives Atlas and the
  apps it asks for (Contacts, Notes, Mail, Messages).
- `settings/where`: Settings › Where Atlas runs (the desktop app): which computer Atlas runs on,
  connecting to Atlas on another computer by its connect code, and Use this Mac.
- `settings/updates`: Settings › Updates.
- `settings/tellUs`: Settings › Tell us: send a short note to the Atlas team.
- `what-atlas-knows`: What Atlas knows: memory.
- `what-atlas-did`: Activity: everything Atlas did.
- `documents`: Documents.
