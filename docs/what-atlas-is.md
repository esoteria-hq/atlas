# What Atlas is

One page for anyone, or any agent, deciding what Atlas should do next: what it is for, what a
user can do with it today, and where each part is written down. Before proposing something for
Atlas, find it here; when it is here, Atlas already does it. A change that adds or removes
something a user can do changes this page in the same PR.

## In a paragraph

Atlas is a proactive AI agent for one user. A Python engine runs on your computer, a home server,
or Docker, one profile per user, and the user works in a desktop app for Mac, Linux and Windows (or
in a browser on esoteria's hosted service).
Atlas reads the user's mail, calendar, Slack and the other apps they connect, keeps a page on
every person and company they deal with, and works for them in two ways: it answers when asked,
and it picks up work nobody asked for. It leans to action: it does what it is allowed to and
then tells the user, tells them what is worth knowing, and asks only when the decision is
theirs.

## Its two halves

- **Chat** is reactive: the user asks, Atlas does the work and replies in messages. A card
  appears in a chat only for a draft that reaches people, a held action, a question only the
  user can answer, money, or a sign-in.
- **Proactive work** is what Atlas starts itself: an app's event (a new email, a Slack message)
  wakes it, and an hourly Round goes over what can't tell Atlas of its changes. What it brings
  lands as a **card** on Needs you, a **document** in Documents, or a **result** in Home's
  Today's output.

The rules for when a card comes are in `docs/guides/tools/action-decision.md`, "Cards: the full rules".

## What a user can do today

Each line names the recipe that drives it in the real app
(`.claude/skills/verify-atlas/features/<name>.md`), which is also the fullest description of it.

| Area | What Atlas does there | Recipe |
|---|---|---|
| Home | Greets the user with a line on the day and the month's money, the ask box, and today's output | `home` |
| Chat | Normal Chats (`direct_chat`) stream bubble-free replies with saved thinking traces, collapsible tool steps, and a two-row composer (+ attach, model and effort picker, usage ring, inline mic) from Home or a chat; legacy teammate chats stay readable | `chat` |
| Comebacks | Returns to a chat when something left unfinished there comes due | `comebacks` |
| Needs you and cards | Lists everything waiting on the user: drafts, approvals, questions, stuck work, each a card of one kind | `approvals`, `cards` |
| Proactive work | Checks a change it noticed, prepares the work privately, and brings a card, a document or a result | `proactivity`, `first-discovery`, `first-look` |
| Calendar | Shows the day's meetings, finds a time, sends invites, records a meeting | `calendar` |
| Meetings | Writes a brief before a meeting and a write-up after, with decisions and promises | `meeting` |
| Rolodex | Keeps a page on each person and each company from mail, meetings and files, with add, merge and search | `rolodex`, `person`, `company` |
| Files on the Mac | Reads the documents in Desktop, Documents and Downloads into the Rolodex, when switched on | `files` |
| Glances | Reads the text of the Mac's front window as the user moves between apps, when switched on | `glances` |
| Compose and Dictate | Two keys that work over every app: one asks Atlas, one types what the user says | `capsule`, `compose-privacy` |
| Routines | Does work the user describes on a schedule, at a time, or on an app's event | `routines` |
| Teammate Outcomes | Sets one measurable goal per Teammate with inline metric, plan, and budget approval cards, a trend chart, ROI-ordered steps, and full-tree USD spend caps that pause and resume work | `teammates` |
| Documents | Lists everything Atlas wrote: briefs, write-ups, routines' reports, Canvases | `documents` |
| Make | Makes a picture, deck, document, sheet or tool on request, and keeps a gallery of them; an image model or a paid ChatGPT plan makes the picture, and on any other AI account, when asked to, or while the image model's account is out of credit, Atlas draws it itself, in code; OpenRouter connects by signing in, with no key to copy (the user changes one part of it by clicking that part and saying what to change) | `make` |
| Connectors | Connects apps, remote HTTP MCP servers and local command (`stdio`) MCP servers, with each action's permission level | `connectors`, `real-accounts` |
| Cloud computer | Opens a browser or an app on Atlas's own cloud computer (or local Docker) when the work needs one | `cloud-computer` |
| Atlas's own service | Hosted only: runs a campaign itself for a user with nothing connected, on a Quote card with its price | `stackless` |
| Suggestions | Offers what to ask next, on pages and in a new chat | `suggestions` |
| Activity | Lists everything Atlas did, made, learned and dismissed, grouped in day cards with section tabs | `what-atlas-did` |
| What Atlas knows | Shows what Atlas remembers about the user, to search, add to, edit or forget | `what-atlas-knows` |
| Settings | Appearance (Light, Dark, System), Skills browser, Model, Vault, Permissions, Where Atlas runs, and more | `settings` |
| Inviting | Hosted only: passes Atlas on from Settings › Invite with a link or QR code | `website` |
| Your own AI key | Runs Atlas on your Claude or ChatGPT plan, an API key (OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi, Gemini), or a local model server | `settings` |
| The website | Hosted only: the same Atlas in a browser, signed in with Google or Microsoft | `website` |
| Tell us and a guest's week | Hosted only: Tell us in Settings sends esoteria feedback, and invited guests get a free week | `website`, `chat` |

Atlas also runs coding jobs (a pull request opens when the job ends) and pays for purchases the
user approves with a passkey; both are described in `AGENTS.md`.

## What Atlas never does on its own

Fixed in code, whatever the user's settings: money and purchases need Approve and the user's
passkey; destructive deletes, access changes, and sends to many people or carrying an attachment
keep their card. `AGENTS.md` and `docs/adr/` hold the rest.

## Where to look next

- `AGENTS.md`: how Atlas works and the rules every change keeps.
- `docs/adr/`: every decision already made, and why. Something Atlas decided against is here.
- `CONTRIBUTING.md`: building, testing and running your own Atlas.
