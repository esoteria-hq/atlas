<p align="center">
  <a href="https://esoteria.ai">
    <img src="desktop/build/icon.png" alt="Atlas" width="104">
  </a>
</p>

<h1 align="center">Atlas</h1>

<p align="center">
  <strong>The AI agent that gets to work before you ask.</strong>
</p>

<p align="center">
  Atlas reads your mail, calendar and apps, notices what needs doing, does the work, and brings
  you only what needs your yes. Free, open source, and running on your own computer - no esoteria
  account required.
</p>

<p align="center">
  <a href="https://esoteria.ai/install"><strong>Download</strong></a> ·
  <a href="https://esoteria.ai">Website</a> ·
  <a href="#install">Install</a> ·
  <a href="#what-atlas-does">Features</a> ·
  <a href="#documentation">Docs</a> ·
  <a href="https://github.com/esoteria-hq/atlas/releases">Releases</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

<p align="center">
  <a href="https://github.com/esoteria-hq/atlas"><img alt="GitHub stars" src="https://img.shields.io/github/stars/esoteria-hq/atlas?style=flat&label=stars"></a>
  <a href="LICENSE"><img alt="License: Apache 2.0" src="https://img.shields.io/badge/license-Apache%202.0-blue"></a>
  <a href="#install"><img alt="Runs on macOS, Windows, Linux and Docker" src="https://img.shields.io/badge/runs%20on-macOS%20%7C%20Windows%20%7C%20Linux%20%7C%20Docker-lightgrey"></a>
  <a href="#works-with-your-tools"><img alt="69 connections" src="https://img.shields.io/badge/connections-69-brightgreen"></a>
  <a href="#skills"><img alt="740+ skills" src="https://img.shields.io/badge/skills-740%2B-orange"></a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/hero-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/media/hero-light.png">
    <img src="docs/media/hero-light.png" alt="Atlas desktop workspace showing prepared work waiting in Needs you" width="100%">
  </picture>
</p>

<p align="center">
  <sub>Prepared work waits in <strong>Needs you</strong> until you approve, edit, or dismiss it.</sub>
</p>

<!-- Video walkthrough: upload atlas-before-you-ask-28s-github.mp4 to GitHub and paste the user-attachments URL here. -->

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

## See Atlas in action

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/media/feature-needs-you.png" alt="Needs you card waiting for approval before sending" width="100%">
      <p><strong>Stops at Send in Needs you.</strong> Atlas prepares emails, claims, and actions privately. Approve with a click or <strong>Option + Space</strong> before anything goes out.</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/media/feature-meetings.png" alt="Calendar view recording a meeting locally without bots alongside a Routine" width="100%">
      <p><strong>Meetings without bots and Routines.</strong> Atlas records calls on your computer with zero meeting bots, writes briefs, and runs recurring workflows on schedule.</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="docs/media/feature-sales.png" alt="Sales view tracking stalled deals and pipeline follow-ups" width="100%">
      <p><strong>Proactive CRM and follow-ups.</strong> Atlas tracks deals across HubSpot, Salesforce, and your inbox, then drafts signal-backed replies for your review.</p>
    </td>
    <td width="50%" valign="top">
      <img src="docs/media/feature-make.png" alt="Make view showing generated sites, calculators, and brand tokens" width="100%">
      <p><strong>Make sites, decks, and tools.</strong> Ask Atlas to build pages, decks, and calculators in your own look from live data, saved in <strong>Documents</strong>.</p>
    </td>
  </tr>
</table>

## Install

