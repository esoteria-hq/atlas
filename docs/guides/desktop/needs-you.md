# Needs you and Home

Needs you: its cards, stuck cards, the Connect card and its waiting row, the Secure Form and a saved login's fill; Home's Today's output and first useful discovery on Home. Moved from `desktop/AGENTS.md`.

Approval rows use the engine's `row_title`, with the full heading kept on the opened card.
Unresolved twins show `row_detail` visibly even in plain or held rows. Failed rows read
`stopped_on`; opened cards read the engine's failed outcome explanation. Older engines retain
the heading/summary and failed-line fallbacks, and card groups keep their group heading.

Needs you lists every approval, question and paused card of Atlas's own work (its wake-ups, its
round, the user's routines), never a chat's: a chat's cards and questions stay in the chat;
a result shows there only when a notice opens its work (`approvals/{id}`). Home leads with
Today's output (`app/home/HomeOutput.tsx`, `.scratch/home-today-output/spec.md`), then only the asks
holding Atlas's work up (`HomeNeeds.tsx`). Today's output is one list, newest first, of what needs
nothing from the user and came today (since midnight on this computer's clock; older ones stay on
What Atlas did and Documents), never anything a chat made (its documents and the Results its
requests let go stay in the chat, on Documents and What Atlas did): Wrote (a document made today,
read or unread; the unread morning
brief stands open above the list), Found (a Finding, its card opening in place, its top line
`Found`) and Did (a Result: work that went with no card, unseen, from `api/home-results.ts`, with
the done mark and what let it go in What Atlas did's words, `byWords`). The Results drawn (the first
six, or the first three while Home shows a holding-up card, or the first one under the open brief
card; the rest once "N more today" opens) are told to the engine (`trail.shown`,
`useResultsShown`) once every list Home reads has loaded, which starts their money research;
reading them starts none. A Did row's tag changes when it finishes: `financial.changed` reads the
Trail again (`useFinancial`). A Result opens in place, one thing open at a time with Findings
(`HomeResult.tsx`, its words `result-words.ts`): its kind and app ("Email · Gmail"), then its
outcome in the green state pill with its worth after a dot ("Sent · $48,000 Grow", Answer without a
figure), time, heading and what went, a rule box "Went without asking: <what>" for a rule, Always
allow or Auto Review ("You asked for this" alone for what the user asked for) with Edit rule
(Settings at that rule, `AutoReview.tsx` opening an Allow rule too) when a rule let it go and
Settings still has a rule in its words (the record keeps the words, not an id), and Ask me first
next time (only for a rule, Always allow or Auto Review: the click saves an Ask first rule naming
the action and recipient through `auto_review.add_rule`, with a 5-second Undo that removes it),
Open the record and Open in its app; opening it marks it seen (`trail.read`), so a read after it is closed
leaves it out; while open it stays, though Home reads again. Found and Did carry their Grow, Save or Answer tag; six show (three or one as above), then "N more today",
counting only today's. Its count, All documents and What Atlas did head it, and it is drawn
whenever it holds anything. Completed actions, including work that went with no card, live on What
Atlas did (`app/trail/`), each with what allowed it and its receipt (one done only for the user,
a Rolodex delete or a skill saved, too: headed Done for you, with the pages it also changed). A
skill the weekly review saved on its own ("Learned how to do …") has an Undo on its receipt
(`trail.undo`, once per press), which says what came of it and then reads Undone.
Quiet reads are folded and
summed. What Atlas is watching, beside its heading, reads `source.list` health, independently of
sign-in, and counts only enabled routines.
See `docs/specs/2026-10-31-needs-you.md`. Not now and
Dismiss go through `execution.attention` (`cards/use-card-attention.ts`); Not now's toast says when
the card comes back (`setAsideWords` in `shared/card-outcome.ts`: "Set aside. Back tomorrow at
8am."), Dismiss reads the approval list again (a result's Dismiss takes the approval cards its work
prepared); a refusal says the engine's reason on the card. An approval card's own Not now is
`approval.decide {decision: "not_now"}`: the approvals store (`store/approvals.ts`) drops a card
whose `set_aside_until` is ahead, toasts when it comes back, reads the list again at that moment,
and takes in a pending card the engine shows again (its morning came, or Bring back); in a chat
the card stays in place with no keys until its morning, the toast saying when. Not now's words
follow the user's time zone (`useRepZone`), as the engine's 8am does; a question card, a stuck card,
a routine's change to itself and a result each have Not now, a routine-change card's never
cancelling the change; a question card's Dismiss, like a stuck card's, stops its work first. A
chat's own question card has Dismiss alone (`session/AtlasAsks.tsx`,
`task.dismiss_question`: Atlas carries on without an answer), staying in the reply as its settled
line; a helper job's question in a chat keeps Not now and Stop (`execution.attention` on its
run), since its Stop stops that helper's work. A
chat's approval card notifies like any other, its banner skipped only while that chat is on screen
in a focused window (`viewing_session_id`, `tests/renderer/chat-approval-banner.test.tsx`). What Atlas did lists the
dismissed cards under Everything (`trail/DismissedCards.tsx`, `trail.dismissed`), each with Bring
back (`trail.bring_back`; a refusal, or an answer it didn't take, says why on its row); a card Atlas
withdrew itself (its ask already done or no longer applying, its Open item closed, replaced by an
"Updated: …" redo, or gone unanswered at its end time) says so on its row ("Withdrawn by
Atlas: " and `withdrawn_reason`) and keeps Bring back. A card
whose yes failed with nothing gone (`stuck`) never leaves silently: it stays on Approvals, Home
and in its chat reply as a stuck card, its top line naming its app as while it waited,
its pill "Didn't send" (or its `outcome`'s word), the engine's reason one line under its heading
(under its own sentence for a failed kind, the `problem` the send came back with), Not now off a
chat (`approval.decide {decision: "not_now"}`, which sets a stuck card aside as a waiting
one), Discard or Deny (`noKey`) and Try again (`try_again`) (`card-bars.tsx` `FailedKeys`); when
the app it acted through is one the engine lists as needing reconnecting (`connection.list`; its
mailbox's Google or Microsoft by address, Slack by workspace member, else the app it names:
`lost-app.ts`), Reconnect {app} is the main key, and when that app has no connection left at all
(live 2026-11-06: "Slack isn't connected any more"), Connect {app}; either opens its drawer on
Connectors, with Try again beside it (a failure's reason reaches the app only as words, so no other fix is read from it),
counted as stuck work (`store/approvals.ts` `stuckParts`). After a
yes, a chat's card links a sent card's https `link` as "Open in {link_app}" on its settled line
(`OpenIn`, `CardActionState.tsx`; Gmail,
Google Calendar, the CRM, Linear…; Slack's permalink without one); a card from outside a chat has
left Home once it went, so its receipt on What Atlas did (`trail/TrailReceipt.tsx`) carries the
same "Open in …" from the record's `opens`. A tool action's card never
repeats its heading: the body is the action's lines. The Connect card in a chat
(`cards/ConnectCard.tsx`) is one row under the reply's words in every state,
never the shared frame (no head line, rule or footer): the connector's mark
(`ConnectorMark small`), the app's name with its shelf and what Atlas reads there ("CRM · deals,
contacts and activity", from its tile on Connectors), and Connect, black like every main key, as
wide as it holds; no Not now (the user, 2026-11-06: the next message answers it), its region still
named "Connect <app>". Connect starts the app's sign-in from the chat, in the browser
(`useSignInHere`, `app/cards/use-sign-in-here.ts`: the drawer's sign-in, `ConsentSheet`'s
`useSignInWait`); while it waits the same row reads "Waiting for <app>", "Sign in to <app> in your
browser" and the provider's hint, that line breathing a few times and then still (no spinner:
Atlas waits on the user there), with Reopen, which starts the sign-in again; settled,
the row reads "<app> connected" and the account, or "<app> not connected", with no keys. An app that asks
something first (an address, a note before its sign-in, an admin) or another account opens its own
steps on Connectors; never
"Stuck", with no Grow/Save/Answer tag. It is an asked card (`api/asked-cards.ts`, read from `connect_card.list` kept live by
`connect.card`): Connect opens the connector's drawer (for one asked by an MCP server's address,
`server_url`, that server's setup over the chat: its catalog entry's `McpSetup`, or Add custom MCP
filled in with the address and its host; one asking to reconnect a lost custom connection,
`connection_id`, opens that connection's Reconnect on Connectors, and one for a server already
saved opens it there too, so its Connect waits until the custom connections are read), Not now is `connect_card.not_now`, and a
settled one collapses to an expandable line with Connected and the account and workspace that answered
it (`connected_account`, `connected_workspace`), or Not now. One for another
account of an app already connected names it ("Connect HubSpot · jordan@acme.com"); its Add account
opens that connector's Manage on Add another account (`ADD_ACCOUNT`, `ManageSheet adding`: Change
how it connects for a key), and a sign-in that misses it reads "Connected <that account>", "That
isn't <target>. Add the account that is.", asking again. One for an app that connects with only a
key (`key_help`) uses the same frame (`KeyCard`): "Instantly · API key" and its time,
"Instantly API key", the connector's own hint, one masked field, "Stored securely, never shown to
Atlas" at the left of Not now · Save. Save is `connect_card.save_key` (the Connectors page's key
path in the engine); a refused key says the engine's words on the card, which stays open; saved,
it shrinks to "Instantly · Saved · Saved securely and kept private"
(`tests/renderer/connect-card-key.test.tsx`). Info cards (GLOSSARY: Info card;
`cards/InfoCards.tsx`) sit under the reply's words, in the order Atlas gave them, before its
Connect card. Quiet chats get `info_cards.shown` live and the `info_cards` part in history.
Streaming chats read the same cards from the `ShowInfoCards` step. A message that showed cards
by id carries `cards_at`: the reply shows its words up to there, its lead, and the cards in
place of their lines (`sentMessage` in `store/reply.ts`). A headline
reads "Headlines", the title and "{source} · 2 hours ago · {why}" (`agoOf` in `lib/time.ts`; a
pipeline worth only as the engine's `why` says it), a product a picture tile (an icon: the
renderer loads no picture from the web) under "Product", the name and "{price} · {seller} · 4.6★ · {availability}",
a shipment "Shipment", the item and "{carrier} · {status} · arrives {arrival}", each top line
ending in when its step showed it; a part the engine
left null is left out. Nothing to approve: the one key, Open (Track package on a shipment), is a
link main sends to the user's browser (`tests/renderer/info-cards.test.tsx`). The Secret request
card (`cards/SecretRequestCard.tsx`, GLOSSARY: Secret) sits under the reply whose `request_secret`
step asked. Its masked value goes only on `secret_request.submit`. Settings › Vault lists the
names and lets the user add, replace or delete a secret. The Secure Form
(`cards/SecureFormCard.tsx`, GLOSSARY: Secure Form) sits under the reply whose
`RequestUserForm` step asked (an asked card, read from `secure_form.list` kept live by
`secure_form.card`), and on Approvals among its work's asks (`WorkAsks`, from
`ExecutionCard.secure_forms`; the task waiting on it shows no question card of its own). A form
with a secret field is one row: the site's tile (its app mark when Atlas knows the site, else its
initial), its title, "Opens a secure form" (on Approvals after the work's about words) and Open, black
like every main key (on Approvals after Not now, which sets the work aside: `WorkNotNow`, `use-card-attention.ts`).
Open shows the form in a panel (`Dialog`): the title and host, a labelled input per field
(`type="password"` for a secret, `one-time-code` for a code), the page's password rules word for
word when the form carries them, "Atlas submits it once it's filled in." for a one-field code, a
"Save to the Vault" checkbox, ticked already, on a `savable` login form (sent with Submit as
`saving`: `vault` ticked, `once` not), the note "Never shown to Atlas. Filled directly into
{host}." and Cancel · Submit. Cancel is the user's no: it sends `secure_form.dismiss`, the form
ends as Cancelled and Atlas carries on knowing they declined; an uncertain form's lone Cancel does
the same. On a login card's form that Cancel is the card's Dismiss, so no new login card for that
routine and site comes for a day (`store.login_cards`). Escape or a click outside only closes the panel: what was typed is dropped and the row
stays to open again (`docs/adr/2026-12-01-cancel-on-a-secure-form-ends-it.md`). A form with no
secret field is a card with its fields, one line saying what's typed goes straight into the page
and Atlas never sees it, and Submit, inline. No form offers Do it on the screen, and off a chat a
form can be put off with Not now (the engine's `secure_form.on_screen` stays for other paths). The values live only in
the form's own state while typed; Submit sends them on `secure_form.submit` alone and empties the
inputs, so nothing reaches the chat store, the page copy or another request. A settled form says
how it ended (in a chat as its settled line, `docs/guides/desktop/atlas-cards.md`: Filled, or Submitted when the page was
submitted, a login adding "Saved to your Vault." or "Used once, not saved."; Cancelled; No longer
needed). An `uncertain` form's row says the page may already hold the values or have submitted its
code, and its panel says so with Cancel only, never another Submit. It stays on Approvals while
uncertain. Reconnects and stale session replay refresh the form list, including a fill
interrupted by an engine restart. The fake engine's forms and every value a Submit sent are
`fake-secure-forms.ts` (`engine.secureForms`, `decline` for a form declined elsewhere; its forms,
like the saved-login and Secret fakes' cards, kept by `fake-asked-cards.ts`); tests:
`tests/renderer/secure-form.test.tsx`. The coding job card (`cards/CodingJobCard.tsx`, GLOSSARY:
Coding job) sits under the words of the latest message that
lists the job (`SentMessage.codingJobs`, `jobCardsUnderLatest`), never in their place, read from `coding_job.list` kept
live by `coding_job.card` (`api/coding-jobs.ts`, `useLiveCards`; never an asked card, so a job never
puts its launch under the run going, and a chat whose job waits only on its coding jobs isn't
"Atlas at work": `use-tasks.ts` `jobWorks`). One job: "{coding agent} · Coding job"
(`CARD_KIND.codingJob`) and its state in the pill (Starting, Working, Done, Failed, Stopped,
Outcome unknown), its title, "On the cloud computer" or "On your Mac", then Repository (or
Project: New project), Branch when it reads as words, Changes ("+N −N · N files") and Pull request
(Draft, Open, Merged, Closed); its pictures as tiles that open full size (`PictureViewer`), its
recordings as tiles that play beside the chat, its other files as chips with their size (a Mac
job's as Mac file cards); then Stop while it works (`engine.once("coding_job.stop")`, one key per
press; the engine's words when it didn't go), Open (its work in the side pane,
`cards/CodingJobView.tsx`, read from `coding_job.work` every 3 s while it runs: what it was asked,
what it said and each step) and View PR. Several jobs in one message are one card, "{n} coding
jobs", of compact rows: state, title (opens its work), "PR · {state}" or its branch, and Stop while
it works ("Stopping…", then "Couldn't stop" when it didn't go). No code, no diff, no Grow, Save or
Answer tag. The fake engine's jobs, each Stop and each job's work are `fake-coding-jobs.ts`
(`engine.codingJobs`: `launch`, `move`, `said`, `stopped`, `stopRefusal`); tests:
`tests/renderer/coding-job-card.test.tsx`. The saved-login row (`cards/SavedLoginRow.tsx`, GLOSSARY:
Saved-login row) sits under the reply whose `browser_fill` or `password_manager` step filled
(an asked card, read from `saved_login.list` kept live by `saved_login.card`): the site's tile,
its host, "Saved login · {username}" (the manager's name for a password manager's) and a pill,
Filling… then Filled or Failed with the cloud computer's words, and no keys, since no fill today
waits on the user's say. A Vault login on a website it isn't saved for asks first on a small card:
"Also use your {title} login on {host}?", "Saved for {hosts}", Don't allow · Allow (click only),
and a lookalike warning as its caption. Allow (`saved_login.allow`) turns it into the
fill's row; Don't allow (`saved_login.decline`), or its work ending, shrinks it to its settled
line. The fake engine's rows and each press are `fake-saved-logins.ts` (`engine.savedLogins`:
`show`, `settle`, `pressed`); tests: `tests/renderer/saved-login.test.tsx`. An app permission
card (`mac_app.use`, GLOSSARY: App permission card; `approvals/MacAppCard.tsx`) is an approval
card on the shared frame: "Your Mac" on its top line, the engine's "Let Atlas use Numbers on your
Mac?" over "Atlas can see Numbers and click and type in it", no body, "Allow lasts for this
request." in the key row's left slot (`CardKeys`' `menu`), and the held-action keys with the
engine's words: Don't allow · Always allow (a click only) · Allow. Settled it reads Allowed,
Always allowed (detail: turn it off in Settings) or Not allowed (the engine's `outcome`); expired or
cancelled, as any held card. The fake engine's always-allowed apps are `fake-mac-app-grants.ts`
(`engine.macAppGrants`: `allow`, `removed`); tests: `tests/renderer/mac-app-card.test.tsx`. How
texts go is `fake-text-sends.ts` (`engine.textSends`: `withoutAsking`, `allow`, `removed`); tests:
`tests/renderer/text-sends.test.tsx`. The fake engine keeps attention and every fix as the engine does
(`tests/renderer/fake-card-attention.ts`, `fake-stuck-fixes.ts`; the work itself is seeded with
`fake-atlas-work.ts`, and a built-in brief's Run it now answered by `fake-brief-run-now.ts`). In developer mode a card folds the work's task panel away under
"Task details" (`cards/TaskDetails.tsx`). Tests: `tests/renderer/atlas-cards.test.tsx`,
`routine-executions.test.tsx`, `stuck-cards.test.tsx`, `brief-cards.test.tsx`,
`not-now-and-dismiss.test.tsx`, `connect-card.test.tsx`, `card-after.test.tsx`.

## First useful discovery on Home

Home reads `discovery.status` through the normal engine client (`api/first-discovery.ts`), polling while Home is mounted and refreshing after reconnect. Its greeting/progress distinguishes investigating, checked quiet scope, partial coverage, retry and pause rather than treating an empty card list as all-clear. Excluded existing users get no onboarding indicator. While it waits for mail ("Connect your email and Atlas starts looking."), under the line Home offers the account the user signed in to Atlas with, filled in (`app/home/ConnectMail.tsx`): a row as wide as the ask box, named "Signed in as <email>", showing the email, what one sign-in brings in one plain line ("Gmail and Google Calendar", or "Outlook mail and Outlook Calendar"), and a key that reads Connect and is named Connect Gmail and Calendar (or Outlook's words), which starts that sign-in here with the email as its login hint, as a Connect card's Connect does (`app/cards/use-sign-in-here.ts`), saying "Waiting for <app>" with Reopen until it lands. Not now folds it to a single Connect email key on this computer (`atlas.home.mail-offer.not-now`), which opens the mail connector's own steps on Connectors; an account from neither provider, or a server not offering its connector, gets Connect email alone. A user new to Atlas is welcomed ("Welcome to Atlas, Dana."), never greeted as a return ("Back at it!", "Dana returns!"): new means this computer hasn't greeted them (localStorage `atlas.home.greeted`) and the engine lists no chat of theirs (`session.list`). A user with a chat gets the usual lines, on a new computer or the first Home after updating too, and Home says neither greeting until it knows which. `DiscoveryProgress` shows bounded checked conversation counts and incomplete-source reasons; the ordinary ask box and Home cards remain usable.

Findings are normal Atlas result/prepared-action cards, with source evidence and the existing keys. `HomeOutput` observes a finding row's actual viewport intersection and document visibility before idempotent `discovery.seen`; a visible collapsed row counts, while hidden windows and below-fold rows do not. This introduces no special OS notification policy, new tracker dashboard or required discovery questionnaire. See `docs/specs/2026-10-18-first-useful-discovery.md`.
