<p align="center">
  <img src="desktop/build/icon.png" alt="Atlas" width="112">
</p>

<h1 align="center">Atlas</h1>

<p align="center">
  <strong>The AI agent that gets to work before you ask.</strong>
</p>

<p align="center">
  Atlas reads your mail, calendar and apps, notices what needs doing, does the work, and brings
  you only what needs your yes. Free, open source, and running on your own computer.
</p>

<p align="center">
  <a href="https://esoteria.ai">Website</a> ·
  <a href="https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg">Download for Mac</a> ·
  <a href="https://github.com/esoteria-hq/atlas/releases">Releases</a> ·
  <a href="#get-atlas">Install</a> ·
  <a href="#what-atlas-does">Features</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

<p align="center">
  <img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue">
  <img alt="Runs on macOS, Linux, Windows and Docker" src="https://img.shields.io/badge/runs%20on-macOS%20%7C%20Linux%20%7C%20Windows%20%7C%20Docker-lightgrey">
  <img alt="69 connections" src="https://img.shields.io/badge/connections-69-brightgreen">
  <img alt="740 skills" src="https://img.shields.io/badge/skills-740-orange">
</p>

---

## What Atlas is

Most AI assistants wait for you to type. Atlas doesn't.

**You ask, it does.** Chat with Atlas and it does the work itself: research, replies, documents,
decks, spreadsheets, bookings, code. A status line says what it is doing while it works.

**It notices, it acts.** A new email, a Slack message or tomorrow's meeting wakes Atlas up, and
once an hour it goes over everything that can't tell it about a change. It prepares the work
privately, then brings you a card to approve, a document, or a finished result.

Atlas leans to action. It does what you have allowed, tells you what is worth knowing, and asks
only when the decision is yours. Everything waiting on you sits in one place, **Needs you**, as a
card you can approve, edit or dismiss.

It runs on your own computer, on the AI you choose, and keeps your data in a folder you own.

## Get Atlas

### Mac

**[Download Atlas for Mac](https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg)**
(Apple chip and Intel). Drag it to Applications and open it. Atlas sets itself up on your Mac,
connects Google, Microsoft and Slack in one click, and the app keeps itself up to date.

Prefer the terminal? This installs the same Atlas:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
```

### Linux

On x64 or arm64, the same command installs Atlas's engine as a service and the app as
`~/Applications/Atlas.AppImage`, with an entry in your apps menu:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash
```

Run it again to update; add `--uninstall` to remove Atlas.

### Atlas on another computer

Run Atlas on a Mac mini, a Linux box or a server you own and use it from your laptop. On that
computer, install with `--listen` and its address on your network or Tailscale:

```sh
curl -fsSL https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.sh | bash -s -- --listen 192.168.1.20 --no-app
```

On a Windows PC, pass `-Listen 192.168.1.20` to its installer ([self-hosting](docs/self-hosting.md)).

It prints a connect code. In the Atlas app on your laptop, paste it in **Settings → Where Atlas
runs**, or on Welcome under "Atlas already runs on another computer?". The code is the key to your
Atlas: keep it to yourself.

### Docker

Run Atlas on a home server, a NAS or a cloud machine, then connect the app from your own computer:

```sh
docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 \
  -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas
docker exec atlas atlas connect
```

Or with Docker Compose from a clone: `docker compose up -d && docker compose exec atlas atlas connect`.
Paste the code it prints in the app's **Settings → Where Atlas runs**.

### Windows

On Windows 10 or 11 on an Intel or AMD PC, or Windows 11 on an ARM PC, paste this in PowerShell
(not run as administrator). It installs Atlas's engine, its own Chrome, and the Atlas desktop app
for you alone, with no administrator rights, and starts the engine when you sign in:

```powershell
irm https://raw.githubusercontent.com/esoteria-hq/atlas/main/scripts/install.ps1 | iex
```

You can also download the Windows installer directly from
[GitHub Releases](https://github.com/esoteria-hq/atlas/releases) (or run from a clone with
`bun run --cwd desktop dev`, [CONTRIBUTING.md](CONTRIBUTING.md)). Pass `-NoApp` to install the
engine alone, or run the command again to update.

Installer flags, Atlas on another computer, Docker, updates and backups:
[Running Atlas yourself](docs/self-hosting.md).

### Choose your AI

Open **Settings → Language** and pick one:

- **Your Claude or ChatGPT plan.** Atlas runs on the subscription you already pay for.
- **An API key** from OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi or Gemini. On Gemini's free
  tier, Atlas costs nothing to run.
- **Your own model server**: Ollama, LM Studio, llama.cpp or vLLM, on your computer or your
  network.

## What Atlas does

**Needs you.** One list of everything waiting on you: drafts to send, actions to approve,
questions only you can answer, work that got stuck. Each is a card. Approve it and Atlas carries
it out.

**Proactive work.** Atlas watches the apps you connect. When something changes, it checks
whether it matters, does the preparation, and brings you the result instead of a notification.

**Chat.** Ask from Home or any chat. Atlas plans, uses its tools, and comes back to a chat by
itself when something it left unfinished comes due.

**Meetings.** A brief before each meeting. Atlas records the meeting, transcribes it on your
computer, and writes it up with the decisions made and who promised what.

**Calendar.** Your day at a glance. Atlas finds a time that works and sends the invites.

**Rolodex.** A page for every person and company you deal with, written from your mail, meetings
and files, kept up to date as things happen, with quick add, merge and search.

