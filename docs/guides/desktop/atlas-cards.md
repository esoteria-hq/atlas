# Atlas cards

Atlas cards in full: the three rules, card groups, user-facing words, the layout, Home and chat, the keys, the tag, the state pill, the rule box, settled lines, the work behind Atlas cards, proactive work's cards and their money. Moved from `desktop/AGENTS.md`.

**A spoken yes and the engine's first-three count**. The engine
holds the count and says it on the card as `spoken_confirm`, read in one place
(`shared/spoken-rule.ts`: absent, passed, or an ask). Absent, the window keeps its rules: a card lit
by arrival takes safe words only. Passed, a spoken yes or dismiss acts at once, on an arrival-lit
card too. An ask: the first spoken yes decides nothing; the lit card shows the engine's question in
its refusal line's slot, one say phrase (`yes`), every key in place and a 1 px ink hairline over the
wait (`app/approvals/card-asking.tsx`), and comes into view if it grew under the fold. A second yes
on that card sends the decide; anything else said, the light moving, Escape, the clock, a new
revision or 2 s out of reach ends the question with nothing decided. A click is never asked about.
A spoken decide says how its card was lit (`lit`: `arrival` or `opened` in the window, `drafted`
in the capsule) only to an engine with the rule. A card lit only because it is the newest showing
(a chat's newest waiting card the user never aimed at) is neither: with the rule, a spoken yes or
dismiss on it needs a click and nothing reaches the engine (`litBy`). A 4015 the desktop can turn into a question opens
it from the refusal's `data`, any other needs a click. The capsule says nothing for a question the
window asks (`asked`).

**A send that failed before a reconnect comes back as a reminder**. The
engine returns the card to waiting marked `failed_before`, read in one place
(`app/approvals/failed-before.ts`). The card says one line under its title, made from the engine's
own word for a yes that did not go (`This didn't post. Slack is back.`), its second sentence
dropped while the connection is gone or lost again. A held action says what it waits on instead
(`Waiting until you reconnect Company CRM.`), then that its yes runs it (`Company CRM is back.
Allow once now runs it.`), a custom connection's name read from the custom connections.
Its main key is its yes key plus ` now`, and
Needs you's row says the same line. It is an ordinary waiting card in every other way, and never
drawn inside a card group.

**Three rules every card keeps, each in one place and held by a test** (2026-11-07):

- **The top line names what the card is and where it came from.** `CardHead` builds it for every
  card: the icon, the kind word (a `KindWord`, never ""), and outside a chat the routine, the app
  item, else the origin's words (`ORIGIN_WORDS`, a `Record` over `ExecutionOriginKind`). A paused
  card's kind is what it asks for (`FIX_KIND` in `StuckCard.tsx`: Sign-in, Retry, Check-in;
  Connect or Reconnect), never "Paused", which its pill says. `tests/renderer/card-top-line.test.tsx`
  walks every kind word, every origin and every fix and fails on a top line that is a lone icon.

- **The pill says one thing.** `pillSays` (`components/card-state.tsx`) decides it for every card,
  row and receipt: a state alone while Atlas works or once it failed, paused or closed (live
  2026-11-07 "Paused · Answer" read as an instruction); a done card's state and its money ("Sent ·
  $14,000 Grow", "Sent · Answer"); a waiting card's tag, its figure or else Answer (the user kept
  Answer, 2026-11-07).
  `tests/renderer/card-pill.test.tsx` runs every state against every category.

- **Words a user reads never name the server's insides** (User-facing words, below).

**Card groups** (`docs/adr/2026-11-09-one-card-for-many-approvals.md`):
cards sharing the engine's `group` are one card, `app/approvals/CardGroupView.tsx`: its heading
counts them (`api/card-groups.ts`), each card a line opened in place to decide alone, and Send all
or Allow all and Dismiss all or Deny all calling `approval.decide_all`. Needs you, Home and the
rail list a group once (`needsOf`'s `group`); a chat reply draws it where its first card was
(`ReplyView`), and a group with one card still waiting and none on its way is that card again.
It offers no words to say and registers no card for voice: a spoken yes stays one card at a time,
the line opened (lit as it opens); "Show me the next one" still walks to it. Send all waits while
a line holds the user's unsent edits, and decides at most 50 (`MOST_IN_A_PRESS`, the contract's
limit; its key says how many). Outside the window a group is one line with no yes that opens it,
and one notice rings for it (`together` in the needs summary, `main/needs.ts`).