Download from [esoteria.ai/install](https://esoteria.ai/install) or pick your platform below:

| Platform | Install |
| --- | --- |
| **macOS** (Apple Silicon & Intel) | [Download Atlas-latest.dmg](https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg) or `curl -fsSL https://esoteria.ai/install.sh \| bash` |
| **Windows** (10/11 x64 & ARM64) | `irm https://esoteria.ai/install.ps1 \| iex` (PowerShell) |
| **Linux** (x64 & ARM64) | `curl -fsSL https://esoteria.ai/install.sh \| bash` |
| **Docker / Remote** | `ghcr.io/esoteria-hq/atlas` · see [Docker](#docker) or [Atlas on another computer](#atlas-on-another-computer) |

### macOS

**[Download Atlas for Mac](https://downloads.esoteria.ai/atlas/stable/darwin/universal/Atlas-latest.dmg)**
(Apple chip and Intel). Drag it to Applications and open it. Atlas sets itself up on your Mac,
connects Google, Microsoft and Slack in one click, and keeps itself up to date.

Prefer the terminal? This installs the same Atlas:

```sh
curl -fsSL https://esoteria.ai/install.sh | bash
```

### Windows

On Windows 10 or 11 on an Intel or AMD PC, or Windows 11 on an ARM PC, paste this in PowerShell
(not run as administrator). It installs Atlas's engine, its own Chrome, and the Atlas desktop app
for you alone, with no administrator rights, and starts the engine when you sign in:

```powershell
irm https://esoteria.ai/install.ps1 | iex
```

You can also grab desktop installers from
[GitHub Releases](https://github.com/esoteria-hq/atlas/releases) (or run from a clone with
`bun run --cwd desktop dev`, see [CONTRIBUTING.md](CONTRIBUTING.md)). Pass `-NoApp` to install the
engine alone, or run the command again to update.

### Linux

On x64 or ARM64, this installs Atlas's engine as a service and the app as
`~/Applications/Atlas.AppImage`, with an entry in your apps menu:

```sh
curl -fsSL https://esoteria.ai/install.sh | bash
```

Run it again to update; add `--uninstall` to remove Atlas.

### Docker

Run Atlas on a home server, a NAS or a cloud machine, then connect the app from your own computer:

```sh
docker run -d --name atlas --restart unless-stopped --cap-add=SYS_ADMIN --stop-timeout 120 \
  -p 127.0.0.1:8700:8700 -v atlas-data:/data ghcr.io/esoteria-hq/atlas
docker exec atlas atlas connect
```

Or with Docker Compose from a clone: `docker compose up -d && docker compose exec atlas atlas connect`.
Paste the code it prints in the app's **Settings → Where Atlas runs**.

### Atlas on another computer

Run Atlas on a Mac mini, a Linux box or a server you own and use it from your laptop. On that
computer, install with `--listen` and its address on your network or Tailscale:

```sh
curl -fsSL https://esoteria.ai/install.sh | bash -s -- --listen 192.168.1.20 --no-app
```

On a Windows PC, pass `-Listen 192.168.1.20` to its installer ([Running Atlas yourself](docs/self-hosting.md)).

It prints a connect code. In the Atlas app on your laptop, paste it in **Settings → Where Atlas
runs**, or on Welcome under "Atlas already runs on another computer?". The code is the key to your
Atlas: keep it to yourself.

Installer flags, updates and backups: [Running Atlas yourself](docs/self-hosting.md).

### First run: choose your AI

Open **Settings → Language** and pick how Atlas runs:

- **Your Claude or ChatGPT plan.** Atlas runs on the subscription you already pay for.
- **An API key** from OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi or Gemini. On Gemini's free
  tier, Atlas costs nothing to run.
- **Your own model server:** Ollama, LM Studio, llama.cpp or vLLM, on your computer or your
  network.

Then open **Connectors** to connect your mail, calendar, Slack or other tools.

## What Atlas does

- **Needs you.** One list of everything waiting on you: drafts to send, actions to approve,
  questions only you can answer, work that got stuck. Approve, edit or dismiss each card.
- **Proactive work & Routines.** Watches your connected apps and checks hourly, preparing results
  instead of sending noisy alerts. Describe recurring or event-driven work in plain words with
  **Routines**.
- **Chat & Make.** Ask from Home or any chat. Atlas plans, uses tools, comes back automatically
  when unfinished work comes due, and creates decks, documents, spreadsheets, pictures and small
  tools saved in **Documents**.
- **Meetings, Calendar & Rolodex.** Prepares a brief before each meeting, records and transcribes
  on your computer, writes up decisions and action items, schedules invites, and maintains a living
  **Rolodex** of every person and company you deal with.
- **Its own browser.** Browses in a dedicated Chrome profile to sign in, fill forms and book
  things. **Take over** opens its window; **Hand back** returns control.
- **Coding jobs.** Point Atlas at a repository. It works on its own copy and opens a pull request
  when the job is done.
- **Purchases.** Can buy what you approve, and nothing moves without your explicit Approve and your
  passkey.
- **Memory, shortcuts & appearance.** Search, edit or forget **What Atlas knows** about you; use
  system-wide **Compose and Dictate** shortcuts on Mac; switch System, Light or Dark mode in
  **Settings → Appearance**.

## Works with your tools

**69 connections**, plus any remote HTTP or local command (`stdio`) MCP server you add yourself.

| Category | Connections |
| --- | --- |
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

You decide what Atlas may do with each action in each app: **Always allow**, **Auto-review**,
**Needs approval**, or **Off**.

## Skills

A skill is a written playbook Atlas follows for one kind of work. Atlas ships with **740+ skills**
and picks the right one for the job:

- **Sales:** qualify a lead, build a competitor battlecard, score a sales call, update the CRM,
  write cold outreach.
- **Marketing:** plan a launch, review ads, build campaign shells, watch a competitor's site.
- **Finance:** forecast cash, answer a spend question, review a contract.
- **Hiring:** prepare an interviewer's packet, draft candidate messages, track the pipeline.
- **Design and engineering:** turn a Figma design into code, babysit a pull request, fix CI.
- **Everyday life:** book a flight, order groceries, search for a home, track your fitness.
- **Your apps:** how to get the most out of HubSpot, Figma, Canva, Atlassian, Glean, Airtable and
  more.

Browse, enable, disable or add your own skills in **Settings → Skills**, or ask Atlas in chat to
turn a workflow into a reusable skill.

## Private and safe by design

- **Runs on your computer.** Your chats, Rolodex and settings live in `~/.atlas`. No esoteria
  account, server or subscription is required; your AI provider sees what it answers, and each app
  sees what Atlas does in it.
- **No telemetry.** Atlas sends nothing about you or your usage to esoteria.
- **A Vault for secrets.** Passwords and keys are sealed with a key only you hold.
- **Limits no setting can lift.** Payments need your Approve and your passkey. Deletes, access
  changes, and messages to many people or with attachments always wait for your yes.
- **Every run is on the record.** `atlas trace` shows what started a run, every model call, and
  every tool Atlas used.
- **Yours to delete.** Disconnect an app and delete what Atlas read from it, forget everything,
  or remove Atlas with all its data: [Delete your data](docs/delete-your-data.md).
- **Security disclosures.** Found a vulnerability? Report it privately via
  [SECURITY.md](SECURITY.md).

## How it's built

A Python engine runs on your computer and does the work. An Electron app for Mac, Linux and
Windows is where you work with it. Atlas browses in a Chrome profile of its own, and everything it
keeps sits in a local SQLite profile.

The parts where a mistake would cost the most are proven with formal models in TLA+ and Lean
([`formal/`](formal)): a card can't send twice or go out after you said no, a purchase can't be
paid twice, and a paused routine can't run.

## Documentation

- [What Atlas is](docs/what-atlas-is.md) - deeper overview of how Atlas works
- [Running Atlas yourself](docs/self-hosting.md) - installer flags, remote servers, Docker, updates and backups
- [Delete your data](docs/delete-your-data.md) - disconnecting apps, wiping data, and uninstalling
- [Contributing](CONTRIBUTING.md) - building from source, running checks, and opening pull requests
- [Security policy](SECURITY.md) - private vulnerability reporting
- [Code of conduct](CODE_OF_CONDUCT.md)

## Feedback and contributing

- **Found a bug?** In Atlas, choose **Help → Save a debug report…** (on Linux and Windows, from
  the tray menu) and attach the file to a
  [bug report](https://github.com/esoteria-hq/atlas/issues/new?template=bug_report.yml). Issues
  are public, so read the report first and remove anything private.
- **Have an idea or a question?** [Open an issue](https://github.com/esoteria-hq/atlas/issues/new).
- **Want to contribute?** [CONTRIBUTING.md](CONTRIBUTING.md) takes you from a fresh clone to a
  passing check and an Atlas of your own. Run `scripts/check changed` before you open a pull
  request, and say in it what you tried in the running app.

Building from source works on Mac, Linux and Windows. Only esoteria can build the signed Mac
download, which is what connects Google, Microsoft and Slack in one click. A build of your own
connects them through an app you register with each provider, and **Connectors** shows you how.

## License

Esoteria Inc. licenses its own Atlas code and documentation under the [Apache License, Version 2.0](LICENSE).
Third-party material retains its own terms. See [third-party notices](THIRD_PARTY_NOTICES.md)
and the notices accompanying individual files. See [NOTICE](NOTICE) for Atlas trademarks.
