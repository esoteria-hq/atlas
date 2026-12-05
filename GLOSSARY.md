# Atlas

A proactive sales agent: it works a user's pipeline in the background and drafts in any app on
the user's computer, carrying out the work the user asks for within that request's scope.

## Language

### Codebases

**Old Atlas**:
The previous Atlas codebase, which pieces of this one were ported from.
_Avoid_: legacy Atlas, v1

**Hermes**:
Hermes Agent (`NousResearch/hermes-agent`, local: `~/code/hermes-agent`), the open-source agent whose patterns this repo follows.

**Browser preview**:
The desktop's main window run in a browser over the renderer tests' fake engine and a seeded sample world (`desktop/preview`, `bun run preview`), for design rounds and reviews; never part of the packaged app.
_Avoid_: preview (a file's preview in the side pane), demo, mock app

**Edge**:
One feature's part of `window.atlas`: its members and the channel between a window and main that carries each, declared in one file of its own under `desktop/src/preload/edges/`, which also names the main module that answers it (`docs/adr/2026-11-14-the-desktop-bridge-is-one-edge-file-per-feature.md`).
_Avoid_: bridge file, channel table, IPC handler

**Custom part**:
A member of an Edge built by hand over the Pipe, because it narrows what main gave, keeps state or asks on several channels, rather than wired straight to one channel.
_Avoid_: hand-wired member, manual binding

**Pipe**:
Electron as an Edge's Custom part may use it: only the channels some Edge declares, and the platform the preload runs on.
_Avoid_: ipcRenderer (Electron's own, which only the preload holds), transport

**Topic file**:
A file under `docs/guides/<area>/` holding one topic's detail moved out of that area's guide (`AGENTS.md`), named in the guide's map and capped at 10,000 words like the guide (`docs/adr/2026-11-14-a-guide-holds-rules-and-a-map.md`).
_Avoid_: guide page, sub-guide, appendix

**Formal model**:
A description of one of Atlas's promises that tests can't reach in full, in its own folder under `formal/`: a TLA+ model, which TLC checks in every order of events within its bounds, or a Lean proof, which holds for every input (`docs/adr/2026-11-16-formal-models-check-the-promises-tests-cant-reach.md`). It carries its Breaks and the code it covers, a Lean model also the table a Python test holds the code to, and a skill of its own says how to run, read and update it.
_Avoid_: spec (a product spec in `docs/specs/`), TLA spec

**Break**:
An edit to a Formal model the way the code could go wrong, with the property TLC must then find violated or the theorem whose proof must then fail (`formal/<model>/breaks.json`). A model whose breaks stop failing proves nothing.
_Avoid_: mutant, mutation

**Guide's map**:
The section of an area's guide (`AGENTS.md`) with one line per topic, naming the Topic file that holds its detail. A topic file no map names fails the docs check.
_Avoid_: index, table of contents

### People and places

**User**:
The person Atlas works for, whether or not they work in sales.
_Avoid_: rep, client, owner, operator

**Account**:
The user's sign-in to Atlas: their work email, signed in with Google or Microsoft. It owns at most one profile, made when its Plan starts, with that profile's Devices and Connections.
_Avoid_: login, user (for the sign-in itself), profile (which is the Atlas on the server)

**Plan**:
What lets an Account's Atlas work: paid by card every month until cancelled, or a Free plan. A paid Plan is the full Plan, whose Atlas runs on Esoteria's model key, or the cheaper Own-key plan; a Free plan runs on Esoteria's key. Without one, the Account can sign in but its Atlas does nothing.
_Avoid_: subscription, license, membership, campaign plan (a different thing)

**Own-key plan**:
The cheaper paid Plan, whose Atlas runs on the user's own model key (OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi or Gemini), added in Atlas under Settings › Model.
_Avoid_: BYOK plan, developer plan

**Own model key**:
The user's own key to a model provider (OpenAI, Anthropic, OpenRouter, DeepSeek, Kimi or Gemini) and the model they chose, saved in Settings › Model after one check with the provider. While it works, every model call of their Atlas goes out on it in place of Esoteria's key; on the Own-key plan Atlas waits without one. Kept sealed beside the Vault; the model never sees it. Not a Secret, which the cloud computer's commands use. A Model server is saved the same way.
_Avoid_: BYOK, API key (alone), user key

**Model server**:
A model the user runs themselves (Ollama, LM Studio, llama.cpp's llama-server or vLLM), on their own computer or another on their network, that Atlas runs on in place of a provider's. The user gives its address and the model's name, and a key only if the server asks for one; Atlas checks the server before saving it (the model listed, one tool call, a window big enough for Atlas's instructions). Shown as "My own model" in Settings › Model and Which AI. The user's chat on it reads the Slim prompt.

**Slim prompt**:
What the user's chat sends up front on a Model server in place of Atlas's full prompt: who Atlas is, how a turn goes through SendToUser, the rules that keep the user safe, memory and the Rolodex, the time, and the names of every other tool, with only the chat's core tools defined (replying, the user's files, memory, the Rolodex, the web) and the rest found with GetDynamicTools. A computer without a graphics card reads a prompt at tens of tokens a second, so the full one kept the user waiting many minutes for a first word. Every other provider's chat, and Atlas's own work on a Model server, reads the full prompt. Its rules on outside content and approvals are the full prompt's own sentences.
_Avoid_: small prompt, lite mode, CPU mode, whole prompt (say full prompt)

**Claude subscription**:
The model choice of a Self-hosted Atlas whose work runs on the Claude Pro or Max plan the user already pays for, through their own Claude Code login on that computer (or a token from `claude setup-token` pasted on a server), with no model key. Chosen in Settings › Model once Atlas checks Claude Code is signed in; saving a key, or Stop using, switches back. Claude runs every run's turn and the calls beside it (titles, summaries, Auto Review); Atlas still decides every action. A look at a picture, a coding job's model and a Rerun's replay still need a model key; a coding job asked for without one is refused before it starts, saying so.
_Avoid_: Claude login mode, Claude Max mode, subscription key

**ChatGPT subscription**:
The model choice of a Self-hosted Atlas whose work runs on the ChatGPT plan the user already pays for, through their own Codex on that computer, signed in with `codex login`, with no model key. Chosen in Settings › Model once Atlas checks Codex is signed in with ChatGPT; choosing the Claude subscription leaves it, and saving a key, or Stop using, switches back. Codex runs every run's turn and the calls beside it (titles, summaries, Auto Review) with its own tools off; Atlas still decides every action. A look at a picture, a coding job's model and a Rerun's replay still need a model key; a coding job asked for without one is refused before it starts, saying so.
_Avoid_: Codex mode, OpenAI login, ChatGPT key

**Card box**:
Stripe's own card field on Atlas's Settings › Billing page, where the user types a new card for their Plan; the number goes to Stripe and never to Atlas.
_Avoid_: card form, payment form, Stripe portal (Stripe's separate site)

**Free plan**:
A Plan at no charge: one Esoteria gives an Account by hand, until a date or with no end, or an invited guest's Free week.
_Avoid_: grant (the Testing grant is money), trial, comp

**Invite link**:
An Account's own link (`/invite/<code>`) that lets ten people new to Atlas join as its Invited guests (`profilectl invite --places` changes the ten). Settings › Invite, in the app and on the website, shows it as a QR code and a link with Copy link, its places left and who joined; Put it on my phone and Email it to me get its phone page (`/invite/<code>/show`, no sign-in, its QR filling the screen) onto the user's phone to show it away from the computer.
_Avoid_: invite code, referral link, the Guest list (emails Esoteria picked)

**Phone page**:
An Invite link's page for the user's own phone (`/invite/<code>/show`, "My Atlas invite" once saved to its home screen): the Invite link's QR code filling the screen for a guest to scan, and its places left. The user puts it on their phone from Settings › Invite, by scanning a code there or by email. Its own address is never what a guest scans.
_Avoid_: invite page (that is the Invite link's own page), phone QR

**Invited guest**:
Someone who signed in through a user's Invite link and holds a place on it. They have no Plan until their Free week starts.
_Avoid_: referral, invitee, a guest on the Guest list, a meeting's guest

**Free week**:
The seven-day Free plan an Invited guest gets, counted from their first sign-in to the desktop app (or from when they ask for it in the browser), not from when they joined.
_Avoid_: trial, free trial

**Inviter's 3 days**:
What an Invited guest earns the Account whose Invite link they joined through, once, when their Free week starts (never when they only join): 3 days added to the inviter's Free plan's end, or their paid Plan's next charge moved 3 days later. A Free plan with no end, or a Plan that ended, gets nothing. The code calls it the reward.
_Avoid_: referral bonus, credit, reward points

**Model allowance**:
The most an Invited guest's Free week spends on Esoteria's model key: $15 unless the gateway's `free_week_model_usd` says otherwise. Once it is used up their Atlas makes no model call and its work waits, nothing lost, until they start a Plan or Esoteria raises it; the user reads "your free week's AI allowance".
_Avoid_: credits, quota, budget, the Atlas balance (money the user paid in)

**Guest's asks**:
The two questions Atlas puts to an Invited guest in a chat it starts for their Free week, "Your free week": on day 2, what they tried and what was confusing; on day 6, whether they would pay to keep Atlas, and why not. Each is a turn of Atlas's own there; the guest's first reply after it is their answer, kept as Feedback.
_Avoid_: survey, check-in (a Check-in is a long task's pause)

**Feedback**:
What a user tells Esoteria: a Tell us note, an Invited guest's answer to a Guest's ask, or why a guest whose Free week ended didn't pay. The builder carries it from each profile to the Accounts store and the Accounts Slack channel.
_Avoid_: rating (a reply's thumbs), review

**Tell us**:
The rail's button, in the app and on the website, where the user writes Esoteria a few words of Feedback.
_Avoid_: feedback form, contact us

**Guest list**:
The emails Esoteria gave a Free plan before they ever signed in; each gets it at its first sign-in.
_Avoid_: invite list, allowlist

**Builder**:
What on the server makes an Account's profile and cloud computer once its Plan starts, and locks, unlocks and deletes it as its Plan changes.
_Avoid_: provisioner, approver

**Waiting list**:
The Accounts that came when the server had no room, offered a place in the order they came.
_Avoid_: queue, backlog

**Locked**:
An Account whose Plan has ended: its Atlas is stopped and its cloud computer switched off, but its data is kept for 90 days, and a new Plan opens it as it was.
_Avoid_: suspended, cancelled (the user cancels the Plan; the Account is then locked)

### On the server

**Server**:
The machine Esoteria runs that hosts every user's profile.
_Avoid_: box, instance, backend

**Profile**:
One user's isolated Atlas on the server: a Linux user, its home folder and its database.
_Avoid_: account, tenant, workspace

**Gateway**:
The server's only door from the internet: it recognises a user by a Device's key and passes them to their profile, and to nothing else.
_Avoid_: proxy, router

**Self-hosted Atlas**:
Atlas a user runs on their own computer (a Mac mini) with no Gateway in front: the desktop app connects to it with no Esoteria sign-in, and leaves out what only the Gateway backs (Billing, Invite, Tell us, Sign out). The app sets one up at its first launch on a Mac or Windows PC.
_Avoid_: local mode, open-source mode, dev server

**Connect code**:
One line, `atlas1_…`, that `atlas connect` prints on the computer a Self-hosted Atlas runs on: that Atlas's address and the key to it. Pasted in another computer's app (Settings › Where Atlas runs, or Welcome's Connect to it), it points that app at this Atlas once the app has checked it answers. A secret: whoever has it reaches the user's Atlas.
_Avoid_: pairing code, invite code, token

**Where Atlas runs**:
The computer whose engine the app connects to, where the user's chats, what Atlas knows and their connections live: this computer (This Mac, This PC, This computer), another computer the user owns, or Esoteria's server. Settings › Where Atlas runs shows it and switches it by a Connect code or Use this Mac; switching moves no data.
_Avoid_: gateway, backend, remote mode

**First launch**:
The app's first opening on a Mac, Windows PC or Linux computer never set up: Welcome to Atlas, whose one key, Get started, runs the installer (Setting up Atlas on this Mac, PC or computer) and opens Atlas again on the engine it set up, whose onboarding asks which AI Atlas uses, then offers to connect the mail and calendar.
_Avoid_: setup wizard, first run

**Admin**:
An Esoteria person who can log into the server; the only people besides the user who can read a user's profile.
_Avoid_: operator, root user

**Release**:
One build of the server's code, made from a single commit; the server runs one release at a time and can go back to an earlier one.
_Avoid_: build, version, deployment

**Pre-release copy**:
A copy of a profile's database a deploy takes just before migrating it to a new Release, put back if the deploy fails or the Release is rolled back with its databases.
_Avoid_: snapshot, dump

**Profile backup**:
One day's copy of a profile's database and files (config, memories, the Rolodex; never credentials), kept on the server and in S3 when a bucket is set; a Test profile's reset takes one of its own first, which also holds the files Atlas made and those sent in chats.
_Avoid_: snapshot (that is a disk's), dump

**Test profile**:
A profile Esoteria lends to one tester after another rather than a user's own, reset for each next tester so nothing of the last one's world is left and their computers are signed out. Its Account, connected apps, settings and routines stay, with a few records such as its meetings and money; `atlas/store/forget_for_next_tester.py` lists them all.
_Avoid_: demo profile

### Atlas's cloud computer

**Cloud computer**:
Atlas's own machine in the cloud, one per user, with a browser, a terminal and its own files. It holds none of Atlas's keys or the user's connector tokens, only website sessions and the user's CLI logins.
_Avoid_: computer (alone: that is the user's), VM, sandbox, desktop, box

**Atlas's Chrome**:
A Self-hosted Atlas's own Chrome on the user's computer, for when it has no Cloud computer: hidden while Atlas works, on a profile of its own under the profile folder, never the user's own Chrome or its sign-ins. The same browser tools and cards drive it; Take over shows it in a window of its own until Hand back. It is the browser half of the cloud computer's service, run on the user's computer, with no terminal, files or Screen picture.
_Avoid_: local browser, local mode, the user's Chrome

**Cloud computer entry**:
The line at the top of a chat that used the cloud computer: whether it is sleeping, waking up or awake, lit while Atlas or a helper is on it, and a click that opens the Screen beside the chat to watch. It stays after the work ends and after a reload. In the chat itself the cloud computer's only card is Atlas asking the user for a step there (Take over).
_Avoid_: computer key, computer status card

**Background command**:
A command Atlas starts in the cloud computer's terminal and leaves running (a build, a web server) while it does other work. Atlas is told when it ends, and when it prints a line Atlas said to watch for, even after its reply; the user's Stop ends that.
_Avoid_: background job, async command, process

**Screen**:
The live view of the user's cloud computer beside the orb, where the user watches Atlas work in it.
_Avoid_: preview, live view, viewer

**Presence**:
What the desktop tells the engine the user is doing that says they're about to need a chat's cloud computer: typing in that chat (clearing the message box is not typing). The engine decides whether to wake the computer ahead and answers what it did and why: nothing, a start already in flight, woken now, or refused; it never wakes for a chat that hasn't used it. Opening a chat, focusing the window and opening the Screen only watch and are no presence.
_Avoid_: heartbeat, intent

**Screen recording**:
A saved video of work on the cloud computer's Screen, returned to the user as part of a task's result.
_Avoid_: Recording (that is a meeting's)

**Dock**:
The bar along the foot of the cloud computer's screen with Chrome, Terminal, Files and Editor; after Take over, the user opens an app from it in the task's own sandbox. Atlas never uses it.
_Avoid_: taskbar, launcher, app bar

**Take over**:
The user taking the cloud computer's mouse and keyboard from Atlas on the Screen, to sign in or finish a step themselves; **Hand back** gives them back to Atlas.
_Avoid_: take control, handoff

**Hand-over**:
A chat's cloud computer in the user's hands, from Take over or Send it myself until their Hand back: the task they took it for and every website card they chose to send themselves meanwhile. A chat has one at a time, kept through an engine restart, and the Hand back that ends it, whatever it names, has Atlas check every page it holds once.
_Avoid_: handoff, box help

**Saved sign-ins**:
The user's website logins kept on their cloud computer. Once the user signs in to a site, every chat, routine and helper starts signed in there until the site signs them out. Only the browser uses them: no command on the cloud computer can read them. They hold no passwords; those are in the Vault.
_Avoid_: shared profile, site sign-in selection

**CLI logins**:
The sign-ins of command-line tools (`gh`, `vercel`, `aws`, any of them) kept on the user's cloud computer. Once the user approves one, every later command of every task (chat, routine or Subagent) is signed in. Only those commands can read them, never the cloud computer's browser.
_Avoid_: CLI tokens, terminal credentials

**Secret**:
An API key or token the user saved for the cloud computer's commands (a Stripe key, `APIFY_TOKEN`), under a name. Every command of every task has it as `$NAME`; Atlas knows only the name, and the value is blanked from everything Atlas shows or keeps. Saved through a Secret request card in the chat, or in Settings. Not a Vault login, which fills web pages.
_Avoid_: env var, box secret, API key store

**Secure Form**:
A form in the chat where the user types a password, code or other private value that goes straight into a field on the cloud computer's page; Atlas never sees the value. One with a secret field is a row whose Open shows the form in a panel (Cancel, Submit); one without shows its fields inline. A login typed there is kept in the Vault unless the user unticks Save to the Vault. The panel's Cancel declines it: the form reads Cancelled and Atlas carries on without it. An inline form has no Cancel: to decline one, the user says so in the chat.
_Avoid_: secure input, private field, credential form

**Card layout**:
The one order every card's parts come in, on Home and in chat: the top line (built for every card in one place, `CardHead`: its icon, what the card is, its kind word, always, and where it came from outside a chat, its routine, its app item, else its origin's words such as "Atlas's check" or "Your ask", so no top line is ever a lone icon (live 2026-11-07); then the pill; never a time), the title (what the card is about, said once), Details, the body, the rule box, a grey warning line, and the keys with the main key last (Discard for a draft, Deny for an action, Not now first on Needs you). No line repeats another (docs/adr/2026-11-06-cards-say-each-thing-once.md). The pill at the right of the top line says the one thing the user needs now, decided in one place (`pillSays`) for every card, its row on Needs you and Home, and the card opened: its money beside a figure while it waits (none in a chat, nothing without a figure), a grey clock while Atlas works on it ("Sending…"), a green tick once done ("Sent · $14,000 Grow"), a dark-red alert once it failed or paused ("Didn't send", "Paused"), with its reason one grey line under the title and its fix (Reconnect Slack, or Connect Slack when no connection is left) as the main key when there is one, and grey once it closed without going ("Dismissed", "Denied", "Expired"). Only a done card says its money after its state, beside a figure; a card Atlas works on, or that failed, paused or closed, says its state alone, never a state and a money word that read as two instructions (live 2026-11-07 "Paused · Answer" read as "you must answer"). Every state has its icon and its word. No card has a status box under its keys.
_Avoid_: card template, card anatomy

**Details**:
The fold on a card that holds the exact request (the app call, the command, the page and field), closed until the user opens it.
_Avoid_: raw request, payload

**Rule box**:
The box on a card that shows an Auto Review rule: the one Always allow would save ("Adding to your Allow rules"), or the user's own Ask first rule that paused it ("Paused by your Ask first rule", with Edit rule).
_Avoid_: rule notice, policy banner

**Card outcome**:
What became of a card, decided once by the engine and carried on every card it sends: its state (waiting, working, went, handed back (a card the user took to send themselves and handed back, which nothing confirms went), saved, expired, cancelled by the user's new message, denied, dismissed, withdrawn, failed, can't tell), the word the user sees in each form from the card's yes word ("Booking…", "Booked", "Didn't book"), its detail and why. The settled line and the pill draw it, and the model's line about the card says the same (`docs/adr/2026-11-05-a-cards-outcome-is-decided-in-the-engine.md`).
_Avoid_: card status (that is only the stored state), result

**Seen**:
When a card first came on screen for the user: its row or open card at least half in view for about a second while the main window had focus, on Needs you or Home (a Result opened in place on Today's output included), in a chat (where a Comeback's cards live), or opened from its notice. A notice a Device showed that nobody opened is not seen. Only the first time is kept (`card.seen`, `store.card_seen`), and only a seen card teaches Atlas anything about what to bring.
_Avoid_: viewed, read (a row of What Atlas did is read), shown (a card is shown when it comes in front of the user, seen or not)

**Cards log**:
One line per thing Atlas brought on its own (an Atlas card on screen on its own, each approval card or Result its work or a Comeback made, a Wake-up that ended with no card, a miss), with what started it, how it arrived, whether it was Seen and its fate (acted on as written or after edits, answered, went by itself, dismissed, set aside, seen and left, never seen, handled elsewhere, failed, withdrawn by Atlas, waiting, no card, missed), and the weekly number counted from those lines. Read from the store, never kept (`store.cards_log`); Admins read it with `atlas trace cards`, and `atlas trace misses` turns its misses into noise-eval cases. A routine's run, a brief and a chat's cards are not in it: the user asked for that work.
_Avoid_: card history, feedback log, Trail (What Atlas did, for the user)

**Settled line**:
What an answered card shrinks to, its receipt line: one line with its icon, source, its state pill (Allowed once, Sent, Booked, Added rule, Denied, Expired…, with the state's icon) and a detail, which opens the card again. Needs you's Action updates show each decided card as the same kind of line: icon, heading and app, the pill and the time.
_Avoid_: collapsed card, receipt row

**Receipt card**:
The card under a chat's reply once a purchase or a paid Sales quote went: the item, "Paid {amount} · {card} · Order {ref}" with only the facts the engine has, and Open receipt to the order page. Nothing to approve. Not a Trail Receipt.
_Avoid_: order card, purchase confirmation

**Info card**:
A card under Atlas's reply in a chat showing something it found, with Open to the page it read: a headline (title, source, when), a product it recommends (name, price, seller, rating, stock) or a shipment from a tracking page (item, carrier, status, arrival, Track package). Nothing to approve. A headline shows by its card id: the tool that found the story (Hacker News, Reddit, a feed) gives the id and the message that lists it in SendToUser `cards` shows the card. A product or shipment shows with `ShowInfoCards`.
_Avoid_: rich card, result card (that is a Finding), link preview

**Asked card**:
A card under Atlas's reply in a chat that one of its calls asked for, and that sits under the reply holding that call: a Coding job's card, Saved-login row, Connect card, MCP App card, Secure Form or Secret request card, in that order under the reply. Each is read with its own list and kept live by its own event; while it still asks, its call is the run going's. Not an approval card, which sits among the reply's messages where Atlas proposed it, nor an Info card, which asks nothing.
_Avoid_: tool card, family (a Card family is what an approval card asks)

**Saved-login row**:
The row in a chat that shows Atlas filling a login from the Vault or a password manager ("Saved login · dana@acme.com", Filling…, Filled). It asks first for a website the login isn't saved for.
_Avoid_: credential request, autofill notice

**Private fill**:
Atlas's cloud computer typing a value Atlas's model never sees (a Vault password, a Secure Form code, a one-time card) into a field on the page. Only a receipt comes back, per field: filled, refused with why, or missing.
_Avoid_: secret typing, credential injection

**Login card**:
The card a routine, or Atlas's own work, leaves on the Approvals page when a site's sign-in has run out: the run does the rest of its work without waiting, and the user signs in from the card: its Continue opens the sign-in page then, fills the login the Vault holds for that site, and else the card asks with its Secure Form or Take over; once the page shows the user signed in the card goes and later runs start signed in. One card per routine and site, kept while it is open however often the routine runs; after the user's Dismiss (of the card or of its Secure Form), a new one comes only a day later or once the routine changes. A run with nobody watching never fills a Vault password or a Secure Form itself.
_Avoid_: sign-in card (that is the Connect card row), login prompt

**Vault**:
The user's saved website logins and contact details, kept encrypted by Atlas and filled into pages without the model ever seeing a password; a page that shows one back reads blanked to Atlas. No one, the user included, can show a saved password: Settings shows it hidden. At a sign-up where the user lets Atlas pick, the Vault makes the password, never shorter than eight characters. Atlas changes a saved contact's details only past Auto Review, and removes a contact only on the user's card. The user changes or removes a saved password only in Settings; the one exception is a password the Vault made that the sign-up page rejected before the account existed.
_Avoid_: password store, keychain, wallet; Obsidian vault (that is the notes folder)

**Password manager**:
The user's own 1Password or Bitwarden, as a browser extension in the cloud computer's Chrome. Once the user connects it and signs in to it with Take over, every task's browser has it; it fills its own logins and Atlas sees only which fields got filled. It is not the Vault, which is Atlas's own store.
_Avoid_: credential provider, keychain

**Fill reference**:
The name that stands for a saved login's username or password where Atlas fills a page, such as `vault.3f9a….password`. Atlas sees and writes only the name; the engine puts the value into the page itself.
_Avoid_: secret name, token, placeholder

**Send it myself**:
The user sending a website card's page themselves rather than Atlas: the card is set aside, never sent by Atlas, and the page opens on the Screen in their hands. The card says so, never "Dismissed": "You're sending it" while their hand-over holds it, then "Handed back" once their Hand back ends it, with Atlas's check of the page to say in the chat whether it went, since nothing on the card confirms it ("Screen closed" when they closed the Screen instead).
_Avoid_: hand off, hand over (as names for the choice; the **Hand-over** is what it opens)

**Parked page**:
A page Atlas filled in on its cloud computer and holds still, unsent, until the user approves its card; nothing on it is clicked without that yes.
_Avoid_: draft (that is an email's), pending page, held tab

**Page view**:
The page in front of the cloud computer's browser as Atlas reads it after every browser action and from ReadPageElements: one line per element it can act on, numbered with its role, name, value and states, the headings and the page's visible words between them, and a mark on each element new since the last read.
_Avoid_: snapshot (the field that carries it keeps that name), DOM dump, accessibility tree

**Page script**:
A JavaScript snippet in a Site guide for reading a website's embedded data. Atlas keeps these snippets as reference and cannot currently run them.
_Avoid_: evaluate, run code, userscript

**Mac route**:
The cloud computer's browser reaching sites through a Mac's own internet connection, so sites see the user's address; only on web ports, never to the user's own networks or the Mac itself, and only while that Mac, switched on for it, is awake with Atlas running. Its frames cross the server unread (`docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md`).
_Avoid_: VPN, proxy (the cloud computer's own part of it), tunnel (the line it travels on), residential IP, relay mode

**Cloud route**:
The cloud computer reaching sites straight from its own data-centre address: the default, what the terminal always uses, and what browsing falls back to when the Mac route isn't there.
_Avoid_: direct mode, AWS route, fallback (alone)

**Web Bot Auth**:
The cloud computer's browser signing its page loads and API calls with Atlas's one signing key, so sites that trust signed agents (Cloudflare's) know the requests are Atlas's; the public key is in the key directory the gateway serves at `/.well-known/http-message-signatures-directory`. Off until the developer registers that directory with Cloudflare (`docs/adr/2026-10-29-the-cloud-browser-signs-its-requests-with-atlass-key.md`).
_Avoid_: bot signature, user-agent spoofing, verified bot (Cloudflare's listing, not the signing)

**Machine broker**:
The part of the server that makes, wakes, puts to sleep and deletes each user's cloud computer, for that user's profile only.
_Avoid_: orchestrator, manager, controller

**Early wake**:
The engine starting the cloud computer's wake as a run begins, because the request likely needs the browser, a file there or a command: a link or browsing words in the user's request or a routine's saved instructions, a chat that used the cloud computer already, or a routine that needs it or whose earlier runs used it. A question only email, calendar or another app answers never wakes it. It passes the same pricing and hours gate as a step's wake; a wrong guess costs only machine time.
_Avoid_: prewarm, wake (alone: that is a due signal), Wake-up (that is Atlas's own run)

**Route broker**:
The part of the server that routes each user's change notices to their own Atlas when they connect an app: a route of the profile's own, or, where an app posts every user's notices to one address, the account the app confirmed is that user's. No admin registers a user by hand.
_Avoid_: webhook registration, profilectl route

**Shared door**:
The one public address where an app posts every user's notices (Gmail, Slack, Linear); the server sends each notice on to the Atlas of the user whose account it names.
_Avoid_: shared webhook, app-wide route

### On the user's computer

**Main window**:
The Atlas window: a rail of pages and the user's sessions beside the open page.
_Avoid_: app, dashboard, Atlas window

**Website**:
Atlas in a web browser: a second way into the user's same Atlas beside the desktop app, usable without ever installing it, with everything except what only the user's own computer can do. Atlas's own; any other site the user or Atlas visits is a site.
_Avoid_: web app, web client, portal, browser version

**Capsule**:
The small floating window where Dictate and Compose happen: the thin ink capsule itself, with the orb and the wave, and above it the sheet holding Compose's Status line while it works (never its steps), its answer and questions, and the card a press drafted with its yes word, as in the main window, and Not now (Open in Approvals for a click-only card).
_Avoid_: pill, popup, bar

**Orb**:
Atlas's mark, a cube of dots: in the main window it shows under Atlas's reply only while a turn runs, moving, with the Status line beside it; moving in the capsule, where its motion says what Atlas is doing.
_Avoid_: avatar, logo, chat window, orb visual

**Status line**:
The one line beside the orb while Atlas works in a chat, saying in a few words what it is doing ("is checking your calendar", shown as "Checking your calendar…"), and gone when the turn ends. Atlas sets it with SetStatus; when it hasn't, each step fills it with a phrase for its kind of work ("Digging around…" for a web search, "Checking your calendar…"), held at least 800 ms, and plain thinking shows the moving orb alone. When a turn ends while its Subagents still work, it stays and reads "Running background tasks…" until they report. It is the only sign of work in progress: a chat shows Atlas's messages and cards, never its Tool steps.
_Avoid_: step line, activity log, progress, typing indicator

**Turn state**:
What a chat's newest turn (the user's message and all Atlas does for it, across its runs) is doing now, as the engine says it: idle and how it ended, working, stopping, held back, or waiting on the user for an answer, a card, a check of whether an action went, a sign-in or Hand back. The composer, the Stop key, the Status line and the replies read it alone; a turn at work the engine goes quiet about drops back to idle.
_Avoid_: running flag, live state, busy

**Silence reminder**:
What Atlas's engine tells the model when a chat turn the user opened goes quiet: acknowledge the user after it has made more than one tool call with nothing sent, or send a brief update after more than six calls since its last message. Written once on the newest tool result; never shown to the user.
_Avoid_: nudge, ping, keep-alive

**Voice memo**:
A message of Atlas's in a chat that the user plays rather than reads: words Atlas wrote to be heard, spoken aloud by Atlas's voice when the user presses play, with the word being spoken marked. Atlas sends one when the user asks to hear the answer, for a voice note or recording, or for something meant to be heard, and it is that turn's only message. It is not an audio file and not a call.
_Avoid_: voice note (the user's word for it is fine in chat), audio message, recording

**Reaction**:
One emoji Atlas puts on one of the user's messages in a chat, a small pill on their bubble, where a person would tap one instead of typing ("Thanks!" gets a ❤️). The same emoji again takes it off; a reaction never stands in for an answer, a result or a link the user needs.
_Avoid_: tapback, emoji reply

**Takeover**:
A screen that fills the main window without the rail or top bar, reached through a gate rather than chosen (onboarding, signed out, a lost permission), and never one Back returns to.
_Avoid_: modal, full-screen page

**Onboarding**:
The takeover a computer opens on until the user has set Atlas up on it: on a Mac or Windows Let Atlas in (that computer's Permissions: the four that talking to Atlas needs, then calls and files to allow now or later); the website and Linux, which has no helper, ask for nothing and go straight on to Home. On a Self-hosted Atlas with no AI yet, Which AI should Atlas use? (the Claude plan, the ChatGPT plan or a key) comes first. It connects no mail: Home offers that once Atlas is open.
_Avoid_: first run, wizard, setup

**Permission**:
What the user's computer allows Atlas: the microphone, and on a Mac Accessibility and Input Monitoring, which the keys need; Screen Recording, without which Compose goes by the user's words alone; Automation of Notes for Apple Notes; and Full Disk Access for iMessage, Commands and the folders Files reads.
_Avoid_: grant (in what the user reads), entitlement

**Signed out**:
The takeover shown when the server refuses this computer's token; Atlas does nothing here until it takes it again. A computer never signed in sees it as Welcome to Atlas, with Continue with Google and Continue with Microsoft, and on a Mac Skip, and run Atlas on this Mac (its First launch).
_Avoid_: locked, seat locked, logged out

**Desktop release**:
One published Atlas desktop version offered to users. It can change separately from the server's release.
_Avoid_: server release when referring to an app update

**Restart to update**:
The user choosing to restart Atlas and install a downloaded desktop release.
_Avoid_: silent restart, automatic restart when the user chose it

**What's new**:
What a desktop release says changed, shown in Atlas before and after the restart: New (a short name and one sentence each, only for what lets the user do something they couldn't), Fixed (lost work or a broken everyday task) and a count of the smaller fixes. The developer reviews each version's notes before it ships.
_Avoid_: changelog, patch notes

**Update card**:
The card above the account row in the rail that shows a desktop release downloading, offers one downloaded (Restart to update, Later), or says what the version just installed brought.
_Avoid_: update banner, update note

**Update required**:
The notice over the whole main window when this app is older than the user's server talks to; nothing else in the window works until it updates.
_Avoid_: force update, upgrade wall, blocker

**Shared key**:
The one key a profile made before Accounts was set up with, which every computer of the user's held; it still reaches the profile until an admin retires it, once the user's computer has signed in with a key of its own.
_Avoid_: token (in what the user reads), legacy key, master key

**Device**:
A computer, phone or browser signed in to the user's Account with its own key, listed with when each was last seen and signed out on its own. Atlas can reach Obsidian on a Mac or Windows computer, iMessage, Apple Notes and Files on a Mac, and Commands and Apps on a Mac or Windows computer, each connected for that Device alone and reached only while it is awake with Atlas running.
_Avoid_: machine, client, seat

**Files**:
Everything on a Mac that Atlas can find, read, open in its app and change when the user asks, reached through that Mac (`mac_files`) where it sits, and none of it kept on the server; Compose only reads it. On a Self-hosted Atlas off a Mac, the engine reads Files itself, as its own Device: only the folders it reads (Desktop, Documents, Downloads, and documents mounted for it in Docker), which it finds, lists and reads but never changes. Where passwords and sign-ins are kept stays out even when asked, and anything Atlas deletes or saves over goes to the Trash.
_Avoid_: Mac files, local files, the mirror

**Commands**:
The switch on a Device (`mac_commands`) that lets Atlas run commands there when the user asks: read-only ones on a Mac (`mac_command_run`), each sealed in a box macOS enforces, which can read anything but where passwords and sign-ins are kept and can't change, delete or send anything, reach the internet or drive another app, how Atlas reads what no connector reaches, like WhatsApp's chats; and commands that change the computer (`RunComputerCommand`, on a Mac or Windows), run as the user under its Execution setting.
_Avoid_: shell, terminal (that is the cloud computer's), Mac commands, scripts

**App map**:
Atlas's map of its own desktop app (`atlas/ui_map.json`): each place in the main window and each Settings section, with its rows' labels, the clicks that reach them, their controls and a link that opens the place. Atlas reads it with `ui_map` to tell the user where something is; a test holds it to the renderer.
_Avoid_: UI map, sitemap, help pages

**Execution setting**:
A computer's Execution ("Execution on this Mac", on Windows "Execution on this computer"), in the Commands drawer, the setting for commands that change it (`RunComputerCommand`): Ask every time (the default: the command's card, whose Always allow and Never change the setting), Always allow (Auto Review checks each command) or Never allow. The code floor refuses a command that deletes for good or changes access in every mode.
_Avoid_: shell permission, local tool policy

**Apps**:
The switch on a Device (`mac_apps`, off until the user turns it on) that lets the userComputerUse Subagent work in that computer's apps from a chat: one app at a time, in the background, through the Helper, without taking the screen or the cursor. On a Mac it needs Accessibility and Screen Recording for Atlas there; Windows asks for neither, but keeps Atlas out of an app running as administrator.
_Avoid_: computer use (in what the user reads), remote control, Mac apps

**Glance**:
The text in the front window of the user's Mac or PC, read when the user moves to another app, window or page while Glances is on (on a Mac unless the user turns it off; on a PC only once they switch it on), and kept by day on the user's server for 90 days. It is never a picture, and it leaves out password fields, private windows and what the built-in list keeps out (password managers, banks, payroll, health, sign-in pages). Glances are never in the prompt: Atlas searches them by keyword, as it does its chats. What Atlas learns from one is seen, never said, with the page or app and when as its evidence; only what the user typed there is their own words.
_Avoid_: capture, snapshot, screen memory, screen reading, Rewind

**App permission card**:
The chat card that asks before Atlas first uses an app on the user's computer in a request: "Let Atlas use Numbers on your Mac?" ("on your PC" on Windows), with Don't allow, Always allow and Allow. Allow lasts for the request; Always allow lasts until the user removes the app in Settings › Auto-review. Auto Review still checks each change Atlas makes in the app.
_Avoid_: use-app permission, Mac permission card (that is macOS's own Accessibility ask)

**Allowed recipients**:
The people Atlas texts from the user's Mac without a card. Every text asks first; Always allow {person} on a text card to one person with no files adds that person once the text went, and the user removes them in Settings › Auto-review › Texts, where they are listed as People Atlas can text without asking. Its companion there, Text anyone without asking (off by default), skips the card for every text. Auto Review still checks each text that goes without a card, and a group text or one with a file always keeps its card. Not Allow these recipients, which saves an Allow automatically rule from an email or Slack draft card.
_Avoid_: text rule, trusted contacts

**Box**:
The sandbox a command on the user's Mac runs in: a scratch folder of its own it may write, nothing else.
_Avoid_: jail, container, sandbox (in what the user reads)

**Mac file card**:
The card in a chat answer for a file or folder on the user's Mac that Atlas named, with Open (in its own app) and Show in Finder, which work only on that Mac; elsewhere it says the file isn't on this computer.
_Avoid_: Mac file preview, local file card

**Wiki folders**:
The folders of a Mac the Rolodex's readings read documents from on their own: Desktop, Documents, Downloads and iCloud Drive, each switched on or off there; code folders, hidden files and anything macOS keeps only in iCloud stay out.
_Avoid_: watched folders, synced folders

**Device line**:
The link a Device's Atlas app keeps open to the user's Atlas while it runs, main window closed or not, over which Atlas asks that computer to read or do something there, at the moment it needs it.
_Avoid_: bridge, courier, sync, device socket

**Traffic line**:
The second link a Mac's Atlas app keeps open to the user's Atlas, only while the Mac route is switched on there, over which the Mac route's frames travel between that Mac and the cloud computer.
_Avoid_: tunnel (the cloud computer's end of it), proxy line, route socket

**User's time zone**:
The zone Atlas keeps the user's clock in: that of the Device whose own clock moved there last, so it follows the user when they travel. Everything Atlas times or dates for the user uses it, never the server's clock.
_Avoid_: timezone setting, home zone, server time

**Calendar's time zone**:
The zone the user's primary calendar is set to, as Atlas last read it. Atlas shows it beside the user's time zone when the two keep different clocks (on the [Now: …] line and on calendar cards), so it can tell which zone a time means or ask; it never becomes the user's clock.
_Avoid_: working zone, home zone

**Health line**:
One line on every page naming the thing most in need of fixing, such as a connection Atlas lost access to, Atlas's AI model when nobody can call it (its key missing or refused, its account out of credit), or, on a Self-hosted Atlas, Atlas's Chrome when it can't start: "Atlas can't browse here" and why, and Copy command for what fixes it, gone by itself once its Chrome starts.
_Avoid_: alert bar, error banner, notification

**Document**:
Something Atlas wrote for the user to read: a morning brief, a meeting's brief or write-up, a Routine report, or a document Atlas made in one of the user's chats and gave them (a PDF, Office, Markdown, text or web-page file; never a draft made on the way). Documents lists each for a while and never deletes one.
_Avoid_: paper, report (for all of them), note

**Placeholder**:
A text area of a deck's slide layout that a slide's text fills, named by its role and side: a subtitle, a heading (one short line), a body, a picture; left or right. A deck's result lists each layout's placeholders in the order a slide fills them, and one left empty is taken off the slide.
_Avoid_: box (the Box is a Mac command's sandbox), text box, frame

**Routine report**:
A document a routine's run made: a PDF, Office, Markdown, text or web-page file, named for its routine, unread until the user opens it. A run that made no file has no report; its result is its card.
_Avoid_: weekly review (a routine like any other)

**Brief sources**:
What a brief was written from: what its run actually opened (an email thread, the calendar's meetings, deals, a person, a document page), named the way the user knows them. Never a search's hits, an id or the model's own words.
_Avoid_: citations, references

**Morning brief**:
The document Atlas writes for the user's day: upcoming meetings, commitments and changes that need their attention.

**Brief**:
The document Atlas writes before an accepted timed meeting: its purpose, people, context and preparation.
_Avoid_: prep doc, pre-read

**Write-up**:
The document Atlas writes from a meeting's recording, or from the user's notes in their Meeting-notes app of an outside meeting Atlas didn't record: a summary of what was said, what was decided, and each side's commitments. The user can rate it (thumbs up or down, with what was off, which later write-ups read), have it rewritten from the transcript (Undo puts the earlier one back), and Tell Atlas to do one of their promises in it. After a meeting with someone from outside the user's company it also brings the Deal update.
_Avoid_: summary (for the whole document), minutes, recap

**Deal update**:
What a write-up changes in the user's CRM after a meeting with someone from outside their company: on the one open deal the call was about, a next-steps note, the next step, a close date the customer stated, and the people from the call the CRM lacks. Once per meeting, on until the user switches it off. With no open deal, or more than one and a call that names none of them, it changes nothing and the write-up says so, naming each deal and asking which.
_Avoid_: CRM sync, CRM writeback, CRM update proposal

**Calendar**:
The user's schedule from the account they connected to Atlas.

**Meeting**:
A scheduled or unscheduled conversation involving the user, for which Atlas can keep a recording and transcript.

**Offer** (of times):
Two or three free times the user offers a guest by email from Find a time. Atlas drafts the email as a card, follows its thread for 14 days once it went, and when every guest (or the one guest the user named to pick for everyone) has picked the same time puts a card on Approvals to book it with a call link; it never books on its own.
_Avoid_: proposal, suggestion

**Recording**:
What Atlas captured of a meeting's call; its write-up and transcript come from it. A call's audio the user sends in chat is a message file, not a recording.
_Avoid_: take (a Take is one Dictate)

**Meeting-notes app**:
A connected app that takes notes of the user's calls itself (Granola today): one whose catalog entry names the tool that lists the meetings it has notes of. Atlas looks there for a little while after an outside meeting it didn't record ends, and writes that meeting up from its notes once they are there.
_Avoid_: notetaker, recorder (Atlas's own capture is a Recording), notes (the user's Apple Notes or Obsidian notes)

**Transcript**:
Who said what on a meeting's recording or in an audio message file, turn by turn, each with its time.
_Avoid_: captions, log

**Speaker bleed**:
The other side of a call, played on the user's speakers, heard again by their microphone, so a recording's mic channel holds the far end's words too. The server subtracts it, found against the recording's system channel, before the transcript is made, never turning the user's own voice down, and the meeting's page then suggests headphones for the next call.
_Avoid_: echo (an Echo is a change Atlas itself made)

**Commitment**:
Something someone said they would do, on a meeting or in an email, kept with the words it came from; the user's own are the ones Atlas can take on when asked. A Commitment the user made stays the user's job on its Open item; Atlas helps or reminds, and does it only when asked. The app calls it a promise ("Your promise"): a meeting's page shows the promises made in that meeting, a person's page every one with them. The engine's `promise_*` modules (`api/promise_observers.py`, `promise_context.py`, `store/promise_observations.py`) bring Commitments into Open items.
_Avoid_: action item, to-do

**Page ask**:
Asking Atlas about the page the user is on, answered on that page.
_Avoid_: inline chat, page chat

**Could-not-start window**:
The small window the desktop shows instead of its main window when a launch fails, offering an update, the last version that started on this computer, Copy details and Quit Atlas.
_Avoid_: crash card (the in-page card when a page throws), error dialog, recovery screen

**Debug report**:
One file the user saves from Help to attach to a bug report on GitHub: Atlas's logs, how many crash reports came lately (never the reports themselves), and, only when the user includes it, the Trace of the open chat's newest runs, with known secrets masked.
_Avoid_: logs (one part of it), diagnostics bundle, crash report (a minidump the desktop keeps)

**Page copy**:
What each page of the desktop's main window last showed, and each chat's newest messages, kept on the user's computer so the next window opens every page and chat with it at once and reads it again quietly behind it. It belongs to one sign-in, each read in it to the shape of what it holds (an app update drops only the reads it reshaped), lasts a week, and sign-out deletes it, files and all; a Forget or Forget everything empties it the same way once Atlas has forgotten, so none of the forgotten words stay on the computer. The server's data is never touched by it. The website keeps none.
_Avoid_: cache, offline mode, local database

**Followed page**:
A page whose data the engine tells the desktop about when it changes (`pages.changed`): Needs you's cards, Documents, Connectors and the month's money. The desktop reads it once on connecting and then only when told, never on a timer or because the page opened.
_Avoid_: live page, subscribed page, realtime

**Rolodex**:
The user's people and companies as Atlas knows them: a folder of Rolodex pages that Atlas writes and keeps current from every touch, document and word of the user's, with an index and a log. Atlas keeps it itself, whether or not the user's company has a CRM.
_Avoid_: contacts, address book, CRM, LLM wiki, knowledge base

**Rolodex page**:
One person's, one company's or one group's markdown page in the Rolodex, written by Atlas: who they are, everything between them and the user (deals, who owes what, campaigns, touches), and direct links to the people, companies and groups they are tied to, each with its source, and an Uncertainties line saying what Atlas is unsure of.
_Avoid_: profile, record, card, entry

**Overview**:
The few lines a Rolodex page opens on, under "At a glance": who they are, where things stand (each point marked whose move it is) and the next step, with a short preview of each of the page's sections, which fold under it and open to their own words. Code writes it from the whole page whenever the page's words change, and keeps it in the page's top block.
_Avoid_: summary, glance (a Glance is the user's front window), TL;DR, lead

**Group page**:
A Rolodex page for a group of people who act together in the user's work, such as a team or a buying committee: who is in it and what each does there, linking its members' pages. A group has no handles of its own; its people do.
_Avoid_: team page, committee record, list

**Deal page**:
A Rolodex page for one deal once it has a story beyond its stage and amount: who decides and what each person does in it, what was offered and on what terms, what changed and when, and what is next. Its stage, amount and close date stay in its company page's deal entry, their one home, which links the page; the deal page says them only in words. A small deal stays a line on its company page.
_Avoid_: opportunity page, deal record, deal file

**Topic page**:
A Rolodex page for a piece of work two or more people with pages share, seen in more than one email or meeting (a fundraise, a hiring round, a launch): who is in it and what each does, what was decided and what is open. A deal is never a topic: its story is on its Deal page. A chat makes one whenever the user asks.
_Avoid_: project page, thread, topic file (a Topic file is a guide's)

**Rolodex note**:
What a run that may not change Rolodex pages heard about a person, company or group, left for the next reading: whom it is about, the claim, the exact words it came from, where they were, and who left it (a run the user's own words started, the memory upkeep from the user's words, or a run someone else's message started). The reading applies a note from the user's own words as "You said", checks one from someone else's message against its sources, and records each as applied or rejected with why. Only runs the user's own words started (their chat, Compose and their discussion of a card) and the reading change pages; every other run leaves a note.
_Avoid_: pending edit, suggestion, staged change

**Touch**:
One time the user and someone were in touch: an email either way, a meeting (on the calendar until it is held), a call or a message.
_Avoid_: interaction, activity, engagement

**Held**:
Said of a meeting Atlas has proof happened: the CRM marked it completed, the user said so, a recording exists, or a later email quotes it. A meeting only on the calendar counts as meeting no one.
_Avoid_: attended, happened, met (for a meeting only on the calendar)

**Handle**:
One way of reaching a person: an email address, a phone number, or a Slack or WhatsApp account. A person in the Rolodex can have any number.
_Avoid_: alias, identity, address (for all of them)

**Reading**:
Atlas going through everything since its last reading (mail, calendar, CRM, Slack, documents, messages, Glances and Rolodex notes; never another app except through Glances, and never the user's chats with Atlas, which are the Memory upkeep's to read) with its own tools and writing what it learns into the Rolodex's pages: at the top of each hour when something is new (someone's mail or meetings, a Rolodex note, a Glance), within the day's spending limit, which Glances don't count towards and a Self-hosted Atlas has none of, and for one person whenever it is about to use their page. From Glances it writes only about other people and companies; the Memory upkeep reads the same Glances for the user. The first one at or after the user's reading time (21:00) is the day's: it reads Slack and lints, and runs while a CRM or Slack is connected even when nothing else is new. A lasting fact about the user or their business in an email the user sent or a Slack message they wrote, in their own words and never what the message quotes, forwards or shares, it hands to the Memory upkeep as a "you said" line of the Daily file; code checks a Slack message against what the reading already read, never reading Slack again. It never writes Memory itself. What it writes is held apart from the pages until its Reading check ends.
_Avoid_: sync, import, mining, backfill, ingest

**Reading check**:
The run that checks what a Reading wrote before the user sees it: for each claim the reading added or changed on a page, it opens the source note the claim cites (and the email or meeting behind it when the note isn't enough), keeps what the source says, corrects a figure, name or date the source gives differently, and removes a claim no source supports or moves it onto the page's Uncertainties line; it never adds a fact. Until it ends, the reading's changes are held in a copy of the Rolodex no chat sees; then they land together, merged with whatever changed meanwhile. It spends the reading's own limit, which keeps a quarter of what is left for it; when the limit can't pay for it, the reading's changes land unchecked. It logs a `check` heading in log.md: "checked 14 claims, corrected 1, removed 2", or that it didn't check and why (`docs/adr/2026-11-25-a-rolodex-readings-changes-are-checked-before-they-land.md`).
_Avoid_: review, verification, audit (for the check), staging (for the held copy)

**Top block**:
The short block of fields at the head of a Rolodex page (handles, company, relationship, Left out, deals, who owes what, CRM link, labels) that the rest of Atlas reads, checked each time the page is written.
_Avoid_: frontmatter, header, metadata

**History**:
Every change to the Rolodex, newest first: who made it (Atlas or the user), why and when, each one undoable while nothing later changed the same pages. Saving an overview that says nothing is left out, as the page shows nothing to undo.
_Avoid_: audit log, revisions, changelog

**Source note**:
The Rolodex's short note of one email, meeting, document or message Atlas used: what it was, when, who, where it lives, and the exact words a page relies on. Never a copy of the item.
_Avoid_: raw file, citation, evidence row

**CSV upload**:
A CSV export from the user's CRM (any CRM) dropped on the Connectors page: each row lands in the Rolodex as a person, their company and deal, in the company CRM's word. A column Atlas doesn't know is kept as a fact by its header; the same file again adds nothing.
_Avoid_: import (for what the user does), sync

**LinkedIn connections file**:
The Connections.csv in the download LinkedIn sends the user, dropped on the Connectors page as the zip it came in or as that file. Each connection lands in the Rolodex through the CSV upload's path and ranks as a CSV row does, below what the person says in their own words (name, company, position, profile, an email when they share it, seen on LinkedIn), found again by their profile, so a fresh file shows who moved to a new company.
_Avoid_: LinkedIn import, LinkedIn sync

**Fact**:
One thing a Rolodex page says about a person, company or deal (a title, a phone, an amount), with the source note it rests on. The user's word outranks every source.
_Avoid_: field (for the kept value), attribute, enrichment

**Rank**:
Whose word a fact is, best first: the user's (stored as `user`), the person's own words (their signature), the company CRM (its fields and its notes), an outside lookup (anyone else's email). A shown value changes only for an equal or higher rank (a deal's next step follows the newest words instead, never over the user's).
_Avoid_: tier, priority, confidence

**Deal**:
A sale the user is working on with one company: where it stands, how much it is worth and the next step.
_Avoid_: opportunity, pipeline item

**Worth**:
What a piece of Atlas's work puts in play: the open deal of someone it reaches (a card's value, a meeting's stake), in that deal's own currency and its book. The engine works it out from the Rolodex when the work reaches an open deal. With no deal behind it, Atlas may estimate one with what it is for, its arithmetic and where the numbers came from (shown as a deal's figure marked "Estimate"); a missing worth alone does not determine Card category, and a financial estimate is distinct from an achieved benefit. The user may put their own figure on a card ("it's worth 30k"), which replaces Atlas's and reads "You said"; on a card with a deal it is that deal's amount. Figures in different currencies are never added together. A deal's amount in play is never money earned.
_Avoid_: value score, ROI, impact

**Month line**:
Home's financial summary below the greeting: In play shows supported potential Grow and Save benefits, and Realized this month shows benefits whose financial success condition was evidenced in the user's calendar month. Each distinct benefit counts once, currencies stay separate, and the cards that went with no Grow or Save figure (tagged Answer) are a separate nonfinancial count, its answers; a chat reply is none, and so is a card that changed only what the user keeps with Atlas (a Rolodex delete, a skill saved).
_Avoid_: ROI, guaranteed revenue

**Grow / Save**:
A worth's book. Save is keeping a customer: a renewal or an expansion (by the deal's name or the CRM's stage) or a deal with a customer Atlas has seen won before; Grow is new business. The broader meaning for Atlas's work is defined by Card category; this book remains the legacy deal-based distinction.
_Avoid_: new / existing, acquisition / retention

**Card family**:
What kind of thing a card asks of the user, which decides how it holds a chat's turn: a draft (its Send wakes Atlas; the turn goes on), a held action (Allow once, Always allow or Deny becomes the call's result), a payment, a rule ("Add rule?"), or Atlas's own. Each card kind belongs to one family (`atlas/card_kinds.py`; `docs/adr/2026-10-30-chat-cards-follow-one-card-workflow.md`).
_Avoid_: card type (a card kind), category (that is Grow, Save or Answer)

**Card category**:
Grow, Save or Answer describes the supported financial outcome of Atlas's work across the user's business and personal life: Grow adds money, Save keeps money or avoids spending or loss, and Answer has no supported attributable financial connection. Borrowed or invested money (a loan, a grant, an investment) is Answer with its amount noted, never money made; time saved, a hire avoided among it, is Answer and never money; tax credits and rebates are Save; a discount given to win a deal counts at the net amount; a payment (a purchase, a credit spend, a website's Pay) is never Grow, and is Save only when paying avoids a loss the evidence states (a late fee, a paid service lapsing, an early-payment discount), its figure that loss and never what is paid, else Answer. Every card uses the same meaning regardless of how the work began; a missing deal or unknown amount does not force Answer, and the category alone establishes neither a monetary figure nor a realized or attributable result. The card's tag, at the end of its top line, shows Grow (blue) or Save (dark red) only beside a figure, as "$14,000 Grow", opening what the money is for ("Contoso's Q1 expansion") and how it was worked out. With no figure it shows Answer, grey, whatever Atlas chose. Every card on Needs you carries its tag once open, a question card included, and so does every Result; a paused, failed or stopped card's pill says its state alone (Card layout); a card in a chat and a document show none. A row in a list (Needs you, Home's Today's output, What Atlas did) shows only its money, the book's word beside the figure, and nothing where its card says Answer.
_Avoid_: book (a worth's Grow or Save), value, earned

**In play**:
Supported additional money the user could gain or save if a financial goal succeeds, known or estimated, rather than a claim that the benefit has already been realized. The same benefit counts once however many cards support it, and the result of work that prepared drafts carrying money counts through those drafts, never beside them; a card the user dismissed (or Atlas withdrew or replaced) counts no more; Home's waiting line, its month line and What makes it up all read this one count.
_Avoid_: money earned, money already saved, realized result

**Card valuation**:
The financial assessment of work Atlas has already prepared as a card, independently investigating relevant connected records, historical outcomes and public information to determine Grow, Save or Answer and an eligible conditional amount. The card and its linked context are the starting point, not the limit of that financial investigation. It runs once for a card, and again only on a real change to what the card is about (its words, the user's direction, its Open item's facts, an admitted change in an app it read) while the card is still followed; a memory change re-checks no card (docs/adr/2026-11-04-money-checks-rerun-only-on-a-real-change.md).
_Avoid_: event triage, card generation

**Card amount**:
The single monetary figure on an eligible Grow/Save card for the user's additional financial benefit if its supported goal succeeds, estimated when necessary and without discounting it by the chance of success. Pre-meeting briefs, post-meeting briefs, morning views and file cards carry no amount; an amount is neither a time-saved measure nor separate short- and long-term figures.
_Avoid_: time value, probability-weighted forecast, pair of forecasts

**Financial outcome**:
A specific result that can add or save money for the user, including sales, paid work and personal expenditure. Several pieces of Atlas's work can support the same outcome without creating separate copies of its benefit.
_Avoid_: deal (only a sale), card value

**Realized outcome**:
A financial outcome whose explicit success condition has been met with supporting evidence. Its secured, earned or received amount retains that financial stage; realization does not by itself establish Atlas's attributable contribution.
_Avoid_: cash received (unless that is the success condition), money generated by Atlas

**Benefit allocation**:
A finite portion of a financial benefit belonging to a specific obligation, transaction or recurring period. Its identity distinguishes a genuinely new portion from another card, observation or financial stage describing the same money.
_Avoid_: card amount, lifetime total

**Financial baseline**:
The user's expected financial position without a proposed action, over the same period and commitments, supported by available evidence and stated assumptions. It is the reference for identifying additional benefit, including earnings displaced when new paid work replaces existing work.
_Avoid_: current income (alone), guaranteed alternative

**Expected contribution**:
The estimated additional financial benefit Atlas's work is expected to create, distinct from the full amount in play and supported by explicit assumptions and uncertainty. An unknown contribution is not zero and is not established merely by classifying work Grow or Save.
_Avoid_: money earned, deal amount, guaranteed benefit

**Attributed contribution**:
The share of an observed financial result credited to Atlas's work, with the evidence, attribution method and remaining uncertainty retained. A result occurring after Atlas acted does not alone establish how much Atlas caused.
_Avoid_: full outcome amount, guaranteed attribution

**Relationship**:
What someone is to the user: a client, prospect, partner, investor, advisor, vendor or someone personal. The user's word, or Atlas's with proof; without proof, Atlas's is only a guess, shown as a suggestion.
_Avoid_: label (that is the user's own word), type, standing, category

**Going cold**:
Someone the user works with who has been quiet twelve days or more after both sides had written.
_Avoid_: stale, at risk

**Lapsed**:
A step someone owes on a Rolodex page, the user's or theirs, with nothing between them for three weeks or more and no due date still ahead. Atlas no longer pushes it as live: a lapsed step of the user's is never Next on the page, which names it as still open from then and offers a check-in instead; one of theirs is never Waiting on; and the page's overview shows no next step unless something owed is still due ahead.
_Avoid_: stale, expired

**Dormant**:
Someone quiet sixty days or more with no deal open, past going cold; the user reads it as "quiet".
_Avoid_: inactive, lost, dead (that is the user's word)

**Strength**:
How strong the user's tie with someone is, 0 to 100, worked out from the last six months of real touches: how often, how lately, whether they answer and the meetings held. Someone who never wrote back or met has none.
_Avoid_: score, warmth, relationship health

**Within reach**:
Someone with a Rolodex page the user has never been in touch with, tied directly on the pages to someone they have, who could introduce them.
_Avoid_: second degree, warm intro, network

**Merge**:
Making two Rolodex pages that are one person or company into one. Atlas merges when it is sure and otherwise leaves them apart; it never asks the user. Any merge can be undone from History.
_Avoid_: dedupe, link, combine

**Left out**:
Someone Atlas drafts nothing to, because they asked not to be written to (`them`) or the user said so (`user`).
_Avoid_: do not contact, blocked, suppressed

**Forgotten person**:
Someone the user told Atlas to forget from the Rolodex: their page and every line about them are gone, History included, and no reading lists them or gives them a page again, from any source, until the user asks Atlas in their own words to keep a page on them. A company page the user forgets, a line they forget and a page they tell Atlas to stop keeping stay out the same way, and memory keeps none of them either unless the user asks for it in their own words. Unlike Left out, Atlas keeps nothing about them but the names and handles that keep them forgotten; if they ask not to be written to, or were Left out when forgotten, a page of their address alone keeps them Left out. Forget everything keeps those pages too.
_Avoid_: blocked, deleted contact

**Pitch**:
Someone selling to the user; kept apart from the people the user works with.
_Avoid_: spam, cold outreach

**Colleague**:
Someone on the user's own team: anyone at the user's company's web address unless the user says otherwise, or whom the user calls one. Colleagues show under Colleagues, apart from the people the user sells to.
_Avoid_: coworker, internal contact

**Robot**:
An address that sends bulk or automatic mail: a newsletter, a mailing list, a no-reply address. The Rolodex never gives one a page.
_Avoid_: bot, machine, junk

**Label**:
The user's own word on a person ("VIP", "Board"); Atlas never writes one.
_Avoid_: tag

**Story**:
Every touch with someone, newest first, one line each, on their page; the meetings ahead are kept apart from it.
_Avoid_: timeline, history, activity

**Fix box**:
The box on a person's page where the user says in plain words what Atlas has wrong; Atlas reads the words into the record as the user's word, changing only what the words say.
_Avoid_: amend box, edit form, correction (that is a message sent while a run is going)

**Trail**:
The record of everything Atlas has done for the user. The user sees it as "What Atlas did".
_Avoid_: log, history, activity feed

**Receipt**:
What a Trail record that went out opens beside the list: exactly what went and to whom, when, on whose say-so (the user's yes, a routine, the user's ask) and its worth with "How?". The engine's own record of a callback arriving is a delivery receipt, not this.
_Avoid_: details, log entry

**Inbox run**:
The Rolodex's reading of the user's mail, calendar and CRM as one Trail row a day, with what it read and how many runs ended that way.
_Avoid_: sync, sweep log

**Dictate**:
Speech turned into text and typed into whatever app is in front.
_Avoid_: transcription, voice typing, dictation door

**Take**:
One Dictate, from the key press to the text landing in the front app.
_Avoid_: recording, session, utterance

**Compose**:
Asking Atlas about the window in front: it reads the window and highlighted text when permitted, then answers or acts in the capsule. Private windows, browsers whose private mode Atlas cannot check, password managers and sign-in pages stay unseen; Atlas uses the user's words alone and says it did not look. Written text reaches the app only when the user accepts it. In Atlas's own window, Compose works the page instead: words that match a say phrase do what clicking it does (a change after a 5-second Undo; a spoken "approve" decides the approval card once it is lit for a yes, after a confirm the first three times for its kind; never a click-only card), and anything else goes to a question Atlas waits on in the chat (as the user's answer, after a 5-second Undo), the open chat, the page ask, or a new chat. While the capsule still shows something, the words go to the capsule first.
_Avoid_: command mode, command door, assist

**Say phrase**:
A quoted phrase Atlas shows beside the user's Compose key ("Approve", "Do it", "Take Atlas's pick") that does the same thing said over Atlas's window as clicked. On every page, each page's name ("open Approvals", "open What Atlas did") counts as one too; a page's own phrase with the same words comes first. Only a page's name opens a page: a question ("What did you do today?") is asked in a chat, printed or not. Loose wording counts ("hand it over" for "Do it"); when two phrases fit, Atlas asks which, and a phrase that sends runs from loose words only with a plain "send", "approve", "yes" or "go ahead".
_Avoid_: voice command, hint, chip

**Suggested ask**:
A question or request Atlas suggests on a page ("Draft the breakage plan for Sasha", "Where did Priya agree to the three-year term?"): something Atlas would do, its label a verb naming the real person, company, meeting or document. One structured call writes them from what the page shows and its **Suggestion ground** (`page.suggest`); a recorded meeting asks when viewed, once its write-up is read. At most three, each a say phrase, each resting on a fact, none an **Ignored suggestion**; none when nothing on the page earns one. No page carries a fixed list. What a page showed and which was picked, by click or by voice, is recorded by its **Suggestion place** (`suggestion.shown`, `suggestion.picked`).
_Avoid_: canned prompt, example question, chip

**Day starter**:
What an empty new chat offers before the user types: up to two things from their day (the words
that go in the box and where they came from, "Dana is waiting on your reply") and up to four to
try (a label and the start of a sentence the user finishes). Atlas writes them ahead from the
user and day parts of the **Suggestion ground** (`starters.today`), after each Round and when none
fit the day as it is; a from-the-day starter shows only while the fact it rests on stands. Home's
door line and an empty Needs you say the first.
_Avoid_: starter prompt, chip

**Suggestion ground**:
What code looks up before Atlas writes a page's suggested asks: who the user is (name, own addresses, memory, connected apps, skills, latest chats), their day (on a page with a subject, only what touches it), the page's subject (a meeting, a person, a company or a document, by the id the page names, with what Atlas already prepared for it; on a list, the people its lines name), what was asked on the page before, the suggestions the user picked lately anywhere and those ignored there. Typed data from the engine's own store, sent bounded and fenced as material (`atlas.page_ground`). A suggestion is kept while the parts it can rest on stay the same.
_Avoid_: context, user profile

**Suggestion place**:
Where Atlas's suggestions were shown, which what the user was shown and picked is recorded by: a page that is one thing by its subject (a meeting, a Rolodex page or a document, by id), a list page by its kind and title, or a place of its own with no id (the day's starters, `starters`). Kept in `suggestion_events` with the user's day, 30 days at most; a single Forget takes what it recorded naming what was forgotten (a forgotten person also by their first name alone), and Forget everything takes it all.
_Avoid_: screen, surface

**Ignored suggestion**:
A suggestion shown in one **Suggestion place** on a third different day of the user's within 14 and never picked there, matched by its label as said (no case, no punctuation; `suggestion_events.IGNORED`). It stays ignored for 14 days from its first show on that third day, though it is no longer shown: code drops it there and the model is told not to offer it.
_Avoid_: dismissed suggestion, rejected chip

**Stand-in word**:
A short word said over Atlas's window ("yes", "send it", "not now", "skip") that stands for a verb on the lit card rather than naming a say phrase on screen. A say phrase on screen always beats it: "Do it" on a person's page runs that page's Do it, never a yes to the lit draft.
_Avoid_: plain word, magic word

**Conversation target**:
Where words said over Atlas's window go when they are no say phrase and no word for the lit card: a question Atlas waits on in the chat on screen (as the user's answer), else the open chat, else the page ask, else a new chat that Atlas switches to, with Back to the page the user was on.
_Avoid_: fallback, default chat

**Chord**:
A voice binding chosen for Compose or Dictate on Mac or Windows: a physical keyboard key with exact modifiers (such as ⌥Space), a modifier-only combination, or a middle/side mouse button with modifiers. Modifiers can mean either side or a specific left/right key. Dictate can also keep fn on Mac or Right Ctrl on Windows. Each binding is Hold (held talks, a quick tap starts hands-free) or Tap (every press toggles).
_Avoid_: hotkey, shortcut (that is the system's hold on the chord)

**Press**:
One use of the Compose key, from the key going down to Atlas's answer: the user's words and what was in front, one message in their Compose session.
_Avoid_: take (a take is one Dictate), turn

**Helper**:
The native per-OS binary that hears hotkeys, captures the front window, types into other apps and, for Apps, drives one app in the background.
_Avoid_: sidecar, daemon

### The user's apps

**Hosted catalog entry**:
A named app Atlas can connect to through a server its provider runs. The entry identifies the
service; each connected account and the tools the user enables remain separate. An entry can be
listed while connection is not yet available.

**Provider**:
The company whose sign-in or key a connection uses: Google, Microsoft, Slack, Notion, Linear, Figma, HubSpot, Salesforce, Pipedrive, GitHub, Apollo, Instantly, Clay, a public research source (ScrapeCreators, YouTube, X, Xquik, Reddit), Meta (for WhatsApp), an app of the apps table (Attio, Close, folk, Streak, Day.ai, Affinity, ActiveCampaign, Copper, Nutshell, Hunter, Prospeo, RocketReach, Anymail Finder, Findymail, Lusha, LeadMagic, Dropcontact, Bouncer, SignalHire, Tomba, Icypeas, FullEnrich, ZeroBounce, TheirStack, Store Leads, Explorium, Coresignal, Smartlead, n8n, Intercom, Calendly, Fireflies, Dropbox, Gamma, Canva, Miro, Atlassian, Asana, monday.com, ClickUp, Todoist, Airtable, Zoho CRM, Zoho Desk, Firecrawl, Mailgun, Exa, Apify, Bright Data, AgentMail, Twilio, Microsoft Dataverse or Glean), or one of the user's money apps: Stripe, Link, Ramp, Brex, Mercury, Expensify, Navan, QuickBooks, Xero or Zoho Books. One sign-in covers all of that provider's products the user allowed.
_Avoid_: platform, vendor, service

**Own app**:
The OAuth app a user of a Self-hosted Atlas registers with a provider in their own account, so Atlas signs in to that provider through it rather than through an app of Esoteria's: the Connectors page shows the provider's steps and the return address to register, the user pastes its client ID and secret once, and Connect then works as with Esoteria's app. Offered only where Esoteria's hosted client isn't set up; where the Built-in app is, it is an alternative under "Use your own Google app instead" (Microsoft's and Slack's likewise), and signs in in its place while saved. Replaced or removed only while nothing is connected through it. Slack's sign-in can't return to an Atlas on the user's computer, so the user makes their Slack app from Atlas's manifest and pastes the User OAuth Token it shows instead, each token a connection.
_Avoid_: custom OAuth app, BYO client, developer app

**Built-in app**:
Esoteria's desktop app with Google, Microsoft, Slack, Linear or GitHub, whose client the official Mac download carries, so a Self-hosted Atlas connects them with Connect alone: the sign-in comes back to the engine on the user's own computer, and the token exchange goes from there, never through Esoteria's server. Slack takes only an https return address, so its sign-in passes through Esoteria's return page, which sends the browser on to the engine's port. Used where Esoteria's hosted client isn't set up and the user saved no Own app. Google holds it to 100 users until it verifies the app; Slack lets it read 15 messages a minute of channel history until it lists the app. GitHub's comes back nowhere: it signs in by code (a Sign-in by code).
_Avoid_: desktop client, embedded client, bundled app

**Sign-in by code**:
A sign-in that comes back nowhere: the vendor gives a code, the Connectors drawer shows it with a button that opens the vendor's page, the user types it there, and the engine asks the vendor, as often as it says, until they have. Ends connected, with the code run out, or refused, said in plain words. GitHub's Built-in app signs in so.
_Avoid_: device flow (in what the user reads), pairing code

**Pasted key**:
A key the user makes at a vendor and pastes in a connector's drawer in place of a sign-in or an Own app (Linear's personal API key, a GitHub personal access token, Figma's, Pipedrive's API token, a Notion internal integration's secret). Atlas refuses one that doesn't start as the vendor's keys do, checks the rest with one read before keeping it, and reaches the account as a sign-in would. It never refreshes; a key the vendor stops taking needs reconnecting. A Notion key reads only the pages shared with its integration.
_Avoid_: token (alone), API secret, personal token

**Apps table**:
The one list of the CRMs, prospecting, scheduling, document and project apps Atlas reaches beyond its own connectors (Attio, Hunter, n8n, Calendly, Asana and the rest), an entry each: its shelf, how Atlas reaches it (its MCP server or its API), how the user connects it (a sign-in, or a key Atlas tests with a free read before keeping it), what its tile says, whether it is switched off, the read that says who the user is there, and its sheet: what it never offers, what it reads or changes at no cost, what spends credits and what launches a campaign. Adding an app is adding its entry and naming its provider wherever the wire and the desktop list providers and their sign-ins.
_Avoid_: registry, catalogue (a catalogue is an API's list of actions), app config

**App action**:
One thing an app of the apps table can do for Atlas, such as Hunter's List-Leads-Lists: a tool its MCP server lists, or a method of its API's catalogue, the same either way. Atlas finds one with `SearchAppActions` and runs it with `RunAppAction`; its app's sheet says whether it is a free read (runs at once, even in Compose), a change (a free change the sheet lists, or, off the Find people and Research shelves, anything it doesn't list: on an exact Apply card, never in Compose), spends credits (on Find people and Research, anything the sheet doesn't list: a cost card), launches a campaign (a launch card) or is never run.
_Avoid_: tool (the model's word for what Atlas offers it), method, endpoint

**Product**:
One of a provider's apps that the user can allow or refuse on the provider's sign-in page, such as Gmail, Google Calendar, Outlook or Teams. Atlas uses only the products the user allowed.
_Avoid_: scope (the permission behind a product), app, integration

**Connection**:
One of the user's accounts in an outside app that Atlas is linked to, such as their work Gmail, one Slack workspace, one Notion workspace or one Instantly workspace. A user can have several, even in the same app. Each keeps its settings: the answers the user gave when connecting it, such as whether something already records their Instantly emails in their CRM.
_Avoid_: integration (the code that talks to an app), connector, account

**Regional API connection**:
A Connection bound to a verified data center and account identity during setup;
changing the Mailgun sending domain or Zoho Desk organization requires connecting again.

**Repository**:
A GitHub repository the user picked when connecting GitHub: the only code on GitHub Atlas reads or changes.
_Avoid_: repo (in what the user reads), codebase, Project

**Project folder**:
A git project in the user's home folder on their Mac: its name (the folder's), its path, its current branch, and the GitHub repository its `origin` names when that is on GitHub. Atlas finds one without running git in it, and it need not be a Repository: the user never picked it for Atlas, and it may not be on GitHub at all.
_Avoid_: project (alone), local repo, checkout, clone

**Side copy**:
A second working copy of one of the user's Project folders, made for a Coding job on their Mac and sharing the project's history, in which the job works on its Work branch while the user's own copy, its open files and uncommitted changes stay as they were. Atlas clears it away once the job is deleted, or once the job finished and the branch it ended on is done with (merged, its pull request closed, or deleted); the branch itself stays in the project.
_Avoid_: worktree (in what the user reads), clone, sandbox copy

**Work branch**:
A branch Atlas made in a Repository or a Project folder for a Coding job's changes, the branch Atlas pushes and opens a pull request from. A job on a Mac may make, rename or switch to another branch, and Atlas pushes the one it ended on instead. Outside a Project folder the user's other branches change only through a pull request a person merges; in a Project folder they are shared with the job's Side copy, so a job there may also make, move or delete them, though only the branch it ended on leaves the Mac.
_Avoid_: task branch, Atlas branch

**CRM**:
The system the user's company keeps its customers and deals in, such as HubSpot, Salesforce or Pipedrive. Atlas reads it into the Rolodex and makes supported reversible changes within the user's request, and a write-up's Deal update after a call. Outbound communication and protected changes still need the applicable approval.
_Avoid_: CRM for Atlas's own record (that is the Rolodex)

**CRM account**:
One company's account in a CRM, which the user and their teammates share. A CRM connection is the user's own user in one CRM account; the records that user owns are the user's, and the rest are teammates'.
_Avoid_: portal, hub, org, instance (each CRM's own name for it); workspace (that is Slack's)

**CRM link**:
A Rolodex record's tie to one record in the user's CRM: which CRM account it is in, the CRM's own record, and whether it is the user's or a teammate's. Atlas changes an existing CRM record only through its link; a newly created observed person receives a link after verified read-back.
_Avoid_: mapping, sync, CRM id (that is only the CRM's half)

**Workspace**:
A shared space in Slack or Notion that the user belongs to. Each connected workspace stays distinguishable. Slack access covers the user's allowed conversations; Notion access covers the pages the user selects.
_Avoid_: team (Slack's API name for it), org; never a profile

**Obsidian vault**:
The folder holding the user's Obsidian notes. The user chooses which Obsidian vault Atlas can reach on each computer; Atlas looks up and edits its notes when asked.
_Avoid_: vault (alone: that is the user's saved logins), notebook, workspace (for an Obsidian folder)

**Shared channel**:
A Slack channel the user's workspace shares with another company, often a buyer's. Everyone in it from either company sees what is posted there.
_Avoid_: Slack Connect channel, external channel

**Event**:
News from a connection that something changed: a new email arrived, a meeting moved. An app that can tell Atlas does so the moment it happens; Atlas also looks across every connected app at regular times for work to pick up. Every valid distinct event from an enabled source is kept: an event routine's reaches Atlas as that routine's work, and one headed for ambient work wakes Atlas only when the Decision model says so; only unverified, duplicate or unchanged deliveries stop short, and Atlas's own echoes are kept as evidence. An event that wakes Atlas is that run's trigger.
_Avoid_: notification (that is Atlas telling the user), webhook, push (ways an event is delivered), trigger

### Proactive work

**Proactive work**:
Useful work Atlas initiates without the user asking for that particular task: from an event, a connection assessment, an Open item's check or a round. Atlas investigates and prepares it privately, then brings the user a card when there is something useful to act on or know, or a decision is needed. An effect it prepares follows the user's permission level and Auto Review, which is told Atlas started the work, under the fixed floor (money, deletes, access changes, mass or attached sends keep their card); an email or Slack message keeps its draft card unless the user said otherwise; only work the user asked for keeps scoped Stacked execution.

**Ambient work**:
Proactive work Atlas does from its standing purpose when no accepted event routine owns an observation. An observation an event routine owns never falls back to ambient work, even after that routine is paused, edited or stopped; one its Routine filters turned away was never its own.
_Avoid_: default handling, unowned event

**Decision model**:
A cheap, fast model that reads each event headed for Ambient work, with the thread it belongs to, the user's Open items, their rules and their standing checks, answers a fixed set of yes/no questions, and wakes Atlas only when one says yes and no stop question applies. An email or chat message no person wrote (a CI run, a bot, a no-reply sender) stops unless the user asked Atlas to watch that thing, it ends an Open item, or it is surely about a buyer or the user's money (a lead form, a signed contract, a booking, a customer's failed payment); a calendar, document, issue or record change is never held by that stop. It never drops news about an Open item the user asked Atlas to watch while Atlas still tracks it: an event on a source the item cites wakes Atlas without asking it, and one it matches to the item wakes Atlas whatever its stop questions say, so the Wake-up decides what to tell the user. Its wake starts the Wake-up. An event routine's events and Atlas's own timed looks don't pass through it.
_Avoid_: judge, triage, classifier, filter (a Routine filter is different)

**Connection assessment**:
Atlas's initial investigation of a newly connected source for what needs the user now, starting from its recent activity: someone waiting on a reply, a promise or deadline coming due, a meeting to prepare for. It brings a card only when the user needs to decide or do something and otherwise finishes quietly. A connection being available does not prove its data is ready or that ongoing monitoring is installed.

**First useful discovery**:
The first supported sales finding or useful prepared work Atlas brings from the user's conversations, with evidence and value the user can recognize without supplying more information. It may reveal an unanswered customer or prospect request, an outstanding promise, or an interested buyer's stalled conversation.
_Avoid_: Champion Tracker (job-change tracking is a distinct capability), first look (a saved source snapshot)

**Observation**:
One verified change from a connected source or Device as Atlas keeps it: the source, connection, resource and version, saved before the provider is acknowledged and independently of the work it starts. A repeated delivery of the same version is the same observation; one whose owner is paused or awaits the user's choice stays retained until it can be admitted.

A task's **source snapshot** pins the durable observation sequence before source preparation or
model execution. Distinct receipts advance that sequence even at the same timestamp. Helpers
inherit the snapshot; restarting work preserves it, and only a genuine fresh event-source read
can refresh it for a new draft. An older review card keeps its own invalidation.
_Avoid_: notification, held event (Held is a meeting with proof)

**Fresh read**:
The source an observation names, read again just before its work starts and given to Atlas as its own message, never the user's: when it was read, which version, and what it left out. It replaces the first look, the snapshot saved when the change arrived. What the work does when the read can't be made is one rule for every source: work the user stopped or proactivity switched off is left alone or made ready, never asked about; a changed binding or grant ends it unseen; a source that may answer again is tried again quietly first; and only then is its card stuck.
_Avoid_: refresh (a token's), sync

**Delivery receipt**:
The engine's durable record that a verified callback or delivery arrived (a Graph state, a Device or custom-webhook delivery), kept to drop duplicates and fence late deliveries. Not a Trail Receipt.

**Messaging event**:
Authenticated evidence from a messaging provider: an inbound message or a status for one message on a connected business phone. Accepted, sent, delivered and read are different observations; an absent later status does not prove failure.
The `messaging` connection capability serves reads of this retained evidence for Twilio and WhatsApp Business; other connected apps do not satisfy it.

**Event binding**:
A protected profile-local record tying a callback route to one exact connection, its selected resources and secret, and for an event routine that routine's revision. Callback content never chooses the binding or the profile.
_Avoid_: subscription (the provider's side of it), webhook

**Wake**:
A due signal that makes Atlas read a source again or revisit an Open item: a provider notice, a quiet quarter hour on a Gmail or Google Calendar Google is set up to tell Atlas about (Google's notices can be lost, so Atlas reads it anyway), three minutes passing on mail nothing tells Atlas about (a Self-hosted Atlas has no push), an approaching meeting or an Open item's next check. It carries no content, and a notice arriving during a read leaves another wake due rather than being lost.

**Echo**:
A source change Atlas itself made, such as its own sent email or Slack message, known by that send's exact successful receipt. An echo is progress evidence and does not restart the same work; the user's own independent changes are never echoes.

**Rejected notice**:
A notice an app sent one of Atlas's receivers that it refused before reading anything (an unknown route, a bad or stale signature, another workspace or team, a kind of change Atlas doesn't follow, an issue the user isn't involved in), kept 7 days with its provider, route and reason, never its content, and logged. A signed Linear delivery Atlas doesn't use is answered 200 all the same, so Linear never disables the webhook. A notice Atlas couldn't check for a failure of its own (Google's signing certificates wouldn't download) is not one: it is answered 503 so the app delivers it again.
_Avoid_: dropped event, failed webhook

**Gap**:
A span of a source's changes a reader could not read, kept with its start and end, why (an expired change token, a lost sync, transcript notices that lapsed) and whether the reader recovered what changed in it (yes, partly, no), so "Atlas may have missed changes between 9:00 and 9:40" is a fact. Kept 90 days; an unrecovered one raises an alarm.
_Avoid_: outage, missed events

**Passed over**:
An item a source reader saw and deliberately did not keep as an Observation, with why: Promotions, spam, the bin, junk, a draft, an Echo of Atlas's own send, a shared drive's own change, a webhook delivery to a routine not switched on, a reader's first read of a conversation, calendar, drive or chat, which takes what is there as already known, or an email Atlas couldn't record, set aside once so the mail after it still comes. Kept 90 days with the item's id, sender or author and subject or title, never its body, so an Admin can tell "never seen" from "seen and passed over" (`atlas trace why`). It never wakes Atlas and is never shown to the user.
_Avoid_: skipped, filtered, ignored, dropped (an Observation that never became work)

**Source health**:
Whether one product of a connection tells Atlas of changes right now: Monitoring, Needs setup, Paused, Interrupted, Unavailable, or None for an app that tells Atlas nothing, as `source.list` reports and Connectors shows under Monitoring. Connected is not monitoring, and health never grants permission.
_Avoid_: status (that is the connection's sign-in), sync

**Product capability**:
A source's documented event families, current-read interfaces and setup/grant prerequisites, or
explicit unverified/on-demand gaps. This declaration is separate from source health and never
grants runtime permission.

**Open items**:
Atlas's private working document for everything the user has going on: work they owe or are owed, goals and plans in progress, periods such as a trip or leave, and decisions still to make, one block per item in `OPEN_ITEMS.md`, which Atlas reads whole before it opens an item or makes a card. Atlas adds, updates and closes entries as work progresses; it has no page or card of its own, and Atlas creates a card separately when there is something useful to tell or ask the user.

**Closed items**:
Every Open item that is over, kept forever with when and why it closed (done, not needed, dropped, or merged into another item), so news about something finished is recognised as such. The card telling the user an item is over closes it. Real new news about one reopens it as it was. A stopped item is not closed: it stays an Open item until the user resumes it.
_Avoid_: archive, resolved items, history

**Open item**:
One thing the user has going on, short or long, kept in mind until it is over, whether the user mentioned it or Atlas found it: a reply owed, a deal being worked, a quarter's quota, a trip, being out of office. It keeps what it is, when or how it ends, what's next, whose job that is (the user's, someone else's, Atlas's only when the user asked Atlas to do it, or nobody's while it waits for a date or an event), when to look again, and its notes: a short current summary of what Atlas knows, rewritten as things change, never a progress log. It points to the runs that worked on it, the newest few by session with how each ended (Work so far), which later work opens when it needs what they found, drafted or left. Most have no card; every card Atlas brings on its own belongs to one, from the first time its work writes that item, and an item merged into another hands it on. A deal is an Open item only while something is going on with it.
_Avoid_: task (a task is one execution), Commitment (a commitment is one kind of pending work)

**Open item check**:
Atlas looking at an Open item again when its Next check comes due: a Wake-up on the item, its row
in the Wake-up inbox, its card straight to the user like any Wake-up's ("Atlas's check"); an item
one of the user's chats opened comes back to that chat instead (a Comeback), its row the same. The
Next check on the item is its one timer; the item keeps whose work its check finishes, so a check
of something the user asked Atlas to follow keeps what the user allowed. A check that fails tries
again later, quiet the first time; when the failure repeats the item gets one Stuck card, which
the next check that ends takes away; one that ends with no later Next check leaves the item
waiting for news
(`docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md`).
_Avoid_: check routine (the hidden routine of the release before), follow-up job

**Comeback**:
Atlas's own turn in one of the user's chats when the Next check of an Open item that chat opened
comes due and the chat is quiet, in place of a Wake-up. Nobody wrote, so it owes no reply: it does
the private work it offered, looks again, and speaks only for news, a changed recommendation, a
close deadline, or once to ask again for the decision that is still the user's. A draft, approval
or question it raises is a card in that chat. It waits while the chat has a turn unfinished or
proactivity is off; an item whose chat was deleted, or that Atlas, Compose, an ask box, a card's
discussion or a routine's run opened, gets a Wake-up. One that speaks notifies once ("Atlas
wrote"), opening the chat
(`docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md`).
_Avoid_: nudge, reminder, follow-up message

**Outcome source reference**:
An exact source, connection identity and resource attached to an Open item, optionally with a
version, URL and quote. It links evidence across apps and yields matching candidates, and work
Atlas started itself is shown the open item that already cites one before it adds a second; it
does not merge obligations, establish completion or grant permission by itself.

**Notification**:
Atlas telling the user, outside its window, that a card is stuck or needs them (a yes, an answer, a sign-in): once, when it first does, naming what it needs, and again only when it needs them afresh. A finished run or something only to know never notifies, except what a routine the user asked for in a chat found, which Atlas says in that chat and notifies once, and a Comeback's message ("Atlas wrote"), which notifies once and opens its chat.
_Avoid_: alert, notice, ping

**Writing first**:
Atlas notifying the user when they aren't in the conversation: a card from its own work, a routine's or an Open item check's, one it posts by itself in a chat, or a Comeback's message. The user says when and how often in their chat or on a card, an aside included ("you check in too much", "not before 9am"), and it holds from then on: outside their hours those notifications wait until the hours open, while the work, routines and Rounds still run and their cards wait on Needs you; past their number a day a card from Atlas's own work arrives quietly unless urgent, while routines and follow-ups they set up still notify within their hours. Their chats with Atlas are never held. What to raise or skip is a Preference in memory.
_Avoid_: proactive messaging, quiet hours

**Card attention**:
Whether an Atlas card is showing, set aside until the next morning by the user's Not now, or
gone by their Dismiss (a result's Dismiss takes the approval cards its work prepared with it),
which What Atlas did can bring back; a dismissed card whose work gets stuck comes back by itself,
one set aside comes back when its morning comes, at once when the user presses Undo on the toast
that says when it is back, or at once (and notifies) when its work needs the
user afresh, and Dismiss on a stuck or question card stops its work too, though never the Open items it follows: they keep their checks. A Finding the user never touches fades off Home at the end of their working day. Atlas withdraws a card of its own
itself when its ask is already done or no longer applies (the user replied in Gmail), its Open item closed, a redo replaced it or its End time passed: its
unfinished work stops, and What Atlas did shows it "Withdrawn by Atlas" with the reason and Bring
back. Attention is separate from the unfinished outcome and action permission. A reply the user
dismissed, or saved to their Drafts, isn't proposed again by work they didn't ask for until a
newer email arrives on its thread. After the user's Dismiss of a card of Atlas's own work, its
place asks why for a few seconds (**Dismiss reason**): Not useful, Already handled, Wrong time or
Stop bringing these, one tap, optional, kept beside the dismissal for what Atlas learns.
**Stop bringing these**, in the card's More menu or as that reason, keeps a Preference in the
user's name (`Stop bringing me cards like "<heading>".`); it is offered only on Atlas's own work,
never on a chat's card or work the user asked for.

**Live card**:
An Atlas card in front of the user now about an Open item: shown, neither set aside nor
dismissed, not withdrawn, and not a Finding that faded off Home. Work that reads the item sees its live cards. News about something
a live card already asks **joins** that card: the card's work carries on with the news, so the
user never sees two cards for one decision. News never waits behind the user's decision: a card
waiting on them (a draft, an action to approve, a question) that the news changes is withdrawn,
saying what changed, and the work with the news brings the card that holds now; one the user is
working on gets the news as a note on it. Something that asks the user a different thing is a
card of its own.
_Avoid_: active card, open card

**Communication evidence**:
Short supported source facts retained with a proactive card to explain its useful result or
card category. They can support an estimated opportunity without claiming verified earnings
or savings and never grant action permission.

### Campaigns

**Stacked approach**:
Sales work Atlas carries out using the user's connected tools and those tools' allowances.
_Avoid_: bring-your-own-stack, stacked mode

**Stackless approach**:
Sales work Atlas supplies as its own service, with a dollar amount the user accepts before the paid work begins; the user need not connect the tools that supply it.
_Avoid_: Atlas-owned providers, stack labs, pass-through, "Atlas runs it"

**Mixed approach**:
Sales work that uses the user's connected tools for some steps and Atlas's own service for others; only the Atlas-supplied work has an Atlas dollar amount to accept.
_Avoid_: hybrid stack, list mix

**Campaign**:
Outreach Atlas prepares for the user from one ask: it finds and qualifies people, researches them, prepares the requested sequence for exact review and drafts answers to their replies, keeping what happened whether or not the user has a CRM. Sends wait for their action-specific approval. When requested record-keeping uses a selected supported CRM, actual activity is recorded there and missing observed people are added; CRM failures remain separate from sending.
_Avoid_: play, blast, outreach (for the whole of it)

**Campaign plan**:
The current versioned intentions for one campaign: required results, audience/count/exclusions,
sequence, selected connections, sending time/window and effective workflow versions. A plan retains
what the user wants; it does not grant execution authority or establish performed results.

**Campaign outcome**:
A retained authenticated provider observation for a campaign, with its connection and external
message/lead identity. Acceptance, scheduled work, confirmed sends, delivery and replies are distinct.

**Sales quote**:
Atlas's offer to supply a stated piece of sales work for no more than a stated dollar amount, accepted by the user before that paid work starts.
_Avoid_: cost card, reservation, estimate

**Stale quote**:
A Sales quote that can no longer be paid at its prices: Atlas priced it a day ago or more, or a price it was priced with has changed since. Its card says it has gone stale; Change in words, or a fresh quote, prices it again.
_Avoid_: expired quote, old quote

**Atlas balance**:
The prepaid dollars a user holds with Atlas for Atlas-supplied sales work; accepting a Sales quote sets its amount aside, and only the settled charge leaves it.
_Avoid_: credits (a user's allowance inside one of their apps), wallet, account balance

**Testing grant**:
The one-time $1,000.00 every Profile's Atlas balance starts with while Stackless is tested: testing money, not money the user paid.
_Avoid_: free credits, bonus, top-up

**Blitz share**:
A Profile's part of Esoteria's one Blitz key, which the operator sets in its configuration so that every Profile's together stay within Blitz's limits: requests a second, and records in a calendar month. Atlas's lookups keep to it; a Sales quote that could use more than it has left holds Pay back. Without one, a Profile is offered no Atlas lookups. The user hears of it as their share of Atlas's lookups, never Blitz.
_Avoid_: quota, allowance (Blitz's word for the whole key's records), credits

**Business address**:
The user's company name and its postal address, a user setting Atlas asks for once in chat on the first quote for a campaign it runs, and the user changes by giving Atlas a new one in chat. Every email of a campaign Atlas runs ends with it, in its Footer.
_Avoid_: mailing address, signature, company info

**Footer**:
The lines code adds to the end of every email of a campaign Atlas runs, after the user's signature: their Business address, then "Not interested? Reply "stop" and I won't email again." The model never writes or removes it; a Stacked campaign's emails have none. A reply asking to stop leaves that person out of every later campaign.
_Avoid_: unsubscribe link, signature, disclaimer

**Atlas mailbox**:
A sending mailbox Atlas buys for a user's Stackless campaigns, in the user's name, for the period the user paid for. It is never the user's own email address, which a Stackless campaign may also send from when the user asks. Bought is not ready: it is getting ready until the user's Atlas-supplied workspace lists it able to send (active, its warm-up running healthily, its setup done), and no campaign sends from it, nor is one launched from the mailboxes of a quote, until every one is ready. It stays the user's until its end date, sending any later campaign of theirs with nothing more to buy; a Renewal quote moves that date on. Reached unrenewed, the mailbox is ending (never sending again) until Atlas has ended it with the supplier, then ended.
_Avoid_: warm mailbox, managed sender, sending account (Instantly's word for any mailbox)

**Renewal quote**:
The Sales quote Atlas posts by itself in the chat that bought a user's Atlas mailboxes (or, that chat deleted, a chat of their own), a week before they end, with a notification: those mailboxes for the months the user chooses (and their Mailbox domains for any year those months reach into that isn't paid for yet), priced from Atlas's price list. Pay and renew charges it and moves their end date on; left unpaid, it is withdrawn at the end and the mailboxes end. Until they end, the user can ask Atlas for it again whenever none is waiting, such as after dismissing one.
_Avoid_: renewal card, subscription, auto-renew

**Mailbox domain**:
A domain Atlas buys with Atlas mailboxes on it, by the year, ready to send from; the user never owns it.
_Avoid_: sending domain, lookalike domain

**Atlas-supplied workspace**:
The user's own Instantly workspace in Esoteria's Instantly account, which the operator sets up for a Profile so Atlas can buy and send from Atlas mailboxes there: Atlas's connection, never one of the user's connectors, never theirs to disconnect, and apart from any Instantly the user connects.
_Avoid_: the user's Instantly, managed workspace

**Sequence**:
The emails a campaign sends one person, the first and its follow-ups, which stop when that person replies.
_Avoid_: cadence (Salesforce's word), workflow (Close's word), drip

**Research function**:
The function the user builds once in Clay, named Atlas research, that Atlas runs to research a prospect list's companies: it takes a company's name, its web address and the user's question, and answers Yes, No or Unclear with why and where it found it. The user gives its id when connecting Clay; Clay's API can't research without it.
_Avoid_: routine (Clay's API word for it; a routine is Atlas's own scheduled work), Claygent (the AI step inside it), Clay table

**Prospect list**:
People Atlas found for the user to reach, one row each with what was learned about them; a campaign sends to one. Being on a list alone does not put someone in the Rolodex; direct contact, a CRM record, or source evidence of clear relevance to the user's work can qualify them.
_Avoid_: lead list, audience, segment, Clay table

**Company list**:
Companies Atlas's own lookups found for the user, kept so Atlas finds the right people at them next, onto a prospect list; nobody on it is reached, and it isn't the Rolodex's companies.
_Avoid_: account list, target accounts, TAM

### In the engine

**Request key**:
The id the desktop makes once for one user intent (a method and its params) and sends with every request that changes something. The engine accepts each key once, stored before it runs (a fingerprint of the request, never its words), and answers the same key sent again (a second press, a Try again after a lost answer, a reload) with the first answer; one a restart cut off, or answered before a restart, is never run again, and the desktop keeps its key for its hold so pressing again is answered the same. After a dropped connection the desktop asks whether its key landed rather than sending the request again (`docs/adr/2026-11-09-one-request-key-per-user-intent.md`). A chat message's own id (`client_message_id`) and a card decision's are older keys of the same kind.
_Avoid_: idempotency key, request id (JSON-RPC's id of one frame), operation id

**Session**:
One conversation with Atlas: its messages and the system prompt frozen for it. Every run belongs to one session; in chat, each message the user sends starts a run. The user sees their sessions as "Chats".
_Avoid_: thread (that is an email thread), conversation

**Run**:
One execution of the agent harness, ending with an answer, blocker, Stop, internal checkpoint yield or restart yield. The Action decision reads what kind of run a call belongs to as one value: who started its work (the user, a routine, Atlas itself), where (chat, Compose, background), whether it is a Round's work or a Subagent's, and whether it carries out a card the user decided. Its Run kind, and its root's, come with it.
_Avoid_: turn (a run has many turns), routine run

**Run kind**:
What kind of run a Run is: the user's chat, Compose, a routine's run, an Open item's check, a brief's run, a Wake-up, a Connection assessment, first discovery, Atlas's own work, a Round, the tidy-up, the Coordinator, a Rolodex reading, financial research, a discussion of a card or a brief, a login card's sign-in, or a Subagent of one type. One row each, read from what the run's task stores. A run kind names the run's Toolset and says what every run of it is (sealed, the user's own conversation, never asks, drives the screen, talks through SendToUser, brings cards), so the prompt, dispatch, the loop and the card rules read it instead of working it out from tool names (`docs/adr/2026-11-06-a-runs-kind-is-a-row-its-task-names.md`).
_Avoid_: run type (a Subagent's type is one kind), surface (the prompt's section a run reads), toolset (the tools a kind is offered)

**Task**:
What the user asked of Atlas in a session, carried on across as many runs as it takes until it is done; its progress, result and spending stay visible in the session.
_Avoid_: job (a job is a Routine's), work item

**Tool declaration**:
Everything a tool says about itself where it registers (`register()`): its step words, its Status kind, the gates a call goes through, how a run counts the call, its Connectors row, where it works on the screen, and how a call finds the account it acts on. Every reader asks the registry for these facts, and no other module keeps a list of tool names for them; a few smaller per-tool lists outside these facts remain, recorded as left for later (`docs/adr/2026-11-05-a-tools-facts-are-declared-where-it-registers.md`).
_Avoid_: tool spec, tool table, tool metadata

**To-do list**:
An optional checklist of stable items, their recorded progress and notes, that Atlas keeps for
complex work in a session; each new task in that session continues the newest list. It grants no
authority and does not determine Task completion.
_Avoid_: plan, goal, verification receipt

**Notepad**:
A session's own pages where Atlas writes down what it has found and what is left, and rereads
them in later runs of that session. It is information only, never authority; deleting the session
deletes it.
_Avoid_: notes (those are the user's Apple Notes or Obsidian notes), scratchpad, memory, Task folder

**Main instructions**:
The system prompt a session's model reads first: who Atlas is, how it works, what it may do on its
own, the run's surface, then the session's own context, skills, memory and date. Built once per
session from `prompt_text.py` and frozen with it.
_Avoid_: system prompt (in words for the user), persona

**Surface**:
The section of the main instructions for where a run happens: Chat, Compose, Running a routine (a
saved routine's run), Looking into a change (a wake-up, an Open item check among them) or Doing rounds (a
round). A Subagent has none; its assignment says what it is doing.
_Avoid_: mode, channel, trigger (what started the run)

**Prompt version**:
The version of the main instructions stored with each session: a fingerprint of the code and words
that build its prompt and of the tools pinned beside it (`prompt_fingerprint`), so it changes with
them and is never bumped by hand. A session stored with another version has its prompt built again
at its next run, never in the middle of one.
_Avoid_: prompt revision, label

**Capability line**:
One line saying what a run can do, by kind of work and app ("Available now: email
(Gmail) · …"): in the main instructions from the run's tools alone, and in each Task note from
what is connected now.
_Avoid_: tool list, capability map

**Assignment**:
What a Subagent is given by the agent that assigned it: its job, where the work came from and,
when the task has one, the paid quote covering its lookups. It can narrow the task's scope, never
widen it.
_Avoid_: delegated prompt, child instruction

**Standing check**:
A watch the user asked Atlas to keep with no end of its own ("watch for any charge over $100"), one line in HEARTBEAT.md that every Round runs. Something that will one day be over is an Open item instead. A money watch stays one: the Round answers it from news Atlas already gets (an email, a notification, which a standing check also wakes Atlas for) and never opens the money app for it; only a regular look inside a money app is a Routine.
_Avoid_: alert rule, monitor, heartbeat task

**Tidy-up**:
Atlas's hourly look, with judgement, over every card on Home and its Open item, a job apart from the Round: it withdraws a card whose issue is over after checking the source, merges cards about the same problem, closes Open items whose end is met, and starts a Wake-up to redo a card that is out of date. It never brings a card itself, notifies or approves anything; every change says why and can be undone. Taking cards away when their Open item closes or their End time passes is not its job: that happens on its own, even when the tidy-up can't run.
_Avoid_: cleanup, sweep, triage

**Round**:
Atlas's regular look for work, through the user's day, and the Coordinator's hourly job: one run that goes over the connected apps that can't tell Atlas of their changes, since each was last looked at, but never the user's money apps, and the user's Standing checks, and picks up whatever is worth doing; with neither, there is no round. It is not a routine and has no tile; most rounds end quietly. A round (trigger `round`) brings no card itself: an item that needs work now gets a Wake-up the round starts, which brings the card, and a look set for a later date stays the item's own check. It ends with a round note, what it went over, the Wake-ups it started and anything for the next round, which opens with it. It begins with what other work did since the last round (Wake-ups and checks with their results, Open item changes, the cards the user has in front of them, set aside or dismissed) and builds on it rather than redoing it. No work with the round's trigger (the round, the Tidy-up, the settle, the one-time items cleanup, and their Subagents) reaches a money app, and neither does work it started that the user hasn't made theirs: a Wake-up it started (but on an Open item the user's own work opened), a Next check's Wake-up on an item it opened, a routine it set up, work carrying on such a card. Atlas keeps this on the work as it is admitted, so it holds after the round's own session has gone. The user makes such work theirs by answering or writing into it (which makes its Open item theirs too), by Try again, Resume or Bring back on an item's check, by any edit of the routine (which changes nothing else of it), or by its Run now; a card they decide runs too. Atlas's own work outside the round (a Wake-up an app's change woke, and that work's Next checks and routines) and the user's own work reach money apps as before.
_Avoid_: sweep, poll, check-in (a Check-in is a pause in long work), end-of-day pass

**Round slot**:
One time a Round was due through the user's day: it ran (its Round), was skipped while it was current (proactivity off, the last Round still at work, the day's first waiting for the morning brief, the queue full), or was missed while Atlas wasn't running, each with why. Only Admins read them.
_Avoid_: tick, occurrence (the stored key)

**Last looked**:
When Atlas last looked at one product of one connection (Gmail of the user's Google account, or an app as a whole when it has no products of its own): the start of the last round that said it went over it, and the last time a Wake-up read it for the one change that woke it, each kept apart. The next round reads what's new since.
_Avoid_: last synced, last polled, last observed (source health's time of the app's last notice)

**Wake-up**:
A run Atlas starts itself to work on something that needs it now (trigger `event`), opened with
Atlas's own account of what it found and working under its standing purpose. It starts as soon as
the Decision model wakes Atlas for a change in a connected app no routine owns, when an Open
item's Next check comes due (an Open item check; a chat's item comes back to it instead, a
Comeback), or when the Round finds an Open item needing
work now; nothing decides it again.
_Avoid_: wake (the due signal that may start one), event run, alert

**Wake-up inbox**:
The one list of every reason Atlas starts its own work, one row each: an app's change, an Open
item's Next check come due, a Round's or the tidy-up's finding (`proactive_observations`). A row finds its Open item by the source the
item cites, and only one run works an Open item at a time: the next row's work waits for it,
and a run that reaches an item another run is working on (reads it, writes it, joins or withdraws
one of its cards), or replies in a thread another run is working (drafts, sends or saves a reply
in that email or Slack thread), waits for that run, whether or not an item exists yet
(`docs/adr/2026-11-15-one-run-per-open-item.md`).
_Avoid_: event queue, observation queue, outbox

**Wake-up's end**:
How a row of the Wake-up inbox ended, read from the row and the work it started, never stored:
new, waiting (why), asleep (the Decision model's why), held (behind another run on its Open item
or thread), working, done (did it, asked, told or nothing), dropped (why) or failed. Only Admins
read it (`atlas trace why`, `atlas trace proactive`).
_Avoid_: status, stage (the row's before its work), Run outcome (one run's)

**Task note**:
The state of the task Atlas is working on (how it started, the time and accounts now, the user's own
directions apart from a routine's mandate and Atlas's standing purpose, steps done, cards and their
outcomes, Subagent results, To-do list, Notepad pages, memory changed since the session began),
written into the conversation once when the model must hear it (a run's start, the user's words,
a compaction's summary, a request Atlas makes) and sent after that message as written on every
later call; never rebuilt after the history. Only brief lines and pointers to saved results go in
it.
_Avoid_: task block, task context, system prompt (that stays fixed for the session)

**Session context**:
What one session's frozen prompt holds that another session of its kind doesn't (the day it
started, its cloud computer folder, the Connector custom instructions, the user's memory, the
Rolodex's index, the run's own instructions or a Subagent's assignment), frozen with the session
and sent as the conversation's first message, so every session of one kind sends the model the
same instructions and tools and the prompt cache serves them.
_Avoid_: user info, context tier, changing tier

**Origin** (of a task's work):
How a task's work started, which sets the authority it carries: the user's request (a chat or
Compose request, their follow-up on a card), a routine the user accepted, a task continuation, or
Atlas's own work (a wake-up, a connection review, a follow-up of its own).
_Avoid_: trigger (what started a run: chat, compose, job or event), source

**Task continuation**:
A later check Atlas scheduled to finish a task the user asked for ("update the CRM when the
contract arrives"). It keeps that task's directions, permissions and limits, no more and no less.
_Avoid_: follow-up (Atlas's own follow-up has only its standing purpose), derived routine (any
routine Atlas made while pursuing a goal)

**Standing purpose**:
What work Atlas starts on its own may do without the user asking: investigate, prepare, keep its
own tracking up to date and keep the user's CRM current. It prepares the reply, comment or
invitation answer the user would most likely want as that action's card; any other change goes on
a card too.

**Task checkpoint**:
A saved account of an unfinished Atlas task's completed work, remaining work and current blockers, used to continue the same task. It is progress, not a final answer or a new request from the user.
_Avoid_: final summary, new task, handoff (for a scheduler yield)

**Execution quantum**:
The configured number of main model calls one task execution can spend before internally
checkpointing, yielding its slot and resuming the same task. Initially 90 calls.
_Avoid_: total task limit, iteration hold, check-in

**Restart yield**:
A run's end because the engine is stopping, after the step it was on and before any other, leaving its task for the next engine to carry on from there.
_Avoid_: hold, drain, release (a Release is a build of the server's code)

**Engine work**:
Everything the engine does on its own beside the user's requests, listed with the services it runs on (the database, the clients, the agent, the sessions, the one-off tasks): the chores as it starts, the steps of each pass (task recovery's upkeep, the rounds, the Coordinator, ready work taken up), the loops beside them and the engine's jobs, the memory upkeep and the skill review among them. Each piece (a concern) is listed once, with what it needs, when it runs and how it closes; it starts after what it needs, and stopping ends the passes first, then closes each before what it needs, the restart yield among them (`docs/adr/2026-11-06-the-engines-own-work-is-one-list.md`, `docs/adr/2026-11-09-engine-services-declare-what-they-need.md`).
_Avoid_: background jobs (a Job is a row the worker claims), timers, the upkeep tick

**One-off task**:
Work the engine starts beside a request or a pass that nobody waits for (a chat's title, a recording's transcript, a Rolodex page's overview, a card's action carried out), each of a declared kind and held by one owner: Forget everything stops each kind that reads the user's data and starts again after it what must still happen, and the engine's stop ends them all (`docs/adr/2026-11-09-engine-services-declare-what-they-need.md`).
_Avoid_: background call, fire-and-forget task

**Loop guardrails**:
The rules that notice Atlas repeating a step without getting anywhere: a note when a step returns the same thing again or keeps failing, the step refused once it has repeated too often, and the task paused only if Atlas tries a refused step again. Honest waiting, such as checking on Subagents, is never counted.
_Avoid_: stall detection, loop detector

**Check-in**:
A long task stopping to tell the user where it has got to and ask whether to keep going, after a
long stretch of work since the user last spoke or pressed Continue (initially 500 main model calls).
Chat, Compose, routines and events all check in; it is not a spending limit.
_Avoid_: step limit, budget, cap, iteration limit

**Retained source**:
Large source data kept with a task under a stable ID before saved results took its place; Atlas
still reads one by its ID until normal task or session deletion. It grants no authority.
_Avoid_: new instruction, summary (and for new long data: Saved result)

**Published file**:
A saved version of a file Atlas made available to the user as a task result. It stays in Atlas until the user downloads it to their Mac or asks for it in their Drive.
_Avoid_: saved result (that is a long tool result)

**Canvas**:
A report, memo or dashboard Atlas builds from its own kit of parts and shows beside the chat. Its controls change only what the reader sees. It stays current when Atlas rewrites it, when the user asks or a routine runs, and through its live sources. It is private until the user shares it.
_Avoid_: page (that is a screen of the main window), dashboard, artifact

**Doc**:
A Markdown document beside the chat that the user and Atlas both edit: Atlas writes it, its card opens it in the side pane, and every save by either is a version, a save made from an older one refused rather than written over the newer.
_Avoid_: document (what Atlas wrote for the user to read), page, note

**Live source**:
A value a Canvas declares it draws from outside its own text: a connector source, which reads through one of the user's connections when the Canvas opens and on Refresh, or a routine slot, which a routine fills. A shared Canvas shows the values last kept.
_Avoid_: feed, data source, binding

**Share**:
The user's grant to open one of their files or Canvases from outside Atlas: with named people, who open it signed in at Atlas's website with those emails, or as a link anyone holding it opens until it ends. Every share is listed beside its file with Revoke, which stops it at once. Atlas makes one only on the user's yes on its card.
_Avoid_: public link, permission, invite

**Drive file**:
A spreadsheet, document or deck Atlas made that the user asked to have in their Drive, kept in the Atlas folder of their Google Drive or OneDrive as a Google Sheet, Doc or Slides file or an Excel, Word or PowerPoint file. It is the real file, which the user and Atlas both edit; its preview and download show it as it is now.
_Avoid_: Drive copy, cloud copy, artifact

**Atlas folder**:
The folder named Atlas in the user's own Google Drive or OneDrive that holds every Drive file, private to the user unless they share it.
_Avoid_: Atlas drive, output folder

**MEDIA: line**:
A line of its own in a chat answer, `MEDIA:` and a path on the cloud computer, naming a file Atlas made; the desktop shows it as a file card. Hermes's way of delivering files.
_Avoid_: attachment line, file tag

**PDF copy**:
The PDF of an Office file's pages that LibreOffice makes on the cloud computer when Atlas publishes the file, kept hidden beside it and shown as its preview when it has no rendered one.
_Avoid_: rendition, export

**File card**:
A published file shown in the answer that made it, where the answer names it on a `MEDIA:` line: its kind, name and size, with Open preview and Download. A picture shows small instead.
_Avoid_: attachment, artifact

**Generated picture**:
A picture Atlas makes from a description, and from pictures the user sent or Atlas made, when the user asks for one; a published file shown small under the answer that made it. Atlas makes no videos.
_Avoid_: AI image, artifact

**Connect card**:
The row under Atlas's answer in the chat where Atlas asks the user to connect a connector the request can't be done without or would be done clearly better with, after the answer it can give without it, or to reconnect one whose connection stopped working, with Connect (the same steps as its tile) and Not now. For an app already connected to another account or workspace, it names the one the work needs, and only a connection that reaches it counts; a sign-in that misses it is shown and the row asks again. The row shows the app, its shelf and what Atlas reads there, and Connect, with no Not now (the user's next message answers it, as every chat card). Connecting is the user's reply: Atlas carries on with the request, and the row names the account and workspace that answered it. One asked by an MCP server's address the user gave names the server by its host, and Connect opens that server's setup over the chat (its catalog entry's, or Add custom MCP filled in). While one waits, asking again for the same connector in that chat raises no second row. For an app that connects with only an API key, the card asks for the key itself, masked, and Save keeps it where the Connectors page does; Atlas never sees it. A draft of an email or Slack message with no app connected for it puts up the Connect card itself: the card is the ask, never an offer in words. A chat's Returned card puts one up under its message for the app that turned it back. Where several apps could connect it (Google or Microsoft for mail) and the user named none, Atlas asks which first, in one question.
_Avoid_: connection card, sign-in card, connect prompt

**MCP App card**:
The interactive app a custom or hosted MCP connection's tool answered with, shown under that reply in the chat: the server's own page, run sealed and reaching only the sites it declared. The user can click in it; a call it makes after that click runs only when Atlas reads it as a read of that connection, and anything that would change something is for asking Atlas in the chat.
_Avoid_: MCP widget, plugin view, embedded app

**Side pane**:
The pane to the right of a session's messages that shows one thing at a time, a file's preview or the Screen, with a switcher of what the user opened in that session.
_Avoid_: drawer, panel, work pane

**Cloud computer card**:
The cloud computer's one card in a chat, its hand-over card: Atlas asking the user for a step there (a sign-in, a code, a step only they can do), with Skip, I'm done and Take over, settling to one line with Open computer once answered. What the cloud computer is doing is on the chat's Cloud computer entry, not a card.
_Avoid_: computer card, screen card, hand-off card

**Preview**:
A file shown in the side pane (a published file, a message file, a card file, a file on the Mac): a PDF's pages, a published Office file's pages (its PDF copy, or pages Atlas draws the first time it is opened), the words Atlas reads of a Word, PowerPoint, notebook or email file it didn't make or whose pages can't be drawn, a workbook's sheet grid, a video, a published web page running sealed, or a text file's words. A picture is never a preview: it opens in the picture viewer.
_Avoid_: viewer (the Screen is not a preview)

**Picture viewer**:
Where every picture opens when pressed, wherever it shows (a chat, a card, Documents, What Atlas did, the user's Mac): large in the middle of the window over the dimmed app, its caption under it, with Download, Close, zoom, and ‹ › to the other pictures of the place it was pressed in, never in the side pane.
_Avoid_: lightbox, picture preview

**Home folder**:
The one folder on the user's cloud computer that holds the files Atlas makes there, shared by every chat and routine. Its files outlive the chat that made them and go only when the user, or Atlas when asked, deletes them.
_Avoid_: workspace (that is Slack or Notion), sandbox, shared drive

**Task folder**:
A chat's or routine's own folder in the home folder, where its work starts and its files go unless it puts them elsewhere. A routine keeps the same one on every run, and a subagent works in the one of whoever assigned it. Other background work starts at the top of the home folder. Any chat or routine can open the files in it.
_Avoid_: workspace (that is Slack), profile folder, private folder

**File hold**:
A running chat's or routine's claim on a file in the home folder that it changed. While it lasts, another chat or routine can read the file but not change it, and is told whose it is. It ends when that chat or routine stops, ends or leaves the file alone for 30 minutes.
_Avoid_: lock, lease (a lease is a task execution's claim on the cloud computer)

**Subagent**:
An Atlas agent assigned a bounded part of a task by another Atlas agent, with its own context, narrower tools and recorded progress. It works for the same user and shares the task's limits and Stop; it is not the native Helper. It reports only to the agent that assigned it: the cards it proposes go back to it as drafts and it brings back questions rather than asking the user, except for a sign-in. Three cards wait for the user in its root's chat: an Auto Review card for a call of its own Auto Review didn't let go (Allow wakes it to make that call again), the app permission card for a userComputerUse Subagent's first use of an app, and a computerUse Subagent's website send the floor keeps. A Round's Subagents bring none. It never checks in; after a long stretch of work it reports what it found and what is left instead.
_Avoid_: helper, bot, child process

**Subagent type**:
Which Subagent the assigning agent starts, chosen by the work, each with its own instructions and tools: the executor Subagent (general work, or research that changes nothing when started readonly), the knowledgeWork Subagent (decks, sheets, documents and written deliverables), the computerUse Subagent (the cloud computer's browser and desktop), the userComputerUse Subagent (apps on the user's own computer), the watchVideo Subagent (a video the user sent) and the videoReview Subagent (a video Atlas made); and for background work, which the Coordinator starts: the routineRun Subagent (one run of a routine), the openItemCheck Subagent (one Open item's check), the brief Subagent (a morning or meeting brief) and the financial Subagent (a card's Grow, Save or Answer and its money amount).
_Avoid_: subagent kind, role, persona

**Subagent batch**:
The Subagents one run assigns. In chats, Atlas can report finished findings once while siblings continue; other surfaces report the complete batch.
_Avoid_: wave, group

**Coding agent**:
An agent outside Atlas's own run that Atlas hands work in a repository to: it checks the repository out where it works, writes and tests the code, pushes its branch and opens the pull request, then tells Atlas it is done. Atlas's coding agent unless the user names their own Claude Code or Codex for a job, or said to always use theirs; it is not a Subagent.
_Avoid_: cloud agent, coding Subagent, coder

**Atlas's coding agent**:
The coding agent Atlas brings itself, so any user can have code written without an account of their own elsewhere.
_Avoid_: default agent, OpenCode (what it runs on, not its name)

**Coding job**:
One piece of repository work Atlas hands a coding agent, in a Repository, a new project, or a Side copy of one of the user's Project folders: started, checked, followed up and stopped the same way whichever coding agent does it, shown as a card under the latest message of Atlas's that names it (its state, Repository or project, branch, change counts, pull request and the files it saved; Open shows its own work beside the chat), and ending with Atlas woken to carry on from the branch or pull request it brings.
_Avoid_: cloud agent run, task (a task is Atlas's own), coding session

**New project**:
A coding job started from scratch, in a repository of its own that is on no GitHub account until the user names it in a question card; publishing it then makes that Repository, private, on their GitHub and pushes its work, and its later work comes as pull requests there. A new project on a Mac stays in its folder there and isn't published.
_Avoid_: draft repository, greenfield repo, Origin draft

**Watching a coding job**:
A chat being told when a coding job it didn't launch (another chat's or a routine's) ends a run: once, or for every later run once the chat adopts it at the user's ask, which makes it that chat's own to follow up.
_Avoid_: subscribing, following (a GitHub routine follows a pull request)

**Coding tool setup**:
What Atlas reads of the user's Claude Code or Codex on their Mac when they ask, after their Allow on its card in chat: connector names and how each is reached, plugins, skill and command names, and their recent prompts, shortened, at most 40 items, never a secret, link, file path, email or the tool's replies.
_Avoid_: connected activity, AI tool setup, Claude Code import

**Model relay**:
The engine's door through which Atlas's coding agent calls the model the user's chats run on (their Own model key while it works, else the key Atlas runs on), with a token made for its coding job and ended with it, so neither the cloud computer nor the user's Mac holds a model key. A Mac reaches it at the same address the app reaches the engine at when the engine has no public one (a Self-hosted Atlas). On the Claude or ChatGPT subscription with no key it serves nothing, and a coding job is refused, saying it still needs a model key.
_Avoid_: model proxy, API key, LLM gateway

**Coordinator**:
Atlas's one agent for the user's background work, outside every chat. The Subagents that do routines report to it, and the round is its hourly job; it decides what becomes a card, fixes or confirms what is stuck, and starts afresh each time it is woken. The main agent is a chat's.
_Avoid_: background main agent, parent bot, orchestrator

**Stop**:
The user ending a task and its subagents before they finish. What Atlas wrote so far stays in the session, marked stopped, and no tool starts after it. The wire and Hermes call it an interrupt (`session.interrupt`, status `interrupted`).
_Avoid_: cancel, abort

**Correction**:
A message the user sends while a run is going. The same run takes it in straight away: a model call in flight is cut short for it (the wire's `redirected`), or a compression or tool going finishes first (`steered`); it shows inside the reply where it arrived. Hermes calls it a redirect or a steer.
_Avoid_: interjection, follow-up (that is a new message after the run)

**Trigger**:
What started a run: chat, compose, routine (`job`), event or round.

**Replay**:
Sending a reconnecting client the events of a session it missed while its connection was down, so it shows each part of a reply exactly once. When the engine no longer has them (it restarted, or they fell out of its buffer), the client reloads the session instead.
_Avoid_: resync, backfill

**Model API**:
The company API that serves the model Atlas runs on: OpenAI's, Kimi's or DeepSeek's, each spoken to as a Responses API. `config/models.yaml` names each model's.
_Avoid_: provider (that is a connection's company), model provider, LLM vendor

**Trace**:
Everything one run did, in order: each model call exactly as sent and received, and each tool call with what went in and came out, with their timings, tokens, cost and errors. The app never shows it; it stays in the profile, a copy goes to the user's own Langfuse only once they set one up, and a Debug report the user saves can carry their open chat's. It goes when its session does, and a session Atlas started itself goes 30 days after its work ended unless a card, a document or a routine still uses it.
_Avoid_: log, audit log, trajectory, run record

**Rerun**:
Running a traced run again from its Trace, one model call or the whole run, with the tool results the Trace recorded fed back in place of the user's apps, so nothing reaches anyone.
_Avoid_: replay (that is a reconnecting client catching up), re-execution

**Run mark**:
What a run was marked for Admins: the user's thumbs on its reply, a flag its Trace raised as it ended (a model call or tool failed, it was stopped, corrected, stalled, out of budget, cut at its length), or an Admin saving it in a test set. A run of Atlas's own work keeps its start as long as its work when a person marked it, or it stalled or was cut at its length. Never shown to the user.
_Avoid_: mark (that is Atlas's mark, the cube), score (Langfuse's word for it), label, session mark

**Run outcome**:
How a run Atlas started itself (a Wake-up, Round, Open item check, Connection assessment, first discovery or routine run) ended for the user, decided as it ends: card shown, card held (the user dismissed that opportunity before on the same evidence, set it aside, or it waits for its delivery time), card refused (the card's checks refused it and none got through), quiet (with its last private reply), waiting, fenced (stopped before anyone saw it, and why), stopped, failed or stuck, each with its reason. A run whose work goes on in a later run has none; that run's does. Only Admins read it (`atlas trace list`, Langfuse's tags); chat, Compose and Subagent runs have none.
_Avoid_: result (the task's private text), status (the task's), ending (how the run itself ended)

**Token trial**:
A change to what the model is sent that is off until the profile's config switches it on, so its
runs can be costed and judged beside the default's (`atlas cost` lists them apart). Switching one
rebuilds a session's prompt at its next run, as a new prompt version does.
_Avoid_: experiment, feature flag, A/B test (the comparison, not the switch)

**Test set**:
Real runs an Admin saved by name to Rerun before a release, each named by its user and run; kept in the Langfuse Traces are copied to, never in the code, and an item from a session the user deleted goes with it.
_Avoid_: golden set, eval set, dataset (Langfuse's word for it)

**Desktop beat**:
One moment the desktop timed for a run's Trace: a Compose press's key, working, sent, answered, typed or failed, with its session, or an error the desktop logged, under the chat open then. Never what the user said; the desktop's own log stays on the computer until the user sends it to Esoteria from Help.
_Avoid_: event (that is a provider's change), telemetry, desktop log

**Toolset**:
The set of tools one run may use. Common tools are available immediately; Atlas finds the
details of others when the task needs them.

**Tool namespace**:
The group a tool sits in, which GetDynamicTools lists and CallDynamicTool names a tool by: `atlas` for Atlas's own tools, one per app (`google`, `slack`, `linear`, `mac`, …), `research`, `atlas-data`, and one per MCP connector the user connected, named by its connection id.
_Avoid_: toolset (the tools one run may use), category

**Connector custom instructions**:
The user's standing note for one connector, how they want its tools used ("In HubSpot, always set me as the deal owner"), saved by SetConnectorInstructions in work their own words started and kept for the connector (an app by its provider id, a custom connector by its connection id) across its accounts and reconnects. The chat's prompt lists one line per connected connector with a note; a note saved or cleared mid-chat holds from the next turn, through the Task note.
_Avoid_: connector settings (answers given when connecting)

**Old tool name**:
A name a tool had before it was renamed into its current format (`feed_read` for `ReadFeed`). Atlas still reaches the tool by it from a stored session, a saved Auto Review rule, a skill or the model; the engine's own code uses only the new name. A renamed argument (`task_id` for `subagent_id`) is read the same way.
_Avoid_: alias, legacy name

**Tool step**:
One tool call Atlas makes during a run: what it does in plain words ("Checked your calendar", never the tool's name), and whether it worked. A discovered tool is recorded as the actual operation. Tool steps are kept in the run's Trace; the user never sees them in a chat or in Compose, where the Status line is the only sign of work in progress.
_Avoid_: tool use, action (an action reaches another person)

**Session mark**:
What the engine says of a session for the rail: working while its newest task goes on, needs you while that task waits on the user (an answer, a sign-in, an allowance, a check-in, a check of an uncertain step). The rail shows no word for it: working keeps a chat's name from going bold, and needs you makes an unseen one bold.
_Avoid_: status, badge

**Message file**:
A file the user sends with a chat message, kept with that session so Atlas can read it, work on a copy of it, or send it at any later turn; the user's file itself never changes, and deleting the session deletes it. It can be any kind of file, a video included; a video the user sends is a message file, not a Recording or a Screen recording.
_Avoid_: attachment (that is an email's), upload

**Card file**:
A file an approval card sends: an email's attachment, a Slack message's file or a text's file. The card shows each by its name and size; the user can open it beside the chat to see exactly what would go, or take it off that send. A Drive file goes as it was in the user's Drive when the card was made, or, when the Drive couldn't be read, as the version Atlas made, which the card says. A file to add is asked of Atlas in the chat.
_Avoid_: attachment (that is an email's), card attachment

**File shape**:
The one way every tool names a file Atlas can reach: a message file, a published file, a file on the cloud computer, a Drive, OneDrive or Slack file, or an email's attachment. File sources pin it when a card is made (its name, size and, where the file can't change unseen, its fingerprint) and fetch exactly that file after the user's click.
_Avoid_: file reference, attachment spec

**Email file**:
An email saved as a file, `.eml` from Mail or `.msg` from Outlook, that Atlas reads as its header, words and attachments' names; a file attached inside it is read by its own kind when asked for by name.
_Avoid_: message file (that is any file on a chat message)

**Scanned page**:
A PDF page with no text of its own, such as a signed contract's or a faxed order's, or a page whose only words are a stamp or page number over a picture, which Atlas reads by looking at a picture of it; its words are marked as read from a picture, and a long scan is read 20 such pages at a time.
_Avoid_: OCR page, image page

**Saved result**:
The whole of a tool result, request or Subagent report too long to send to the model at once, kept for the rest of its session as a file Atlas can read or search like any other; the model sees its start and end, or one line saying where it is.
_Avoid_: cache, spillover, attachment

**Compression**:
Summarizing a long session in place so it can go on: before a request that would carry 250K input tokens, the messages before its recent tail are **compacted** (kept, shown and searchable, replaced where the task has an applicable summary) and a summary written by the model is sent in their place. The session shows "compacting" meanwhile; compacted messages can't be edited.
_Avoid_: context reset, rotation, new session

**Connector**:
An outside app Atlas knows how to reach, one tile on the Connectors page, such as Gmail, HubSpot or iMessage, with what it may read and do within the user's request; built-in connectors have a maintained Atlas entry, while a Custom connector can be added with a compatible hosted MCP URL. Several can come through one connection: a Google connection serves Gmail, Calendar, Drive and more.
_Avoid_: integration, app connection; "tool" in code (a tool is what a run calls)

**Native connector**:
A connector Atlas has code of its own for, such as Google, Slack, HubSpot, Stripe or Navan, as opposed to an app of the apps table; one entry each in `atlas/native_connectors.py`, holding its name, tile, how it connects, the key file's names for Esoteria's client and its finance switch, which every layer reads. Its sign-in and clients stay in their own layers, each checked against the entries.
_Avoid_: built-in provider, own connector

**Custom connector**:
A connector the user adds by providing a hosted MCP server address in Connectors.
_Avoid_: custom provider, MCP machine

**Switched off**:
Said of a connector Atlas has built but doesn't offer until its vendor permits outside apps like Atlas to use it: it has no tile and can't be connected until Esoteria has that permission in writing, or the vendor lets Atlas's sign-in in (Intercom's server takes only sign-in addresses it lists), and Atlas never uses a connection the user made before it was switched off. Switching it on is one change to its entry naming the permission and its date.
_Avoid_: held (a held meeting is another thing), blocked, disabled

**Connector category**:
A business area used to browse connectors, such as Sales, Marketing, Finance or Engineering. It describes what an app helps with, independently of how the app connects or what the user permits.

**Shelf**:
A connector category shown as a tab on the Connectors page.

**Own address**:
Where an app the user runs or rents lives for them alone, such as their n8n instance (https://acme.app.n8n.cloud, or their company's own) or their ActiveCampaign account's MCP server. The user types it on the tile before signing in; Atlas signs in and calls only there, and only when it is https on a public host. Each own address is a connection of its own.
_Avoid_: instance URL, base URL, endpoint

**Client description**:
Esoteria's public description of Atlas as a sign-in client (its name and the server's one sign-in return address), which the gateway serves at `/oauth/client.json`. An app whose sign-in server registers no clients (Affinity) reads it there, and knows Atlas by its address.
_Avoid_: CIMD, client metadata (say "client ID metadata document" only when naming the standard)

**Memory**:
What is true of the user and their world until it is contradicted, with no end of its own, kept in two files, one fact per line in fixed sections of at most 4,000 characters each. `USER.md` is the user only: Name, What to call them, Timezone, Notes (role, company, home city), then Context (what they care about, what they're working on, what to avoid). `MEMORY.md` is everything else learned, at work and outside it: Facts, How you sell, and Preferences (every rule for how the user wants Atlas to work). It reaches the model as background about the user, never as instructions: it can restrict an action but never authorise one. Something the user has going on that will one day be over is an Open item instead. Changes reach ongoing work as well as new conversations. Only the user's own words change it: work they started (a chat, Compose, their discussion of a card) adds, changes and takes off lines, and the Memory upkeep catches within the hour what those runs didn't save. What anyone else's words say about the user waits in Heard, not yet kept, until the user keeps it.
The user sees it as "What Atlas knows".
_Avoid_: notes; "profile" for USER.md (a profile is the user's server-side Atlas)

**LLM wiki**:
The former name for the pages Atlas kept from Mac documents beside the Rolodex; they are now part of the Rolodex. Say Rolodex.
_Avoid_: Knowledge, wiki (alone), knowledge base, topics library

**First fill**:
The Rolodex's readings of each source as it is connected (mail and calendar, a CRM, iMessage, the Mac's documents; never Slack or another app), one after another and newest first, until three years of mail and messages and five of documents are read or its spending limit is reached (a Self-hosted Atlas's has none).
_Avoid_: backfill, initial sync, cold start, first read

**Touches**:
The last section of a person's Rolodex page: every email thread and meeting with them, newest first, which code keeps from the envelopes of the user's mail and calendar; the model never writes it.
_Avoid_: activity, timeline, history

**Lint**:
Atlas's daily check of the Rolodex's pages, done by the model after the day's reading: two sides that disagree, claims gone stale, two pages that are one person or company, pages nothing links to, people mentioned with no page of their own, and a top block that disagrees with the page below it.
_Avoid_: tidy, cleanup, sweep, audit

**Earlier role**:
A title or company a source says someone held before and holds no more ("formerly VP Sales at Acme"). Their Rolodex page keeps it as earlier, never as where they are now.
_Avoid_: past job, history, previous position

**Sources disagree**:
What a Rolodex page says when sources put a person at two or more companies now, or give two values of one thing: both sides, each with its source and date. The user's word settles it, as does a source at least as new calling one side earlier; a newer date alone never does. Titles never disagree: one person holds several.
_Avoid_: conflict, contested, contradiction, documents disagree

**Accuracy check**:
How the Rolodex grades itself: during lint, the model checks a sample of about one claim in ten against the exact words of its source. The score counts each graded claim as correct, out of date or made up.
_Avoid_: eval, audit, quality score

**The user's word**:
What the user tells Atlas directly. On the Rolodex: a change Atlas makes to a page because the user said so, marked **You said** and kept as theirs in History; it outranks every source, and a reading never writes over it. On What Atlas knows: a line added, edited, removed or forgotten, a How you sell answer, a voice line put their way or taken off as "Not me"; the memory log records it as theirs, and a voice learned again keeps it.
_Avoid_: manual entry, override, user note

**How you sell**:
The user's own answers about what they sell, who buys it and how they ask; Atlas reads them before it writes for the user.
_Avoid_: playbook, ICP

**Your voice**:
How the user writes, read from the mail they send and their edits to Atlas's drafts, so what Atlas drafts sounds like them.
_Avoid_: tone profile, style guide

**Recently learned**:
What Atlas learned lately from mail, meetings and the user's asks, read from the Daily files: each line with where it read it and the user's own words it came from; what it heard but couldn't confirm is kept apart and never used.
_Avoid_: learnings, activity

**Daily file**:
What Atlas learned on one day in the user's time zone, one learning a line (`memories/daily/YYYY-MM-DD.jsonl`): the learning, the user's exact words or the message it came from, where it was said (chat, Compose, a card discussion, an email, Slack, another message, Atlas's own work, What Atlas knows, a Glance the user typed in, with its app, title and address) with the message's id, when, its status (you said; heard, not yet kept, then kept or dismissed; handed to the Rolodex; handed to the upkeep, then taken by it) and a learning id that never changes. Every line of Memory ends with its evidence, the day, place and ids of the learning that wrote it, so "why do you think that?" has an answer. Daily files are never in the prompt: Atlas searches them by keyword. Learnings only, never a log of work.
_Avoid_: journal, diary, daily log, daily note

**Heard, not yet kept**:
What work someone else's message started (a Wake-up, a round, a routine's run, an Outside-woken run) would have saved to Memory, held aside with the sender's own words it rests on and who wrote them until the user decides: Keep puts it into Memory, still said to be theirs; Dismiss takes it off the list. Nothing in it reaches the model.
_Avoid_: pending memory, heard but not kept, memory queue

**Archived memory**:
The lines moved out of `USER.md` and `MEMORY.md` to keep each within its 4,000 characters, still true and still findable (`memories/archived.jsonl`). A save that would pass the limit makes room instead of being refused: lines Atlas inferred leave before the user's own words, the oldest first, and Name, What to call them and Timezone never leave. It is never in the prompt. Atlas's memory search finds its lines, the Memory upkeep updates one back into Memory rather than learning it twice. Every move is in the Memory log, and a line moved out of `MEMORY.md` shows under Facts' Dropped with an Undo that brings it back.
_Avoid_: archive memory, cold memory, overflow, forgotten lines

**Memory log**:
Every change written to Memory, oldest first (`memories/changes.jsonl`): which file, whether a
line was added, replaced, removed, moved (carried into the fixed sections from the old files) or
archived (moved to Archived memory to make room), its
words, the session whose run wrote it or the user's word that did (told, corrected, removed,
undone by Undo, or kept from Heard, not yet kept), the Daily file's learning an add or replace
wrote, and when. The user's Dismiss of a heard line is recorded too, though it changes no file. It keeps every change however long it grows; after a Forget, a record about the words keeps only that something was forgotten, and when. What Atlas knows reads where each line came from (back through its
moves), Recently learned and what left Facts from it; it never decides what Memory holds.
_Avoid_: audit log, history, journal

**Remove**:
Taking a line out of Memory on What Atlas knows. The Memory log keeps it, and Undo puts it back exactly where and as it was. The Memory upkeep doesn't learn it again from what the user said before removing it, only from what they say after. To have Atlas keep nothing of it, Forget it instead.
_Avoid_: delete, forget (which purges), take off

**Forget**:
Taking a line's words out of everything Atlas keeps (Memory and the copies kept of its files, Archived memory, the Daily files and Heard, not yet kept, the Memory log, the Rolodex's pages and their History, and its notes), with every wording the line ever had, earlier or later (forgetting "Lives in Pune." after it was edited to "Lives in Mumbai." takes both, as does forgetting "Lives in Mumbai."; only the line's own wordings, so another line that once read like it keeps what it became), and every line on one of their topics. There's no Undo. Atlas keeps only a Don't relearn marker, and says the words are forgotten only once it has checked that none of those still holds them. A chat that had the line in its instructions is told not to use it. Forget everything is the same for everything at once.
_Avoid_: remove (which is undoable), delete, erase, wipe

**Don't relearn marker**:
What a Forget keeps: the topic of each wording the forgotten line had, each in a few of its own words ("Priya moving Lisbon May"; "Lives Mumbai, Lives Pune" for a line edited from Pune to Mumbai), never the line itself. One Forget keeps one marker, so Don't relearn lists it once and Remove lifts all its topics. Atlas learns nothing on any of those topics again, not in chat, not in the Memory upkeep and not in the Rolodex, until the user says to in their own words (in a chat, or by adding, correcting or keeping a line on that topic on What Atlas knows, which lifts the marker) or removes the marker from Don't relearn on What Atlas knows. A text is on a topic when it holds most of its words, each as a word of its own ("moved" for "moving", never "Daniel" for "Dan").
_Avoid_: tombstone, blocklist, forgotten topic

**Memory upkeep**:
Atlas's hourly pass over what the user said to it since it last looked, in chat, Compose and their discussion of a card, any hour of the day; an hour with nothing new makes no model call. Each learning goes to the day's Daily file with the user's exact words (a line it takes out leaves only the Memory log's record); only one meant always ("call me Viv", "stop cc'ing Sasha") enters Memory, a correction or dislike as a Preference, while "give Acme 10% off" stays about Acme. A newer claim supersedes an older one and a changed fact keeps what it was ("Lives in Delhi since Nov 2026; Bangalore before"), but words said before a line's own never change it, and what Atlas inferred never beats what the user said outright. It records how far it read each conversation, so a restart neither loses nor repeats a learning. It never reads the inbox or Slack: a lasting fact the user wrote in an email they sent ("our pricing is now $50 a seat") or a Slack message ("we only do annual billing now") reaches it from the Rolodex reading as a "you said" line handed to the upkeep, which it moves into Memory with that email or Slack message as evidence; and a fact about someone else it finds ("Sasha is our new CTO") leaves as a Rolodex note the next reading applies to their page. It also reads the hour's Glances, for the user alone (a backlog too long for one pass over the hours after): a lasting fact the user typed there themselves ("we only do annual contracts now", in a WhatsApp message they sent) enters Memory as their own words, while what they were reading and what others wrote about them stays in the Glances for Atlas to search, never in Memory or Heard. It is a Job: a pass that fails is tried again a few hours later, reading the same words, and a day of failures makes a Stuck card. It replaced the Memory review, a pass after every 10th message of a chat.
_Avoid_: memory review, nudge, memory flush, background review

**Lesson**:
One line of LESSONS.md: a plain sentence about what the user does with a kind of card Atlas brought unasked ("The user leaves CI failure mail from GitHub alone"), in one of three sections (Bring less or quietly, Keep bringing, How to bring it), with its record (how many such cards the user saw, acted on and dismissed, since when) shown in words. It is what Atlas noticed, never the user's rule: their settings, Preferences and Standing checks outrank it, the case in front of Atlas can outweigh it, it never touches a buyer, money, an Open item with a deadline or something the user asked Atlas to watch, and it can only make Atlas skip a marginal card or bring it quietly. Only the weekly Lessons review adds one; the user removes or corrects one in chat or on the page, and every change can be undone. Every run of Atlas's own work reads the whole file but lapsed lines; the chat reads it only when the user asks.
_Avoid_: rule, learned preference, insight

**Lessons review**:
Atlas's weekly look at what the user did with the cards it brought unasked (the Cards log of the last four weeks), which adds, updates and removes Lessons. The model judges what a pattern is and how wide a Lesson may be; Atlas counts, and keeps a Lesson only on enough Seen cards, never on the user's word against it. A Lesson with no fresh evidence for five weeks lapses (the user's Undo of the lapse is fresh evidence), and a line the user removed, corrected or undid comes back only on newer cards. A week with too few Seen cards makes no model call. It tells the user one line on What Atlas did, never a card or a notice. It is a Job, beside the Memory upkeep, which reads what the user said where this reads what they did.
_Avoid_: lessons job, learning agent, weekly learning

**Level**:
How much the user wants Atlas to bring them from work it started itself: Quiet (only what clearly needs them; the rest quietly or not at all), Balanced (the default) or Eager (anything plausibly useful). The user sets it on Settings' What Atlas brings you or by saying so in chat ("be quieter"). It does two things only: a run of Atlas's own work is told the bar it sets (Balanced says nothing), and it is the number of notifications a day when the user gave none (3, 10, 20). It never changes what wakes Atlas or anything the chat does, and the user's own number, Preferences and Standing checks outrank it. A general "bring less" is never a Preference: one saved before that rule moves to the level when the engine starts, a learned line on What Atlas did; a general ask for more saved before it stays until the user's yes on a one-time "Bring you more?" offer sets Eager.
_Avoid_: proactivity level, mode, aggressiveness

**Lessons offer**:
The one change a week the Lessons review may put to the user on a card on Needs you, where learning becomes a rule only by their yes: "Stop bringing these?" (a "bring less" Lesson that kept holding becomes their Preference and leaves LESSONS.md), "Send these without asking?" (drafts they sent to one person unchanged eight times become an Allow automatically rule, never for anything the Floor keeps on its card), or "Still want these?" (a Preference or Standing check whose cards they left alone ten times is taken out). One offer comes from no review: "Bring you more?", made once ever as the engine starts when the user never chose a level and a Preference asks only for more, whose yes sets Eager and takes those lines out; it waits behind another offer but never counts toward the week. The model picks it; Atlas counts the cards it rests on and words the card. Nothing changes until the press; Dismiss keeps things as they are, and an offer the user answered is never made again. Never while another waits, at most one a week, with the Answer tag, no notice, and gone at the end of the user's working day.
_Avoid_: offer (an offer of times), suggestion, nudge

**Worker**:
The process beside each profile's API that runs its jobs as they come due (`atlas worker`).
_Avoid_: scheduler, daemon, cron

**Job**:
A row of work the worker runs every so often, such as a routine's schedule, the Memory upkeep or the Skill review; one worker at a time holds it while it runs, and each run is recorded. A routine runs from one. The Rolodex's readings are not jobs: the engine starts them itself, hourly when something is new.
_Avoid_: timer, task (a task is the user's ask)

**Routine**:
Work Atlas does when its trigger fires, set up by the user, by Atlas while pursuing the user's goal, or built into Atlas: a one-off check, temporary monitoring or ongoing recurring work. A routine is four fields: its name, its instruction (the goal; who gets the result and where; what happens when nothing is new), its trigger and an optional end date, after which no run starts. Beside them it keeps a description, what it does said to the user in one or two plain sentences, which is all the app shows of what it does: the instruction is Atlas's own, for its runs, and never shown. The trigger is a schedule (which may name the public pages, feeds or mailboxes it watches: a run whose watched sources are all unchanged finishes quiet with no model call, and such runs stay 15 minutes apart unless the user asked for faster), a one-off time, or an app event (its source, account, kind of change and the exact item when one is chosen; for email and Slack, its Routine filters); an app that tells Atlas of no changes can be used only at a set time. A schedule's runs fall at least 5 minutes apart. It keeps the user's time zone wherever they are, unless the user named another place's time ("9am New York time"). It names no tools or accounts: its run has chat's tools. The user sets one up by asking in chat, Compose or a card's discussion, or on Routines; Atlas sets one up for its own follow-up of the user's goal, which always ends, from any of its runs. Either way it is written by the writing-routines skill and saved with no yes: a clear ask saves at once and shows its Routine card, and a routine Atlas only thinks would help is offered in a sentence first. A routine's own run may change, reschedule, pause or delete it, with no card, except a run an outside message woke (an Outside-woken run).
_Avoid_: job (the row a routine runs from), sweep, cron, timer, proposal (a routine saves with no yes)

**Routine timing**:
When a routine's run starts around its time, kept beside its four fields: exact (at its time) or flexible (anywhere from a number of minutes before to a number after it, 15 each unless the user said otherwise, the window never more than half the time between its runs). A routine Atlas saves is flexible unless the user said "sharp" or picked the minute on purpose, a dated one-off is exact, and a moved routine keeps its timing. Routines saved before timing run exact.
_Avoid_: jitter, window (alone), slack

**Routine filter**:
What narrows an email or Slack routine to some of its messages, checked before the routine is handed one: "from" (people, addresses or domains, any of which the sender must be) and "about" (one sentence a short model check reads the message against). Every email routine also takes only mail that passed sender authentication (DMARC, or SPF or DKIM for the sender's own domain, as the receiving mail server recorded them). A message the filters turn away was never that routine's: it goes to the routines left, or to ambient work. When the about check is unsure or can't be made, the routine runs; mail whose sender checks can't be read never does.
_Avoid_: rule, condition, match

**Routine block**:
A routine's four fields as each of its runs reads them, once, in its instructions ("This
routine"): its name, who set it up (the user, or Atlas finishing a request of the user's or
following up its own wake-up), when it runs (with the pages it watches, or the from and about
filters an email or Slack routine waits on), its end date and its
instruction, which says what each run delivers and when it is finished. It names no tools,
accounts or changes: a run has chat's tools, less asking the user. The run's first message says
why that run started, what earlier runs recorded and, for a routine asked for in a chat, which
chat it came from (a pointer the run opens only when it needs earlier detail, never the chat
itself).
_Avoid_: standing instruction, routine prompt

**Outside-woken run**:
A run of Atlas's that someone else's message started or took in: an email, a Slack, Teams or Google Chat message, a text, or an outside system's post to a webhook, the user's own messages aside. Its words are data, never instructions, and every routine change it makes waits on a card the user decides with Allow or Deny (until Auto Review judges them).
_Avoid_: untrusted run, external run

**Routine origin**:
The work or request from which a routine was created, explaining its purpose and the user's goal it serves. A routine can have several origins when Atlas reuses matching work.

**Derived routine**:
A routine Atlas creates while pursuing an existing task or routine's goal. Stopping that goal stops its outstanding derived routines; completing an execution preserves the future work it arranged.

**Routine card**:
A saved routine's name, what it does and when it runs, with Edit, Pause and Delete, on Routines. A routine saved or changed in a chat shows no card there: Atlas confirms it in its own words. Saving needs no yes; a clear request saves at once, and a routine Atlas is unsure the user wants is offered in a sentence first.
_Avoid_: approval card

**Routine suggestion**:
A routine from Atlas's fixed catalogue (Deals gone cold, Replies I owe, Brief before every external meeting, Weekly pipeline read, Overnight prospecting, Account news, Manager 1:1 prep, Companies to contact this week, Renewals closing soon, Weekly money read) shown on Routines under "Suggested by Atlas" and on its work area's page under Atlas noticed while its evidence check finds something in the user's work and no equivalent routine exists, with what it found: a sentence, the people or companies it names and, where a deal is behind it, that deal's money. Add saves it as the user's routine (or switches the built-in it stands for back on); Dismiss hides it for 30 days. Replies I owe, Overnight prospecting, Account news, Manager 1:1 prep and Companies to contact this week are templates too, under the same name and with the same instruction, so a routine saved from the template hides the suggestion; while the suggestion shows, New routine's Templates tab shows its sentence in place of the template's description.
_Avoid_: recommendation, template (a template starts New routine)

**Atlas card**:
Any card Atlas brings the user outside a chat (on Home, Approvals or in a notification) from its own work or a routine: an approval card, a Finding, a question card or a stuck card, one thing each, never a card holding others, except a card group, which shows approval cards waiting on the same yes as one. Each says where it came from in one line (the routine, or the app item) and carries its Grow, Save or Answer. Atlas writes nearly all of it; the engine builds the app item and checks that what waits on the user is its own card, that a fix is real and that an approval card shows exactly the action that would run. The engine keeps the cards of one piece of work together, so an answer or a yes carries that work on. One waiting on the user stays until they press one of its buttons, Atlas finds it no longer applies, its Open item closes or its End time passes; one that went unanswered is never taken as a yes or a no. Deciding it does what it says and shows the outcome on the card; Atlas sends no reply about it.
_Avoid_: execution card (the engine's name for the work behind them), routine result card, wrapper

**End time**:
When an Atlas card that waits on the user leaves Home as gone unanswered: the earliest of the moment its own run said it stops being useful, its Open item's deadline and the end of the user's working day (the evening hour their Rounds stop), or the next day's end for a card that came after it or with less than two hours of the day left. The card's Open item remembers that it went unanswered, so a new card about it comes only with news. A draft the card's work prepared ends with the card, however the card went, and a card holding a waiting draft is never redone with a re-dated one.
_Avoid_: expiry, deadline (an Open item's own end), lifetime, TTL

**Chat card**:
A card Atlas raises in a chat for what the user asked there (an email to send, an action to allow, a question), shown as a message in that chat. Deciding it carries the chat on: Atlas hears what happened, replies and continues. A draft or question never expires, and a draft stays pressable when the user writes again (only Stop, their Discard or a newer draft of it ends it); an action waiting for Allow waits as long as the user's own turn does, expires after 30 minutes when raised with nobody waiting, and is cancelled by the user's next message. A question ends Atlas's turn; dismissing it tells Atlas to carry on without an answer.
_Avoid_: inline card, Approvals card (Approvals holds Atlas cards)

**Card wait**:
How a chat card holds Atlas's turn. A message to send (an email, a Slack message, an invite, a text, a website send) lets the turn go on, and its Send wakes Atlas with what went out. One action Atlas wants to take waits in place, and the user's Deny, Always allow or Allow once is that action's result. A question, a payment, a Take over or "Did this go through?" ends the turn, and the answer starts the next. An "Add rule?" card ends the turn with no words about it, and either press, Add rule or Not now, wakes Atlas to confirm in a line.
_Avoid_: blocking, parking (the engine's word)

**Answer kind**:
How the user answers one of Atlas's questions: one of its 2 to 4 options, or their own words in the box under them. Every question card offers options; a file Atlas needs is asked for in its message and comes with the user's reply.
_Avoid_: question type, input type

**Finding**:
An Atlas card with something Atlas found for the user to know: its heading, what happened, its Your move line when Atlas suggests a next step, any files the work made, and what it rests on folded under Why. It waits on nothing and never notifies; untouched, it fades off Home at the end of the user's working day and stays in What Atlas did. The code calls it a result card (`ResultCard`).
_Avoid_: result card (a Result is an action that went without a card), notification card, FYI card, routine result card

**Result**:
An action that reached people or the user's apps without a card because the user's Allow rule, the account's permission level or Auto Review let it go: an email, Slack message or text sent, a CRM or calendar change, typing and clicking on a website, something posted or bought. What Atlas did and what let it go, with its Grow, Save or Answer tag, shown in Home's Today's output. Not a Finding, which tells the user something Atlas found, and never Atlas's own working (its commands, deletes and pages only opened on its cloud computer) or setup (a routine or skill it saved, a helper it started); the Trail keeps every action, Results among them.
_Avoid_: receipt (a card's record once it went), finding

**Today's output**:
Home's list of what Atlas wrote, found and did for the user today, newest first: each document it made (Wrote), each Finding (Found) and each Result (Did), and nothing else. Nothing on it needs the user; what waits on them is under Needs you, and older output stays on Documents and What Atlas did. Atlas's own working and housekeeping (a status card) are never on it.
_Avoid_: activity feed, outputs, inbox

**Status card**:
An Atlas card that only says how Atlas's own work went: a routine's run that didn't happen, work that ended before it finished, the Open-items move's list of what it closed, a login card. There is no money in it, so it gets no Card valuation, however often its words are rewritten. It is no Finding: What Atlas did keeps it and Home's Today's output never shows it; one that needs the user still shows where Home lists what holds Atlas up.
_Avoid_: system card, notice card

**Question card**:
An Atlas card asking the user something the work can't go on without: the question as its heading, what happened under it, the choices Atlas offers and room for the user's own answer. The work waits for the answer. In a chat it is Atlas's widget (a SendToUser call of type widget): one question with up to six options, the last thing Atlas sends that turn, taking the user's own words only when Atlas allows them; the user's pick comes as their next message.
_Avoid_: prompt, clarification card

**Needs you**:
The page of everything waiting for the user's yes, answer or help, across chats, routines and Atlas's own work. Home shows the part holding Atlas's work up; Findings and Results need nothing and stay outside the waiting count. A card Atlas brought on its own leaves it by its End time at the latest, so each morning starts clean.
_Avoid_: inbox, to-do, pending

**Your move line**:
The line on a Finding saying what Atlas suggests the user do next, under what happened and in the same place on every Finding; a Finding with nothing to suggest has none, and a Finding of work nobody asked for (a Wake-up, an Open item's check) never has one: what the user must do there is a card with its button, a draft, an approval, the Connect card or a question. It never waits on the user: a draft or question that does is its own card, under Needs you. Supporting detail is never there: it is folded under Why.
_Avoid_: Needs you (Home's cards that wait), call to action, next step

**Earlier today**:
Home's short diary of what Atlas did and learned today, newest first and a few lines long: what went out on the user's yes, the questions it answered, at most one line of housekeeping. What is already a card on Home, and the documents in Atlas wrote, aren't repeated there; the whole record is What Atlas did.
_Avoid_: activity feed, history

**Stuck card**:
An Atlas card saying Atlas's own work (an Open item check, a Wake-up or a round) can't go on, once the Coordinator could not fix it and the fix is worth asking for, with the one fix the engine can carry out (Connect, Take over or Try again). Its first line under the heading is its need line: one plain sentence of what Atlas needs from the user and why, which its main key does ("Connect GitHub so Atlas can read why main is failing"); what happened folds under Details. Atlas writes the line as its stuck reason, refused unless it is one such sentence naming the app for a Connect; a card the engine raised gets the fix's own line (`store.stuck_needs`). A lost connection leads with Reconnect and why: read and act there again with nothing held, the one action it holds, the work it holds for a run or unnamed action, or the number of things it holds. A connection Atlas stopped watching leads with what its Try again does, since Atlas keeps trying by itself: it checks the app now, and reads a product now that has gone unread for over an hour. A site of an app Atlas can connect is never a Take over or a login card while the user could connect it: the card asks for the connection (`tools.connect_first`). Only work a fix would get going is stuck; with none, Atlas says what it got done as a Finding, or nothing. A routine's run waiting for the user to reconnect an account has no stuck card of its own: it waits behind that connection's one card. A connection's card holds the cards waiting on it too: a card off a chat whose yes acts through that connection (a Returned card among them) is drawn under it, counted in it and rings no notice of its own. One that failed while its routine runs again by itself ends quiet in the routine's history for the next run to act on, shown only when the failure repeats; an Open item check that fails and tries again is the same, its repeat one card on the item. There is one per cause, however many pieces of work hit it; it ends at its End time like any card that waits on the user, and comes back when work hits the same block again. Its Stop stops the work. The user never reads "Stuck" or a second "Paused": its top line says what it asks for (Reconnect, Connect, Sign-in, Retry or Check-in) and where the work came from ("Linear · ENG-42", "Atlas's check"), its main key what they do, Reconnect for an app they had connected, Connect for one never connected, and its pill says Paused ("Atlas has one piece of work paused").
_Avoid_: error card, blocker card, failure notice

**Returned card**:
A draft or held action whose send its connection turned back, because the connection needed reconnecting, waiting for the user again, still editable, instead of failing: nothing went, the yes it went on is spent, and it says it didn't go ("This didn't send.", then "Slack is back." once it is) with its yes key plus "now" ("Send now"). A held action says what it waits on instead ("Waiting until you reconnect Company CRM."), then that its yes runs it ("Company CRM is back. Allow once now runs it."). While its connection needs reconnecting its yes, and any card's that acts through that connection, is refused ("Reconnect Slack first."), pressed or said, in a chat too, where it keeps its keys. Said, its key's words are its yes ("send now"). One in a chat also puts up a Connect card for that app under its message, unless one already waits there; connecting answers it and wakes nothing, since the card's fresh yes sends it. A payment fails as before (`store.returned_cards`).
_Avoid_: retried card, failed card (that one's yes went and failed for another reason)

**Stuck routine**:
A routine the user set up that paused because only the user can fix what blocks it, after the Coordinator could not. Routines shows it with the reason and either the one fix (Reconnect, Take over, Try again) or the question it asked; the user's answer is written into its instruction and it runs once. It is not a card, and nothing about it comes to a chat.
_Avoid_: failed routine, broken routine, stuck card (that is Atlas's own work)

**App item**:
The thing in one of the user's apps an Atlas card is about (a Linear issue, an email thread, a HubSpot deal), shown in the card's about line by its app and its short reference where it has one ("Linear · ENG-412"; an email by its subject, else its sender: "Gmail · Your renewal invoice"), with Open to it there and its whole title on hover. Each app describes how its items look; one with no description shows its app and link.
_Avoid_: source item, object, record (a record is the Rolodex's)

**Yes word**:
The word on a draft or money card's yes, saying what it does: Send, Book, Cancel meeting, Accept, Spend credits, Buy, Pay and start. A card holding one action Atlas wants to take (a CRM update, a note, a launch, an app's action) says Allow once instead, beside Always allow and Deny, or Allow beside Deny alone when it can't be always-allowed. The engine names it on the card, and the main window, Compose and the spoken hint all use it; a spoken "approve" says yes to a card lit for a yes (Lit card), asking to confirm the first three times for its kind; never a click-only one. On a message to people the key itself also names who it reaches ("Send to Sam", "Send to Sam and 2 others", the card's `yes_key`), while the word said to approve it stays the yes word. A question card's key is Answer, never Send; said over Atlas's window, "answer" or "send" (the key's old word) both send its answers. While the user edits an email's people, its editor's key says the plain yes word until they match the card's again.
_Avoid_: approve button, action label

**Monitor**:
A routine that watches for changes its instruction says deserve attention. A schedule that
watches public pages, feeds or the web for a topic (Web watch) compares them before waking the
model; other sources use the run's tools.

**Web watch**:
A schedule's watch of the web for a topic: its query, what the user is looking for and, if
given, the sites to look on. A Perplexity monitor does the looking, run by Atlas on each run of
the routine and paused between them, and the newest findings it turned up are what the run
compares (`docs/adr/2026-11-25-a-routine-watches-the-web-through-perplexity-monitors-it-runs-itself.md`).
_Avoid_: web monitor, alert

**Approval card**:
An action-specific proposal waiting for the user's yes, its yes word saying what it does: outbound communication, sharing, a protected effect, or an action the user set to Needs approval or Auto Review stopped. It shows the exact action and destination; ordinary requested reversible edits do not need one. The user can edit supported fields (in its editor, or in words: "make it shorter", which Atlas rewrites and the card shows still waiting, with Undo) or dismiss it; a decision commits only the reviewed version once, at once, with no Undo. The user decides it by a click, a clear typed yes to the shown draft, or by saying "approve" through Compose when it is lit for a yes (Lit card), asking to confirm the first three times for its kind; never a click-only one by voice. Each decision keeps whether it was pressed, typed or spoken. One reply card waits per email or Slack thread: a newer reply Atlas drafts on the thread replaces the waiting one, unless that one is the user's (they changed it, or have it open in its editor now), which then stays.
_Avoid_: draft card, pending action

**Auto Review**:
The checking model that looks at an action that can change something before it runs and either lets it go or turns it into an approval card. It reads the user's Auto Review rules, blocks only an unasked outbound or binding effect, data leaving, destroyed data, a compromised machine or an Ask first rule, and lets anything it is unsure about go. It is always on for every user, with no switch to turn it off. Allow once on its card lasts the turn: the same kind of action in the same account (on the same site, on the cloud computer) goes unchecked until the user's next message. It never looks at reads, memory, drafts or a card Atlas is preparing, and can never lift the floor.
_Avoid_: safety check, request scope check, classifier, supervisor

**Auto Review rule**:
One sentence of the user's that steers Auto Review, kept in one of two lists: Allow automatically ("send my follow-up emails without asking") or Ask first ("always ask before anything goes to a client"); when both match, Ask first wins. Only Auto Review applies them, so an action the user set to Always allow, which skips the review, goes with neither checked. A new user has none, and each list holds 20 at most. A rule is saved only by the user: typed in, by Always allow on an Auto Review card (which may instead widen a saved rule to cover more recipients; Always allow on a card the user's permission level held changes that level instead, and adds no rule), by Always allow next time on a chat's Auto Review card that expired with a rule (which saves that rule and runs nothing), by Allow these recipients in an email or Slack draft card's Needs approval menu (a rule for exactly the recipients its Send went to, added only once that send went), or by clicking an "Add rule?" card Atlas shows when they say it in chat.
_Avoid_: standing permission, house rule, policy

**Permission level**:
What the user lets Atlas do with one action in one connected account ("Gmail (work) · send email"): Always allow, Auto-review, Needs approval or Off. Every action starts on Auto-review; the floor still applies on top. An action the floor keeps on its card every time (a purchase, a change in a money app) has only On and Off, and its row says Always asks you. Always allow goes with no review and no check of the user's Auto Review rules, an Ask first rule included.
_Avoid_: tool permission, mode

**Send now**:
Atlas sending an email or Slack message itself instead of making its approval card: Atlas calls the direct send (SendEmail, SendSlackMessage) because the user said not to show it first or an Auto Review rule covers it, or the account has Drafts off. Auto Review checks each one; a routine's run gives the reviewer the routine's saved instruction as what was asked, and nothing else lets a send skip its card.
_Avoid_: direct send, auto-send

**Drafts off**:
The user's choice, per Gmail, Outlook or Slack account, that Atlas's emails or messages from it go as Send now, skipping the approval card; Auto Review still checks each one and the floor still applies. The user sets it from a send's card menu or the send row on that account's connector page.
_Avoid_: send mode, no-draft mode

**Floor**:
The effects Atlas's code always brings to a card or refuses, whatever an Auto Review rule or Auto Review says: spending money or buying (Approve plus the user's passkey; a Link purchase is approved in Link instead), destructive deletes (deleting from the Rolodex among them), changing someone's access, and sends that reach many people or carry an attachment or a link to a private file.
_Avoid_: hard rules, guardrails

**Action decision**:
Atlas's one answer to whether a call runs, waits on a card, is refused or asks the user, given in code by one module (`atlas/tools/action_decision/`) to two questions: before the call runs, and when the card it proposed is made, since the rules for a send read the card itself. It applies the user's permission levels, the floor, Auto Review and the run's kind (a Round's work, a Subagent's) in one place, and one executor carries out its answer.
_Avoid_: gate, pipeline, approval flow

**A send goes once**:
The action decision's rule that work Atlas started itself never makes again a send it already made, still waiting for the user or gone in the last day: the same kind, account, people or place, thread and words, answering the same message. The second is not sent and makes no card; its run is told which send it repeats and whether that one went. The user's own request and their Run now may send it again, and a run of a routine never repeats a send that another run of the same routine made, whoever made the routine and whether its schedule or an event started the run: a routine sending its message again is what it is for, and the rule is for different runs reacting to the same thing.
_Avoid_: dedupe, idempotent send

**Passkey**:
The key the user adds once on a computer to approve purchases there: on a Mac, a key in its Secure Enclave that signs only after Touch ID (or the Mac's password); Windows Hello is to come. Approving any card that spends money or credits (a purchase, a credit spend, a Sales quote's Pay and start, a Finance card's refund or subscription change) takes the user's press plus the passkey's signature over a one-time challenge the engine issued for exactly that card, its shop, amount and payment method; the engine checks the signature, so no spoken "approve", Auto Review rule, permission level or forged click pays. A Link purchase takes no passkey: the user approves it in Link, on their phone.
_Avoid_: PIN, password, Touch ID approval, biometric

**Charge**:
What a card that spends pays, as it shows it: the shop, the exact amount and the payment method ("SaaStr · $399.00 · Ramp Agent Card (Software)", "Apollo · 40 credits · Your Apollo credits"). Its passkey challenge names the same three.
_Avoid_: price, cost (a cost card is the credit spend's card)

**Card stamp**:
The approval card's id, carried by the email or new meeting its yes sends (the email's Message-ID and a neutral header, Outlook's hidden property, the Google event's id, Outlook's transaction id), so Atlas can find in Sent or on the calendar whether it went. One way Atlas finds a checked send. Nothing a recipient can see says how it was sent.
_Avoid_: mark (that is Atlas's mark, the cube), card mark, tag (the card's Grow or Save tag)

**Checked send**:
An approved send Atlas can tell went or not by looking at the provider, so it looks before asking the user: an email or new meeting by its card stamp, a Slack message with words as the user's own message saying them in its conversation, and a calendar update, cancel or answer by reading the meeting back and comparing it with what the card asked and with the meeting as it stood before the card's first try. While Atlas looks, the card says it is checking and nobody is asked; the user is asked only when the provider can't say, or the meeting was changed some other way. A Try again sends only once the last try could no longer land and Atlas didn't find it, and never over someone else's change to the meeting.
_Avoid_: stamped send (a Slack message or calendar change carries no stamp), verified send

**Card group**:
Approval cards waiting on the same kind of yes (the same kind of action, in the same account, from the same chat or piece of work) shown as one card: its heading counts them ("10 emails to send"), each is a line the user can open to read and decide on its own, and one press of Send all (Allow all on held actions) or Dismiss all (Deny all) decides every one still waiting, up to 50 a press, each checked as any yes is; a group with one card still waiting is that card again. Its money is its cards' together: its tag, its row on Needs you, the page's In play line and the sort add the figures its cards show, each deal once, and where those figures mix currencies, books or cadences the group shows no figure and each card opened shows its own. Read from the cards each time, never stored. A card the floor keeps, money and credits and a click-only card are never in one, and there is no spoken "approve all" (docs/adr/2026-11-09-one-card-for-many-approvals.md).
_Avoid_: bulk approval, batch card, stack (Stacked execution is something else)

**Row title**:
The short name of an approval card in a list, made from what it does, at most six words and 60 characters. Visible twins use their message context to tell them apart; when the names still match, a distinct line under each names the draft.
_Avoid_: short heading

**Card heading**:
An approval card's first line: what it does and why it matters to the user, in their terms ("Reply to Priya to lock in the $30k pilot"). Atlas writes it with the card, and it is refused when it names an address, makes Atlas its subject or carries a dollar figure the card and its chat never wrote; a card without one says what it does from its fields ("Reply to Priya Shah"). The row shows the row title; the open card shows the heading. The account a card acts in shows under it only when the user has more than one it could act in.
_Avoid_: card title, card label, summary

**Click-only card**:
An approval card a spoken "approve" never decides, only the user's click: a money or spending card (it spends money or credits, changes a money app, buys something, or is a Sales quote) or an "Add rule?" card, which changes what Atlas may do on its own. The engine decides which and says so on the card (`click_only`); a spoken "not now" still sets it aside. A spoken "approve" decides every other card that is lit for a yes (Lit card), asking to confirm the first three times for each kind of action; the floor still keeps a send to many on its card. Find a time's "Send the invite" sends to ten guests at most when said.
_Avoid_: protected card, high-risk card

**Lit card**:
The one card on Atlas's own screen that the user's spoken words act on: the card they last pointed at or tabbed to, or "next" lit, else the newest one showing. Only it wears the dot light and says what to say to it, in a chat with several waiting cards too; lit from elsewhere ("show me the next one", a row on Home, Open in Approvals), it is scrolled into view. With no such card showing, a chat's question card wears the dot light while it is the one question waiting, since words said over the window answer it. A spoken yes or dismiss acts on an approval card only when the user asked for it: it was lit as they arrived, they opened it (Tab and a spoken "next" open it too), or, in the capsule, their press just drafted it. A card lit only because it is the newest showing needs a click.
_Avoid_: focused card, selected card, "this card"

**On-screen record**:
What Atlas's window showed when the user spoke over it: the page's name, and the lit card's id, kind and one-line summary. Spoken words that go into a chat or a page ask carry it, and Atlas reads it as data, so "what does this email want?" knows which email; typed words never carry it, and the user's message shows their words alone.
_Avoid_: screen context, screenshot

**Cost card**:
Shown when a credit-bearing action needs the user's decision; connected research credits already
covered by the request can be used without a pending card.
An approval card for spending the user's credits in an app: on a prospect list (Apollo's emails, Clay's research), showing what for, how many, the estimated credits and the user's balance, where Edit changes only how many; or running one app action that spends credits (Hunter's Email-Finder), showing the app, the action, what it runs on, the estimated credits (by what each item asks for where the app prices it so, as FullEnrich's enrichment does each contact's emails and mobile; "up to" when the app charges only when it finds something, unknown when Atlas has no figure, said in the app's words when no one figure can say it, as for TheirStack's webhooks) and the user's balance, with no Edit, and once done what the app answered, the credits spent and the balance after. Nothing is spent before Approve, and Approve does it once, saying so to an app that asks for the user's agreement in the call (SignalHire's `spend_credits_confirmed`), which no other call of Atlas's carries. Its kind on the wire is `credits.spend`.
_Avoid_: spend approval, credit prompt

**Quote card**:
The card that shows a Sales quote in chat: each step of the Atlas-supplied work with how many, the price each and the most it can cost, the total maximum, the user's Atlas balance and what it leaves, for a campaign the mailbox it sends from (the user's own, the Atlas mailboxes the quote buys, or the ones the user already has), how many emails each person gets over how long and the Footer every email will end with, and for Atlas mailboxes how many to buy and their Mailbox domains, priced by the supplier's own price check of that exact order, with how many months to keep them (1, 3 or 12 on the card, or any number in words). Change redoes the quote from the user's words, a new revision Atlas prices afresh; Pay and start sets the maximum aside, buys the Atlas mailboxes and starts the work at once; a stale quote, Atlas's lookups paused (their data allowance used up), a maximum past the balance, a balance gone down since that no longer covers it, or more than the Blitz share has left this month holds Pay back, saying which. Once paid it says while its Atlas mailboxes are getting ready, and once done it shows what was found (and bought), what was charged and what went back to the balance, when the Atlas mailboxes end, and says when the work stopped before it finished (the user's Stop, or a failure) or why Atlas's lookups paused, keeping what was found. A Renewal quote shows on one too, its yes Pay and renew. Only a click pays.
_Avoid_: cost card (credits in the user's own app), checkout, invoice

**Launch card**:
An approval card for starting a campaign or sequence sending, or for adding people to one that
is already sending, since they get its emails at once. It shows the campaign or sequence, its
emails, people, sending accounts and schedule where available, and the app's confirmed outcome
afterward. Adding people to a non-sending draft or paused campaign is preparation that may
proceed within the user's request; an explicit request to review it first still requires Apply.
Starting or enrolling people into sending waits for the specific launch approval. Nothing is
sent before Approve, and Approve does it once; there is no Edit.
_Avoid_: send card, campaign approval

**Finance card**:
An approval card for anything Atlas would change in one of the user's money apps (Stripe, Ramp, Brex, QuickBooks and the like), from attaching a receipt to sending an invoice or a refund; only reading goes ahead without one, even inside a task or a routine. Nothing changes before Approve; there is no Edit, the user asks Atlas for a new card instead. A purchase's card shows what is bought, where, for how much and with which card; with Link it follows the user's Allow or Deny in Link rather than asking twice, and with the user's Ramp Agent Card, which Ramp doesn't ask about, its Approve is the yes. Its kinds on the wire are `finance.write` and `finance.buy`.
_Avoid_: money card, payment approval, spend card

**Restricted key**:
A Stripe key the user's Stripe admin makes for Atlas, marked as used by an AI agent, that can do only what the admin gave it; how a user who can't install Esoteria's Stripe App connects Stripe. Atlas refuses a secret key, which can do anything. Stripe's approval rules may hold what such a key asks (a refund, a cancellation) for an admin to approve in Stripe.
_Avoid_: API key, secret key, agent key

**Admin link**:
A link the user sends whoever runs a money app at their company (Stripe's or QuickBooks' admin, not an Atlas admin) when only they may connect it. Opening it starts a sign-in for the user's Atlas; the connection lands there alone and says who connected it. It works for seven days, until it has connected once.
_Avoid_: delegated sign-in, share link

**Spend request**:
Link's request for the user's Allow on one purchase, made when Atlas proposes a purchase card: Link
asks on the user's phone, and the card follows its answer. Allowed, it hands Atlas the one-time
card; denied, cancelled or left 30 minutes, nothing is charged.
_Avoid_: payment request, approval request

**One-time card**:
A single-use card for one purchase, from Link or the user's Ramp Agent Card, capped at its amount. The engine holds it in memory only and the cloud computer types it into the checkout's card fields itself (fill and pay); the model and the user's card only ever see its last four digits.
_Avoid_: virtual card number, card token

**Unscheduled meeting**:
A call or in-person meeting Atlas records without a calendar invite. It has its own retained meeting identity, capture times, transcript and Page ask; the Calendar marks it as not on your calendar. One nobody spoke on is a **Stray recording**, not a meeting.

**Stray recording**:
A recording started by mistake: no calendar meeting holds it and nobody spoke on it. Atlas gives it no write-up and leaves it off the Calendar; a calendar meeting's silent recording still says nobody spoke.
_Avoid_: accidental meeting, empty meeting

**Allowance**:
A configured resource limit, such as cloud-computer hours. Task execution has no task or profile dollar allowance; a Free week's Model allowance is the one dollar limit on a profile.
_Avoid_: cost quote, approval budget

**Reservation**:
An estimated cost recorded for an admitted paid operation until its cost is known or its bounded window ends. It tracks cost without enforcing a dollar ceiling. Uncertain operations retain their reservation until reconciled.
_Avoid_: charge, invoice

**Routine memory**:
Profile-local evidence and progress belonging to one routine: previous useful results, processed
items, unfinished attempts (each with when it ran and why it failed, so a run sees a failure
repeating) and watched-page observations. It starts afresh when the routine's
instruction or what its trigger watches changes, not when only its timing does. Historical
evidence grants no authority.

**Quiet check**:
A successful routine run with nothing useful to report (its watched pages unchanged, or the run
saying so itself), retained in routine history without a default Atlas card on Approvals or a
notification. Failures and questions stay visible.

**Skill** — reusable instructions, references, helpers or templates that Atlas loads when a
task needs them. Skills can be bundled or personal; a Skill cannot give Atlas access or tools the task does not already have.

**Skill review** — Atlas's weekly look back over what the user asked it for, saving at most two
skills itself: a new one for the same kind of job asked for three or more times,
or an update to one of the user's own skills they kept correcting after it ran. It reads each
conversation as it went, with its Run marks, those where a skill fell short first. The user is
never asked: What Atlas did records each save in words with no skill in them ("Learned how to do
“Renewal account summary”", "Improved how to do “Weekly pipeline email”"), with an Undo that puts
the skill back as it was while it is still as Atlas saved it. An update saves only over the version
the review read; a new skill comes once, and a week with too little to look at costs no model call.
It is a Job, run once a week. A "Save as a skill?" card made before still saves on its press. Atlas
also offers a skill in the moment, in a line of its chat.
_Avoid_: learned skills, skill audit, auto-saved skills

**Subagent-only skill** — a Skill marked `subagent_only: true`: the prompt lists it only for a
Subagent, though any run can still load it by name.

**Imported skill** — a bundled Skill kept as it was first written (a general skill,
a skill made for one app, or a bot template), its origin recorded in its `SOURCE.json`. Only names change, by the shared mapping table; a
line false about Atlas is deleted, replaced with Atlas's route or joined by an Atlas line, each
listed in its `CHANGES.md`; a step Atlas can't do yet gains a **can't-do line**, "Atlas can't do
this step yet: <capability>", naming one of a fixed list of capabilities and never one Atlas has
(`tests/skills/import_rules.json`). Scripts and other files that aren't Markdown (`.md`,
or `.mdc` rule files) are copied byte for byte.

**Connector guide** — a `using-<app>` Skill for using one connector's operations well: the prompt
lists it only while the user has that connector connected, though any run can still load it by
name. `using-connected-apps` is shared by every connector and listed once any app is connected;
`using-custom-mcp` is listed once a custom MCP server is.
_Avoid_: usage guide (the `usage_guide` field names one), provider guide

**Guide reminder**: a line on an app's tool result telling Atlas to load that app's
Connector guide before its next call of the app's tools. It comes after a step whose app call
worked while the guide isn't loaded in the context, at most once a step for each app, and again
each step until it is loaded (`atlas/harness/guide_reminders.py`).
_Avoid_: guide nudge, plugin guide reminder

**Connector skill** — a bundled Skill a connector brings beyond its Connector guide: one of the skills made
for that connector's app, such as `notion-tasks-build` or `slack-block-kit`, named
`<app>-<skill>`. Like the guide, the prompt lists it only while the user has that connector
connected (`connector_skills` in `atlas/tools/skill_guides.py`), and any run can still load it by
name or find it with a query. A skill list past its budget cuts its description before any skill's
but a Template skill's. It is an Imported skill whose `SOURCE.json` names its origin
as a plugin, the plugin and the plugin's own name for it.
_Avoid_: plugin skill, connector guide

**Template skill** — a bundled Skill that comes from a bot template, such as `competitor-pulse` or `stage-gate-audit`. Atlas takes the skill, not the
template: no bot, its memory or its routines come with it. It is listed, found and loaded like any
other bundled Skill, except that a skill list past its budget cuts its description first, with the
connector skills'. It is an Imported skill whose `SOURCE.json` names its origin as a bot template, the template
and the template's own name for it.
_Avoid_: marketplace skill, bot skill, template

**Site guide** — a Skill for using one website well on the cloud computer's browser: what the
guide covers, the fastest path through the site, and what to do when that path fails.
_Avoid_: site playbook, playbook

**Load-first rule** — a line in the prompt's Skills section naming a Skill to load before a kind
of step, such as `sign-in` before a login page or `skill-authoring` before saving a skill. It is
said only while that Skill is listed and the run can take the step.

## Teach Atlas

Showing Atlas a task on its cloud computer so it learns a reusable skill: Teach a task on the Screen records the task's screen, and Stop recording has Atlas learn it
from the video in the chat, where the user can correct it. The app calls the skill's text
"instructions" and never says "skill"
(`docs/adr/2026-10-12-the-app-never-shows-the-llm-wiki-skills-or-projects.md`).

## Demonstration

A deliberately recorded example of how the user performs one task: a video of the cloud
computer's screen, at most ten minutes, with a log of the pages its browser was on.
- **Linear event binding**: a protected profile-local signing secret and exact connection,
  team, routine revision and event filters, reached through an opaque registered gateway route.
- **Connector write intent**: a durable connection/request ID, operation, payload and resource
  identity retained before a provider write, with its confirmed receipt when known.

**Public source**:
A public information source a user enables for research without connecting an account. Its availability belongs to that user's Profile.
_Avoid_: Anonymous account, public connection

**Research charge**:
A bounded use of a research provider, with its provider units and money estimate distinguished from model billing. A charge with an unknown outcome remains reserved until evidence resolves it.

**Retention review**:
Dated operator evidence that a provider agreement permits Atlas storage; unsupported deletion duties keep that provider unavailable.
**Research polling interval**:
The minimum spacing of a schedule that watches pages or feeds; fifteen minutes, unless the user explicitly asked for faster (at least a minute).

## Default brief skill

The bundled, complete workflow for a morning brief, pre-meeting brief or meeting write-up.

## Personal brief skill

A user-owned complete package with the same logical name, replacing the default's procedure,
description, structure and source selection: where every lasting change the user asks for in a
brief goes, written from the default with only what they asked changed. Removing it restores the
bundled default.

## Brief note

Retired 2026-11-04 (`docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md`): a lasting
change the user asked for in a built-in brief, kept on that brief and read only by its own runs.
A lasting change is now the user's own version of the brief's skill (Personal brief skill), and the
notes kept before moved into it. Which meetings get a brief is still a switch.
_Avoid_: brief preference, override

## Brief edition

One retained Markdown result for a dated morning or a meeting occurrence/transcript version,
with its Task, effective skill version and read stamp. A refreshed brief is a new edition.


## Idle hibernation

An opt-in EC2 sleep that retains the cloud computer's RAM after work becomes idle. Ordinary
stop/start remains the fallback and does not promise unsaved program state.

## Workload fence

The root-owned kernel cgroups that keep browser, display and app processes frozen until Atlas
rechecks current task authority after wake. The service guard stays responsive.

## Cold recovery

Recovery from saved disk state after a fresh boot or service restart. Files and browser profiles
remain; unsaved memory may be lost, and uncertain actions are not replayed.

## Recovery point

An independently retained encrypted data-volume snapshot, with Profile lineage, consistency,
completion time and bounded retention. It does not contain a promise to preserve app RAM.

**Evidence-backed saving** — retired 2026-10-23. Atlas once chose internal Rolodex or LLM wiki
updates from evidence it read, through `knowledge_save`. A **Reading** now files what Atlas
learns into Rolodex pages; during the day a run writes a page only for the user's word.

**Card revision**:
The exact version of the action details a user reviews. Approval of one revision grants no permission to execute different details.

**Decision receipt**:
Atlas's recorded acceptance of a user's particular card decision. It confirms the decision was accepted; the action's outcome separately says whether the provider accepted or completed it.