**Routines.** Describe work in plain words and Atlas does it on a schedule, at a set time, or
whenever an app tells it something happened.

**Make.** Decks, documents, spreadsheets, pictures and small tools, made on request. **Documents**
keeps everything Atlas has written for you.

**Its own browser.** Atlas browses in a Chrome profile of its own and can sign in, fill forms and
book things. **Take over** opens its window; **Hand back** returns control.

**Coding jobs.** Point Atlas at a repository. It works on its own copy and opens a pull request
when the job is done.

**Purchases.** Atlas can buy what you approve, and nothing moves without your Approve and your
passkey.

**Compose and Dictate** (Mac). Two keys that work in every app: one asks Atlas, one types what you
say.

**What Atlas knows.** Everything Atlas remembers about you, in one place to search, add to, edit or
forget.

**Light and Dark mode.** Switch between System, Light and Dark appearance in **Settings →
Appearance**.

## Works with your tools

**69 connections**, plus any remote HTTP or local command (`stdio`) MCP server you add yourself.

| | |
|---|---|
| **Mail and calendar** | Google, Microsoft 365, Calendly |
| **Chat** | Slack |
| **CRM** | HubSpot, Salesforce, Pipedrive, Attio, Close, folk, Streak, Copper, Nutshell, Microsoft Dataverse, Zoho CRM |
| **Docs and design** | Figma, Notion, Dropbox, Gamma, Canva, Miro, Glean |
| **Projects** | Atlassian, Asana, monday.com, ClickUp, Todoist, Airtable, Zoho Desk |
| **Code** | GitHub, Linear |
| **Finance** | Stripe, Link, QuickBooks, Xero, Ramp, Brex, Mercury, Expensify, Navan, Zoho Books |
| **Outreach** | Instantly, Mailgun, AgentMail, Twilio, WhatsApp Business |
| **Finding people** | Apollo, Hunter, Prospeo, RocketReach, Anymail Finder, Findymail, SignalHire, Tomba, Icypeas |
| **Research** | Reddit, X, YouTube, Firecrawl, Exa, Apify, Bright Data, Clay, Coresignal, TheirStack, Store Leads, ScrapeCreators, Xquik |
| **Automation** | n8n |

You decide what Atlas may do with each action in each app: Always allow, Auto-review, Needs
approval, or Off.

## 740 skills

A skill is a written playbook Atlas follows for one kind of work. Atlas ships with 740 of them and
picks the right one for the job:

- **Sales**: qualify a lead, build a competitor battlecard, score a sales call, update the CRM,
  write cold outreach.
- **Marketing**: plan a launch, review ads, build campaign shells, watch a competitor's site.
- **Finance**: forecast cash, answer a spend question, review a contract.
- **Hiring**: prepare an interviewer's packet, draft candidate messages, track the pipeline.
- **Design and engineering**: turn a Figma design into code, babysit a pull request, fix CI.
- **Everyday life**: book a flight, order groceries, search for a home, track your fitness.
- **Your apps**: how to get the most out of HubSpot, Figma, Canva, Atlassian, Glean, Airtable and
  more.

Browse, enable, disable or add your own skills in **Settings → Skills**, or ask Atlas in chat to
turn a workflow into a reusable skill.

## Private and safe by design

- **Runs on your computer.** Your chats, Rolodex and settings live in `~/.atlas`. Your AI
  provider sees what it answers; each app sees what Atlas does in it.
- **No telemetry.** Atlas sends nothing about you or your usage to Esoteria.
- **A Vault for secrets.** Passwords and keys are sealed with a key only you hold.
- **Limits no setting can lift.** Payments need your Approve and your passkey. Deletes, access
  changes, and messages to many people or with attachments always wait for your yes.
- **Every run is on the record.** `atlas trace` shows what started a run, every model call, and
  every tool Atlas used.
- **Yours to delete.** Disconnect an app and delete what Atlas read from it, forget everything,
  or remove Atlas with all its data: [Delete your data](docs/delete-your-data.md).

## How it's built

A Python engine runs on your computer and does the work. An Electron app for Mac, Linux and
Windows is where you work with it. Atlas browses in a Chrome profile of its own, and everything it
keeps sits in a local SQLite profile.

The parts where a mistake would cost the most are proven with formal models in TLA+ and Lean
([`formal/`](formal)): a card can't send twice or go out after you said no, a purchase can't be
paid twice, and a paused routine can't run.

## Feedback and contributing

- **Found a bug?** In Atlas, choose **Help → Save a debug report…** (on Linux and Windows, from
  the tray menu) and attach the file to a
  [bug report](https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml). Issues
  are public, so read the report first and remove anything private.
- **Have an idea or a question?** [Open an issue](https://github.com/esoteria-hq/atlas/issues/new).
- **Want to contribute?** [CONTRIBUTING.md](CONTRIBUTING.md) takes you from a fresh clone to a
  passing check and an Atlas of your own. Run `scripts/check changed` before you open a pull
  request, and say in it what you tried in the running app.

Building from source works on Mac, Linux and Windows. Only Esoteria can build the signed Mac
download, which is what connects Google, Microsoft and Slack in one click. A build of your own
connects them through an app you register with each provider, and **Connectors** shows you how.

## License

Esoteria licenses its own Atlas code and documentation under the [Apache License, Version 2.0](LICENSE).
Third-party material retains its own terms. See [third-party notices](THIRD_PARTY_NOTICES.md)
and the notices accompanying individual files. See [NOTICE](NOTICE) for Atlas trademarks.