**User-facing words.** Nothing a user reads names the server's insides: a key file or a key's name,
a server path, a stack trace, an HTTP code, the model's company. A message for the user says what
happened and what they or Esoteria can do ("Your Vault isn't available yet on your Atlas. Esoteria
is setting it up."); the server's detail goes to the log beside it (`VaultUnavailable(said,
cause=)` logs its cause; a connection's missing secret logs its key's name). `scripts/check_changes.py`
holds it (`scripts/user_facing_words.py`): a change fails when a line it adds to the desktop's
screens or the engine's API, store, connections or approvals puts one in words a user reads. A
log line, an admin's `cause=`, a comment, a docstring and a string that is only a name pass; a
quotation carries `allow-word: internals`. Tool descriptions (the model's), contracts (the
developer's) and the server's commands (the admin's) aren't checked.

**The layout.** Every card wears one frame (`components/card-frame.tsx`) and fills its parts in
one order (`docs/adr/2026-11-02-cards-take-one-layout-in-atlas-look.md`), each thing said once
(`docs/adr/2026-11-06-cards-say-each-thing-once.md`): the top line (`CardHead`: its icon and the app
or site it acts in alone, "Salesforce", "Ramp", a kind with no app of its own by the one it goes
through, "Slack", "Messages" (`NAMED` in `card-view-parts.tsx`), then its kind word; outside a chat
its about line; at the end its money tag or its state (`pillSays`), and never a time: `CardHead`
has no slot for one);
its title (`CardHeading`, what the card is about, never repeated under it); Details (`CardDetails`, folded behind a button
that says whether it is open, holding the
exact request: a tool's call line by line, a raw request's method, URL and body, an Auto Review
card's action and command); its body; a rule box (below); one grey warning line above the keys
(`Warnings`, never red): on an approval card the engine's `risk` alone (`risksOf`; by what keeps
it on the floor, `floor.kept_effect`; an Auto Review card's is the call it holds,
`held_policies._call_risk`; a Mac app card has none), never why it always asks nor an "Auto Review held it" sentence; and its
keys (`CardFoot`, below). A card holding one action is titled by the engine as a question naming the app
and the change ("Allow Atlas to update Acme pilot in HubSpot?", `plain_headings.py`
`permission_title`), with no sub; a card that goes out under the user's name (email, Slack, text,
calendar, website send) is titled by Atlas's heading, what it is about (an email's subject is its
own field, the user 2026-11-06), a purchase "item · amount"; no body line repeats the title
(a Slack card's To when the heading names the channel, a CRM card's record, a note's name, a
memo's merchant). Approval cards, routine proposals, suggestions and promises (`components/proposal-card.tsx`)
wear the frame too. Three are rows under the reply instead, by decision, their keys in the same
order: a chat's Connect card, a Secure Form with a secret field and a saved login's fill.
Tests: `tests/renderer/card-layout.test.tsx`, `card-one-place.test.tsx` (the cards that
live in one place).

**Home and chat.** A card reads the same in both places (the user, 2026-11-02: "not
pixel-identical, generally the same format"); outside a chat it adds only where it came from, its
about line, and Not now. Inside a chat no card draws an about line, the user's message being the
context (the engine sends none). A card in a chat (`place` "chat") has no Not now: the user's next
message there already cancels it (`putsOff` and `notNowOf` in `card-bars.tsx`, shared by
`CardKeys` and the Auto Review card's keys). Home and Approvals keep it on every card: an approval
card's own (`approval.decide {decision: "not_now"}`), and on the asks of Atlas's work (a question, a
did-it-go-through card, a Secure Form, a stuck card, a result) the work's (`execution.attention`,
below). Every one is the same key, `NotNowKey` (`components/not-now-key.tsx`), its title saying
when the card comes back. Three differences are kept on purpose: a chat's key card keeps Not now, which there tells
Atlas to carry on without the app (the Connect
row has none, the user 2026-11-06); a website send's Send it myself shows only in
the chat it is in, where the Screen is; and a Link purchase, which Link itself asks, has only
Cancel in either place (`WaitingInLink`). Tests: `tests/renderer/card-places.test.tsx` (each kind
in a chat and on Approvals), `card-keys.test.tsx`.

**The keys.** Right-aligned, in one order: Not now (off a chat) and the decline first, the card's
main key (Send, Answer, Done, Fix, Connect, Try again) rightmost as a Mac's
default button, and in an editor Cancel before it; "always"-type choices sit in a menu at the left
of the key row (`CardFoot menu`: a draft's Needs approval, `NeedsApprovalMenu.tsx`; a Mac app
card's "Allow lasts for this request."). The main key (`CardMainKey`) is always black, its dot the
book of the figure the card's tag shows (`bookOf`, `workBookOf` in `CategoryTag.tsx`, given to
`CardFrame book`): cobalt on Grow (`yes`), oxblood on Save (`save`), none without a figure
(`primary`); no key is ever orange or red. A held action (the engine's `HELD_ACTIONS`, generated
into `contract/generated.ts`) reads Deny · Always allow · Allow once,
or Deny · Allow when it can't be always-allowed (the engine's `yes_word`, which Compose and a
spoken yes follow too). No card has an Edit key or Dismiss (the user, 2026-11-06; `noKey` and
`yesKey` in `card-bars.tsx`): a draft reads Discard · Save draft (an email) · Send, edited in place;
a text Discard · Always allow {person} (when offered) · Send; a meeting Discard · its yes (Book,
Update…), a click on its words opening its editor; a website send Discard · Send it myself · its
yes; an action Deny · Always allow · Allow once; a send's key says Send, its title naming who it
reaches. No key repeats another: a stuck card has one Stop (it stops the work, `execution.attention`; the user, 2026-11-06), and
one question has no Skip (Dismiss lets it go), nor any main key while a pick answers it; in a chat its decline is a quiet Skip, it has
no top line, and its own words open from "Something else…"; several questions read Back · Skip ·
Next.

**The tag.** The tag (`app/approvals/CategoryTag.tsx`, the user 2026-10-23: no line of its own
under the content) shows Grow or Save only beside a figure, "● $14,000 Grow",
marked "· Estimate" for Atlas's estimate or "· You said" for the user's own. It is a label and
opens nothing (the user, 2026-10-26: how Atlas worked a figure out is internal); the user sets
their own figure by saying it ("it's worth 30k") and forgets it the same way (the developer,
2026-12-08): "forget my figure" or "use Atlas's figure" said over a draft carrying their figure
takes it off that card, whose tag reads Atlas's figure again, or Answer when Atlas has none; the
deal's Rolodex page and Home's money take the figure of the newest waiting card still carrying one
the user gave for that deal, or Atlas's once none does; said over a card with no figure of theirs, the window says
"No figure of yours on this card." (over a payment, "A payment has no worth to set.") and nothing
reaches the engine. Only words naming the figure forget it: "forget it" or "never mind" never do. Receipts and routines still show `WorthLine` and
`FinancialLine` with their How?. With no figure the tag is Answer, grey and never a key, a question
card's and a "Did this go through?" card's on Needs you and Home included (their money research
starts once the work's card shows, as any Atlas card's). Grow cobalt, Save oxblood, Answer the grey
`--color-answer`. An approval card in a chat (`place` "chat") carries no tag, nor does a question or
a check asked in a chat (`WorkCategoryTag` with no work behind it). The tag shows while the card
waits; once the user has done their part the state pill stands in its place.

**The state pill.** Once the user has done their part, the pill at the right of the top line says
how the card stands (`CardStatePill`, `components/card-state.tsx`), each state with its icon and its
word, never colour alone: working, grey with a clock ("Sending…", "Booking…", "Checking…",
"Retrying in 12 s"; "Working…" while the engine says what it does instead); done, green
(`--color-done`) with a tick ("Sent", "Booked", "Added rule", "Allowed once"); failed or paused, dark
red (`--color-warn`) with an alert ("Didn't send", "Didn't book", "Couldn't confirm", "Paused");
closed without going, grey ("Dismissed", "Denied", "Expired"); handed back, grey with the hand of
the Screen's Hand back ("Handed back": a card the user took to send themselves, which nothing
confirms went, so it wears neither a tick nor an x). Done and failed say the worth after
a dot off a chat ("Sent · $14,000 Grow", "Didn't send · Answer", `pillWorth`). Why it failed (or
what Atlas waits out, or what a provider said of a send it took) is one line under the heading in
the pill's colour (`CardWhy`), a reason too long for a line its first sentence there and the rest
under Details. When that line is the engine's own sentence for a failed kind (`stopped_on`: "This
text didn't go, and nothing was sent."), the reason the send came back with (`problem`) is a line
under it in the second ink, the words the user acts on, with the same rule for a long one; a card
opened under its settled line leaves it to the line's detail, so it is said once. A chat card
carries no worth, so while it waits it shows no pill. No card keeps a status box under its keys; `CardProblem` stays only for the line a refused key press answers with.
Tests: `tests/renderer/card-state.test.tsx`.

**The rule box.** `CardRuleBox`: "Adding to your Allow rules" with the sentence Always allow saves
on an Auto Review card (or Allow these recipients on a draft), which once the card settles shows
only if its Always allow added the rule, as "Added to your Allow rules"; or, on any card the user's own Ask
first rule paused (`paused_by_rule`), "Paused by your Ask first rule" with that rule and, while it
waits, Edit rule, which opens Settings → Auto-review with the rule open to edit, focused and
brought into view however long the list (`PausedByRule` in `AutoReviewCard.tsx`, the navigation's
`id` the rule's words, which `AutoReview.tsx` finds among the Ask first rules). A paused card's
decline reads Not now and sends `dismiss`, as a spoken "not now" does there (`notNowDismisses`,
`card-voice.ts`), settling as Denied or Dismissed as a Deny would; it has no Not now that sets it
aside beside it, no Always allow and no draft menu.

**Settled lines.** Settled in a chat, a card shrinks to its settled line (`CardFrame
settled`): its icon and source ("Linear", "Email", "Question", a Secure Form's site), an outcome
pill (the state pill, below: green with a tick when it went, dark red with an alert when it failed,
grey when denied or put aside), a short detail on one
line, cut short with its whole words on hover however narrow the chat, its
follow-up keys on the line (`SettledLine keys`: Open in {link_app}), and a toggle ("Show the card",
the whole line clicks too) that opens the whole card read-only under it, What you changed and Open
in {link_app} inside, never a raw receipt id. An approval card's pill and detail are `settledOutcome`'s (`CardActionState.tsx`), the engine's words in its `outcome`:
Allowed once (Always allow offered), Allowed, Always allowed with what that Always allow kept (an Auto
Review card's "Added to your Allow rules"; a card the user's permission level held "Set to Always
allow in Connectors", as it adds no rule; `KindPolicy.always_kept`), a launch
(Instantly, an app's sequence) Launched or Didn't launch, as the model hears the app took it, Denied ·
Atlas won't do this, Expired · no answer in 30 minutes…, Cancelled by your new message, Sent · its
recipients (or the provider that accepted it, delivery not yet verified), then what became of the
rule its Send carried ("Added to your Allow rules", `ruleAfterSend`), Saved (to Drafts), what
its yes did, the yes the user pressed gone through as the engine names it (Sent for any message,
a Slack channel's too, a website's own button: Removed connection, Added rule, Booked, Updated,
Bought: `outcome.yes.went`), Dismissed, Withdrawn, a held action's Failed or
its yes not gone through (Didn't send, Didn't book, `outcome.yes.not_went`) with the engine's
reason (and "Not added to your Allow rules, as it didn't send"). It stays whole while it waits, is
set aside, goes, is checked on or can't be told, while a
paid quote's work runs or its mailboxes get ready, and while it is stuck with Try again. A helper's
question the user dismissed reads Question · Dismissed, one the user answered Question · Your
answer · and the answer (Task controls, `docs/guides/desktop/approvals.md`); a Take over ask reads Done, Skipped or Closed
(`CloudComputerCard.tsx`); a Secure Form that ended reads Filled,
Submitted, Dismissed or No longer needed, its detail the form's reason and how a login was kept;
a saved login's ask for a new website reads Not allowed or No longer needed · Your {title} login.
Approvals and Home never show the line: a decided card leaves them. An Auto Review card that
expired in a chat with a rule (the engine's `allow_next_time` "offered") has Always allow next time
on its line (`AllowNextTime`, `AutoReviewCard.tsx`): a click alone sends `approval.decide
{decision: "always_allow_next_time"}`, which saves the rule, runs nothing and wakes no one; the key
then reads Saved to your Allow rules, disabled with a check, and an open Settings reads the rules
again (`api/auto-review.ts`); a failed save says "Couldn't save. Try again." beside the key, still
pressable. Tests: `tests/renderer/settled-line.test.tsx` (`openSettled` in `open-session.tsx` opens
one), `allow-next-time.test.tsx`.

The work behind Atlas cards (`ExecutionCard`, `api/executions.ts`) makes its own cards side by
side, none holding another: a stuck card (`cards/StuckCard.tsx`: its kind never "Stuck" but what the user does,
Reconnect for an app they have a connection to or whose connection raised it, Connect for one never
connected, else no kind word, a sign-in, a check-in and a held budget too; Paused in its dark-red
pill with its worth after a dot, Atlas's reason one line under its heading (the rest under Details)
before what happened, its one fix (always the engine's, or
Continue on a task's own pause), Not now and Dismiss, which stops the work first, so no Stop;
Connect opens that connector's own drawer on Connectors and the card leaves once the engine finds
it connected and carries the work on; Take over hands the user the card's own cloud computer
(`createScreen(…, { carriesOn: true })`, started and stopped with the card) and every Hand back on
it sends `continue_session`; Try again, Stop and a check-in's Continue are `task.continue` /
`task.stop` on the card's own work, or on the task that checks in), a question card or a
did-it-go-through card (with Not now, setting the work aside) for what one of its
tasks or helpers waits on (`cards/WorkAsks.tsx`), and a result card (the card list reads each card's
newest exchange, `execution.list` with `discussion: "newest"`; an opened result card with
`discussion_left_out` reads the rest with `execution.get`, `useDiscussion`, saying "Reading N
earlier messages…" meanwhile and keeping every message it already showed while a newer read
comes; both reads, and Routines', ask with `engine.requestNewer`: an engine from before the param
refuses it (INVALID_PARAMS) and is asked the old way for the rest of that connection;
`cards/ResultCard.tsx`: its
heading, what happened, its Your move line (`CardYourMove`, none when Atlas suggests no next
step), the files its words link as file cards opening on What Atlas did, what it rests on under
Why, then, on Atlas's own work only (`own_work`), Stop bringing these behind More, and Not now,
Dismiss and Ask Atlas, its main key, on the right). Stop bringing these is behind More on every card
of Atlas's own work: a result or Finding, a question, a stuck card, and an approval or draft card
its work proposed (`useStopBringingMore`, through the work's `execution_id`). After Dismiss (a
question's or stuck card's Stop, a draft's Discard, an action's Deny, a stuck approval card's
Dismiss, a card group's Dismiss all or one of its cards) on such a card where Needs you or Home drew
it, or a Finding a notice opened on Needs you, its place asks why for 8 seconds (one card of a
group asks beside the group, which stays; Dismiss all asks once for all its cards), held while the pointer is on it
(`app/cards/DismissReasons.tsx`, `store/dismiss-reasons.ts`): group `Why did you dismiss
“<heading>”?` with `Not useful`, `Already handled`, `Wrong time`, `Stop bringing these`, each sent
once under its request key (`trail.dismiss_reason`), then a thanks line for 1.5 s; Escape ends it,
and pressing nothing leaves the Dismiss as it was. The card is kept where it was drawn
(`useNeeds().shown`, `foundToday`'s `leaving`) while every count reads `items` and leaves it out;
a heading over nothing but the row prints no number, since the row is a passing question, not a
card. A late answer thanks only the row it was given for.
A chat's cards never ask: only Needs you and Home put a card in a `ReasonPlace`. Its approval cards are the approval store's. A
finished brief has no result card (`resultWords`): it is a document, under Home's "Today's output" and
in Documents, whose reader opens its meeting; only a stuck brief is a card. The about line is the routine ("From your
Weekly prospects routine"), the app item ("On ENG-412 · API key for staging · Open", opening it in
its app), or Atlas's own work by what started it; inside a chat no card draws one. No card says a
status: once the user acts it leaves. Raw wait codes never reach a card (`lib/wait-words.ts`).

## Proactive productivity

Current behaviour: `docs/specs/2026-10-15-atlas-event-workflows.md` and
`docs/specs/2026-10-15-proactive-coverage-and-acceptance.md`. The renderer shows proactive work
only as Atlas cards (above).
Open items has no page, list or card in the app: it is the engine's private document. A card's
Grow/Save/Answer is its financial category, independent of a known figure; both Home lines
read the canonical `financial.summary`. Monitoring (`connectors/SourceMonitoring.tsx`) comes from `source.list` and is
shown apart from sign-in: connected or online never reads as monitored.

For a card Task's current question, the file picker uploads through `message_file.start` with
`task_id` and `question_id`; Send passes the finished `file_ids` to `task.answer`. Cards of
Atlas's own work never show private checkpoints, steps, checklists or helper-agent
instruction/result text. Monitoring in connection management reflects product health separately
from sign-in.

Prepared-card financial research supplies the canonical category, conditional figure and Home
aggregates, superseding the earlier qualitative-only category model. Not now sets the card aside until the user's next morning (the engine works out when) and
Dismiss removes it for good, both through the typed attention API (`execution.attention`); there is
no Not interested. These controls never approve an action or close a pending obligation; a refusal
shows the engine's
reason on the card, which stays as it was, and remains retryable. An approval card's decision,
pressed or spoken, goes at once with no Undo (`store/voice.ts` `undoFor`), and so does a website
card's "Send it myself"; a suggestion's Add routine and a yes on a card Atlas proposed wait out a
5-second Undo.

Not now sets a result card aside, never the approval card its work prepared: that keeps waiting on
its own on Home and Approvals. `store/displayed-executions.ts` tracks the work whose cards are on
screen (an Atlas card, or an approval card its work prepared); notification claims send those
only while the main window has focus, so a result shown only as a line on Home doesn't
acknowledge its notice. The singular notification-view field remains for compatibility. Each
stuck card whose fix is Take over owns its Screen store and disposes its subscriptions when
closed; cards never share another card's protected sign-in controls. Taking control alone never
resumes a waiting task.

## Financial card and Home presentation

Canonical `FinancialView` takes precedence over legacy deal Worth and estimates. Eligible cards
show one conditional figure (with natural cadence when recurring); financial explanations,
sources, uncertainty and user corrections live in How. Pre/post/morning brief cards, file cards
and Home meeting rows show no monetary amount. Home renders both In play and Realized this month
Grow/Save rows, even when zero. `api/financial.ts` reads `financial.summary`, listens for
`financial.changed` and reconnect, and refreshes on focus and periodically across month rollover;
the window reads it again on any card's `approval.update` too (`api/page-changes.ts`).
What makes it up opens the canonical financial breakdown on What Atlas did. The nonfinancial
answer count remains independent. Legacy types remain for compatibility, not a second source
for the new financial totals.
