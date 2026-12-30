# Approvals and task controls

Approvals, a chat's task progress and controls, review cards, a card's financial lines, cards Atlas proposes in a chat, card decisions and receipts, purchases approved with a passkey, campaigns in the Task panel and task to-do lists. Moved from `desktop/AGENTS.md`.

The approvals store follows `pages.changed` naming `approvals` by rereading the canonical list.
Repeated notices during one read require one later read. Primary approval events retain action
state by revision; a sending card's retry overlay survives canonical reads at the same revision.
Peer row words come from the list, without numbered events for every peer.

Current task/approval/computer behavior is defined by `docs/specs/2026-10-10-atlas-task-runtime.md`. The controlling action policy is
`docs/specs/2026-10-15-requested-work-autonomy.md`. Supported requested reversible edits execute
within scope and show their verified tool result, without a pending approval card. Outbound
communication, sharing and campaign sends use their action-specific chat cards; protected
effects and explicit review requests retain their applicable card or refusal. Unknown generic
effects remain conservative. Internal requested-action receipts are hidden from approval lists
and history. Protected login requires explicit
Take over and Hand back. Durable tasks and general subagents operate independently of a Device.
Routine configuration and execution delivery also follow
`docs/specs/2026-10-11-routine-chat-and-results.md`, except that routines save with no yes
(`docs/adr/2026-10-29-routines-save-without-a-yes.md`).
What a routine or Atlas's own work brings the user arrives as Atlas cards, one thing each (see
`docs/guides/desktop/atlas-cards.md`).

A card that spends money or credits (its `charge`: shop, amount, payment method, shown with its
yes and Cancel) is approved with this computer's passkey (`store/card-passkeys.ts`): the
engine's `NEEDS_A_PASSKEY` refusal has the window sign a `passkey.begin` challenge through
`window.atlas.passkey` (main/passkey.ts, the helper's `passkey-sign`; Touch ID's prompt is
worded by main from the challenge itself, and main signs nothing that isn't a purchase challenge
for this computer) and send the yes again with the signature; a computer with none offers "No
passkeys yet. Add one to approve purchases from this computer." (`card-charge.tsx`), registers
one and approves again. Cancelling Touch ID pays nothing. Windows and the website can't approve
one yet. A charge the engine says would be refused (`refused`: a website's Pay whose button and
page name no one amount) shows its shop and that sentence, and its card has no main key, only
its ways out (Not now, Discard); a website button that cancels (`cancels`, "Cancel
subscription") shows its shop alone, no amount, page total or way to pay, and its yes, named by
the button, still takes the passkey (`card-charge.tsx`, `card-bars.tsx`).

## Task controls and historical cards

The rail includes Approvals while cards wait. A chat follows its job in `ChatTaskProgress.tsx`,
inside Atlas's last reply: its standing line under what it said (`ChatTaskPlan`: never the plan's
checklist, which stays Atlas's own; the cloud computer's hand-over card under it),
and under its words, above its
keys, what needs the user (`ChatTaskCards`) with its questions (`AtlasAsks.tsx`, the question card
`cards/QuestionCard.tsx`: each question by its
`answer_kind`, options for a `choice`, lettered A, B, C… with "Something else…" after them, which
opens the user's own words; the user's own words alone for `text`; and for `file` a paperclip
leading the answer box (`cards/answer-box.tsx`, the pen's place on every other question) whose
files show above that box and go on the chat answer as its message's, as an Atlas card's `file`
question takes them, `cards/QuestionFiles.tsx`. A click on a single-choice option, or its letter
key, answers at once, with no key to press after (`question-steps.ts` `useSteps`); the user's own
words go with Answer, a multi-select question's picks with Done, which does nothing with none
picked (it is not a dismissal). Several questions step with Back · Skip · Next, "2 of 3" at the
left of the keys and Done on the last, which shows the first one left open, else sends them all
in one answer. A letter key works while focus is in the card or once it was pressed, but
never in a field the user types in (the chat's box, the card's own answer) or inside another card
(`letterKey`). The main key is never a message card's Send. No other question offers files, and no
question card names the voice key: its options are heard all the same; while it is the one
question waiting and no other card is lit, it wears the dot light. Answered in a chat, by click,
key or voice, it stays in the reply that asked as its settled line, "Question · Your answer ·
Enterprise renewals" (each question's answer joined by " · ", picks by ", ", a skip as Skipped),
which opens to the questions with the options picked, read-only (`AnsweredQuestionCard`).
The engine keeps it (`task.answered`, read again on reconnect and after each answer, with the
answer to each question sent as `task.answer`'s `answers`), so it survives a reload;
`SettledAsks` puts it in the reply whose step asked it, else the newest reply (a helper's
question). A question dismissed in this window stays where it sat, kept for this window only;
`tests/renderer/atlas-asks.test.tsx`,
`question-card.test.tsx`, `settled-line.test.tsx`) and routine card: one
status line with no keys of its own, the plan as a checklist, each campaign in one line (with Stop
sending, or Stop campaign, while it runs: Escape never stops a campaign), a pause Atlas made itself
(a Check-in, its step or spending limit, getting stuck) as a card with Dismiss and Keep going or
Try again (`task.stop` / `task.continue`; writing in the chat carries most pauses on too), a helper
job's sign-in as the cloud computer's ask card (`SignInCard`, in `docs/guides/desktop/screen.md`: Take over shows
that job's computer in this chat's pane, Skip and I'm done answer it without opening it; each one
sits under the reply holding the Task call that started its helper, whatever turn came later,
read across every turn with `task.list`'s `hand_overs` and its `started_by`: `HandOverCards.tsx`,
`tests/renderer/hand-over-cards.test.tsx`), and a step Atlas couldn't confirm as a yes/no question
(`task.resolve`, `cards/DidItGoThrough.tsx`, the one "did this go through?" card: its options
"Yes, it went through" and "No, it didn't", lettered as a question card's, then Answer with what
the user saw). Helper jobs,
engine wait words and recorded steps never show there (a campaign whose job waits for its Atlas
mailboxes, wait reason `mailboxes`, says "Waiting for the Atlas mailboxes to get ready"), a job
Forget everything holds back says its `held_line` once (unless the newest reply already ends on
it), with no orb or dots, Stop still stopping it, and a
plain finished answer shows nothing. Stopping is Escape or the composer's square, never a key on
the line (live 2026-10-22); a pause's card never shows from a read gone stale while Atlas works
again, and a job the user stopped or one that failed offers no carry-on key (the user says in the
chat whether to go on). The meeting and routine pages keep `DurableTaskPanel`: the engine's
recorded task state for progress, Stop, continuation, cost tracking, child questions and uncertain
outcome reconciliation, asking its questions with the same question and did-it-go-through cards
(`cards/WorkAsks.tsx` `TaskQuestionCard`); stuck work (waits
`connect` and `try-again`) says what it needs in words and its Continue reads Try again. Both read only the
session's latest task and its subagents (`use-tasks.ts`), every second while it is live, else every
15 s. Said over the window, one question's options are say phrases
(`app/session/held-answer.tsx` `optionsToSay`, heard with no hint on the card: the ask box teaches the key): each waits out one 5-second
Undo, "Telling Atlas “Current”", then answers as a press does (in a chat a pick answers at once;
an Atlas card's question holds a pick for the click's Undo too) and shows "You said “Current”, 2:05 pm" in
its place. Held answers belong to the window's `store/question-answers.ts`, keyed by engine,
task and exact question ID with frozen words/file IDs. Leaving a route hands the existing Undo
timer to `store/voice.ts`; showing that question again takes it back. After the deadline all
held answers use `task.answer`, whose exact question fence prevents a stale answer from becoming
new chat direction. Acceptance invalidates the exact task’s questions and the durable-task
queries for its session or cached family, so a new question/wait appears even when the engine’s
clock is unchanged; only the original current chat reloads. Undo, a fresh
send/edit/regenerate in that session, or a disconnected engine cancels pending ownership;
connection recovery never replays it into a later signed-in profile. Immediate chat option
presses retain the ordinary message path. Outside a chat a pick waits out the click's Undo too
(`QuestionCard` `holdPress`), and with several questions the last one's pick sends them all. In
the chat, while one task alone waits on one question, any other words said are the
user's own answer, held the same way (the `question` conversation target, before the open chat), and
go through `task.answer` with `by: "spoken"`, as every said answer does, so the engine never
takes them as typed; while the answer is held or said back the question takes no more
words, and they go to the chat. Several questions' options, said, set their choice as a click
does, an option two questions both offer being no phrase, and other words go to the chat; once
each has a choice, "Done" said (or "Answer" or "Send", its words before) sends the answers at
once, as its click does, marked spoken; no hint names them. A
meeting's or a routine's question takes no other words: there the page's ask or a new chat does.
Chat never displays internal model, tool or computer costs, including developer builds; a plain
completed reply has no diagnostics box. This telemetry is separate from a customer Sales quote
for Stackless work, which is accepted before paid fulfillment begins. `TaskCosts` shows internal
model, paid-tool and computer estimates separately in meeting/routine task diagnostics,
in developer mode only (`main/developer.ts`: a development build
or the `developer` file `scripts/desktop-developer-mode on` writes into the app's user data). System notifications and the Dock badge follow Needs you's Now group. The window publishes
its list to main (`app/needs/NeedsOutside.tsx`, `main/needs.ts`). Questions and unblocks ring;
approval cards ring only while their work waits on them. Placement waits up to eight seconds
through unrelated updates, and foreground suppression is rechecked before posting. Otherwise
an in-window toast names the card and opens it in Needs you or its chat. Outside-window Send
and Not now retain the displayed content revision; a stale or click-only card requires review
in Atlas. See `docs/specs/2026-10-31-needs-you.md`.

Review cards show exact external sends and changes, with the yes word the engine names on each
(`ApprovalCard.yes_word`: Send, Book, Update, Cancel meeting, Accept, Add to note, Spend credits,
Launch, Buy, Save memo, Comment, Create issue, Run) on the lit hint and the
countdown ("Booking in 5 s", the yes under way as the card's `outcome.yes` says it), and on the key and the editor's own yes unless the engine names a
`yes_key` there (`card-bars.tsx` `yesKey`: a message's key says who it reaches, "Send to Sam";
the email editor's yes says the plain yes word while its To, Cc or Bcc differ from the card's, so
it never names people it no longer sends to), and Dismiss. Existing
editable cards apply edits and execute only the edited payload once; a tool's write
(`tool.action`) shows the lines its tool declares, drawn by the engine from the exact call
(`tool_action`, `card-parts.tsx` `ToolActionShown`, before → after where it changes something),
its kind line naming the app (Linear, Notion, Attio); a raw Google or Microsoft request folds its
exact call under Details. Background work waits for the card
decision rather than offering Continue around it; a chat or Compose turn that answered ends with
its cards still waiting, so the chat stays free and a yes runs the card without Atlas working
again (the next message tells Atlas how it went, preserving cards still waiting), while its
chat still reads Needs you. Unknown effects remain on the recorded reconciliation flow.
A decided card says how it stands in the pill at the right of its top line (`useCardState`,
`CardActionState.tsx`; "The state pill" in `docs/guides/desktop/atlas-cards.md`; a provider's raw id for what went
never shows, only its link) while it goes, while Atlas checks on it or can't tell whether it went;
once settled in a chat it shrinks to its settled line, whose pill and detail are
`settledOutcome`'s. Both draw the outcome the engine decided (`ApprovalCard.outcome`,
`approvals/card-outcome.ts`: its state, words, yes forms and reason) and read nothing out of
`problem`; the app's own are only the tones (`LOOK`) and a rate limit's countdown to the reason's
`retry_at`. A card from an engine older than `outcome` (desktop and server release separately,
and nothing holds a new app back from an older server) is worked out as before, from its status
and the engine's words (`older-engine-outcome.ts`, to go once no supported server lacks it). No
card keeps a status box under its keys. Needs you keeps actions in progress
and receipts for ten minutes under Action updates (`ActionUpdates recentOnly`), each one receipt
line: icon, heading and app, Open in its app once it went, its state pill and the time; failures
still needing a decision remain full cards.
The waiting count excludes receipts. `api/needs.ts` owns the shared waiting list and count for
Home, Needs you, the rail and the command palette. Approval cards and work-owned asks appear
once, grouped Now, Today and Whenever (`Need.stops` marks what Atlas's work waits on, the only
things any place says Atlas is stopped on; the rest of Now is only urgent); a chat's cards,
questions and waits never do: chat is the reactive part, and what it waits on is in the chat and bold in the rail (the user, 2026-11-06), with one item open at a time
(`app/needs/NeedsList.tsx`). Within a group, what holds Atlas up goes first, then the cards that end by noon
tomorrow (a card's own `ends`, never a question's; the clock is the day's start, so nothing moves while the user works),
then the most money (another currency by about what it is worth, `roughDollars`), the soonest end and
the newest (`needsOf`; why, `evals/needs-you`). A question of
Atlas's own work may suggest one answer (`suggestionOf`, from the option's `primary` style and its
description): the card marks it Suggested with the fact under it, and its tile says both and offers it
as its key, held for the Undo as a pick on the card is (`app/needs/asked-row.ts`). A row's own Send is the
card's: the version shown, after the same Undo, drawn on the row, and none while the user has edits of
their own on it. The toolbar's Send key opens a window
of the everyday drafts, who each reaches and a tick to leave it out (`app/needs/SendDrafts.tsx`); each is then sent as its own tile's Send is. A group has one press at a time, owned by the window
(`store/group-press.ts`): its card, or on Needs you the note that takes its place, shows and undoes the one countdown, leaving the page
doesn't stop it, and when it runs out the cards are read again, so what goes is what the user saw or
nothing, with why in a toast. What waits is said one way everywhere, `waitingWords` in `api/needs.ts`:
"5 blocked · 27 to approve". What was handled today is counted by one rule, `wasHandled` in
`api/today-activity.ts`, on Home and on the Done tab (`app/needs/DoneTray.tsx`, by day). See `docs/specs/2026-10-31-needs-you.md`.

**Needs you is a tray** (`app/needs/tray-motion.ts`, one `Tray` for the lane, its look in
`needs-tray.css`). The open card is three tiles wide and as tall as its words, a row at least and 600 px at
most, then it scrolls inside itself with its keys at its foot; where it needs part of another row, the
tiles in that row are shorter. Each thing keeps its row while it stands there: what goes closes its
own row sideways, and only the last tile of a longer row moves over, so every column fills from the
top. Things move by one FLIP: `settle` runs after each draw, places the lane so the pressed tile, or
the open card's place, stays where the eye is, and slides the rest. An arrow moves nothing by
animation. Its rules:

- **A flick presses a key.** Up presses the thing's yes, down its Not now (`data-flick` on a tile's
  keys, the open card's own keys), so edits, Undo and what only a click approves hold as they do for
  a press. A yes is offered only for `everyday` needs. A send flicked away waits out its Undo in the place it
  left (`flown.ts`), counted there, as no card shows it.
- **The next in line opens** as the open card goes, lit as an arrival, and takes the keyboard. For
  400 ms after that a press on it does nothing: it was meant for the card before.
- **A tile's keys come to a hand that moves**, never under one that is still or already where they
  would stand.
- **Left and right** go through the queue from rest or from the open card; on a tile the arrows go to the
  one that side of it. A letter answers only once the card has focus or was
  pressed; from rest, typing opens the ask box as on every page.
- **An answered question** leaves once its task is read again and waits on nothing; work listed
  while its task has moved on says so in its place (`AskedNothing`), never an empty card.
- Its icon is `needIcon`, the same in every list and on the card (`cards/stuck-icon.ts`).

Card financial presentation reads `financial` from the engine's prepared-card research. Category
is independent from known amount: Grow adds money, Save preserves money and Answer has no
supported attributable mechanism. `FinancialLine` shows one conditional amount in its own
currency and cadence, with sources, arithmetic, assumptions and uncertainty behind How. User
figures override the conditional benefit, never realization; clearing restores latest research.
Legacy `WorthLine` remains for compatibility records that have no financial projection.

Home shows the money realized this month from `financial.summary` (`FinancialLines` in
`app/home/HomeScreen.tsx`, `moneyLine` in `api/financial.ts`): each book's dot, its figure in ink and
earned or saved, a book with nothing left out, and no line when none was realized. A book opens
Activity on it, whose earned, saved and answers doors say the same money (a money door with nothing in it isn't shown); earned or saved pressed lists, in place of the rows, the benefits
behind its figure (`financial.summary`'s outcomes, `benefitsBehind`), each a `FinancialLine`, so
they add up to it. A row's $0 figure isn't shown. Routine worth uses unresolved finite
benefits from these records. Meeting, pre/postmeeting, morning-view and file surfaces carry no
dollar figure. `worth.tally` supplies the independent nonfinancial answer count and legacy
compatibility only.

A card Atlas proposes is a part of its reply (`store/chat-transcript.ts`, `kind: "approval"`),
after the step that proposed it, from `approval.request` live or `session.history` stored;
`approval.update` changes it wherever it sits. `app/approvals/ApprovalCardView.tsx` draws it in the
card layout (`docs/guides/desktop/atlas-cards.md`; its top line, title, request and caption from
`card-view-parts.tsx`), its about line its own outside a chat (else the work's that
prepared it), then "In" the account only when the engine names one (`acts_from`; an email's is its
From line); a kind's own warnings sit in its body (`card-parts.tsx` `Warnings`). Its face (`card-faces.tsx` `faceOf`) is
chosen by its kind, a switch tsc checks covers every kind, never by which body field is set, and
any set of kinds the app needs is read from the engine's facts about each kind (`KIND_FACTS` in the
generated contract, from `atlas.card_kinds`; `shared/card-kind-facts.ts` `kindsWhere`), never written
by hand. A yes or no goes at once, with no Undo
(`store/voice.ts` `undoFor` is 0 for an approval card); a verb that lands as its card leaves the
screen is finished through the window's decide (`finishOffScreen`, `setDecideOffScreen`), which
decides only an approval card; a proposal or suggestion whose card left mid-Undo (a routine
suggestion's Add, a meeting promise's Do it) is carried out by its own `onVerb`. An email, a
Slack message or a text is edited in place while it waits (`in-place.tsx`): its fields are inputs (an email's To, Cc, Bcc
when it has one, Subject unless it is a reply, and Body: the words as they will arrive, drawn by
`email-words.tsx` and named Body (`InPlacePreview`), until a click or Enter turns them into text
to edit, which leaving shows as they will arrive again with the changes kept, the signature under
it; a press that takes the focus away, on Send or below, shrinks them only once it lets go
(`useLeaveAfterPress`), so nothing moves under the click; a Slack
message's or a text's words alone, where it goes read-only), with no Edit key and no editor of
its own; each reports what the card's keys would send (`useReport`), so Send and an email's Save
to Drafts carry the fields changed, and ⌘/Ctrl+Enter in any field presses Send. A field the
newest revision changed is tinted and described "Changed in this revision" (a meeting's guests and
a card's files among them, named Guests, Attached and Files in that line).

A card follows a newer revision with no question, even over the user's unsent edits. What a card
keeps of those is the fields they changed, what the card had in them, and the files they took
off, each file by its source, name, size and place among files alike (`store/card-drafts.tsx`,
`card-files.tsx` `fileKeys`). Over the newer revision, the fields they changed keep their words
and every other field shows the newer revision's; the editor stays open with its focus, and Send
carries only their changed fields against the newer revision. A meeting's start and end count as
one field: a change to either keeps both. The draft is saved on the newer revision at once, so a
restart or a second window reads the same. A line says what was kept ("Atlas updated this draft.
Your changes to the subject are kept."), adds "It changed the body too; your words win." where
Atlas changed a field they had changed (after a restart too), and names a changed field the newer
revision no longer has ("It no longer has the close date, so your changes there are gone."); it
shows only when they had changed something (`useDraftFields`' `onKeptOver`, `card-revision.tsx`
`KeptYours`). A draft an earlier build saved, which held every field, is kept on its own revision
as the fields that differ from the card. On any other revision nobody can tell which fields the
user changed, so it isn't applied and doesn't hold a group's Send all: while the card waits, its
words show read-only under "Your unsent edits", "From before Atlas updated this draft; they
weren't applied.", and they go when the card is decided (`EarlierUnsentDraft`). Any other card's
editor (a meeting, a
note, a CRM change, a website's fields, a cost card's count) opens with Edit or a click on its
words and keeps Cancel and its own yes. A yes carries the edits (`press(..., edits)`), the fields
staying until the card goes, so a refusal keeps what the user typed; a spoken yes while they
edit, or while Atlas rewrites the card, waits. While the user has edits in a waiting card (a
changed field, its editor open, or files taken off), `app/approvals/editing-hold.ts` holds it as
theirs (`approval.editing`, one id per open editor, said again
`RENEWALS_PER_HOLD` (3) times within the engine's `held_for_seconds`, so the engine's figure sets
the pace, again 5 s after a failure, and let go when the editor closes or every change is taken
back), so a newer reply Atlas drafts on its thread never replaces what they are typing. It shows what
would go out or change exactly, by kind (`EmailCard.tsx`: the email as it will arrive, its marks
drawn by `email-words.tsx` and the user's signature under it (then a campaign's footer as "Every email ends with"), its card files as chips
(`card-files.tsx`, shared with the Slack and text cards, each given its typed draft beside the card
by `faceOf`: each with its size, or where it comes from: your
files, an email, the cloud computer, this chat, Atlas, Slack; a picture opening large in the
picture viewer wherever the card is, and another file the pane can show opening beside the card's
chat, both through `card-file:` ids, read by place and name (`api/card-file-sources.ts`:
`approval.card_file`, and for what the pane can't draw from bytes `approval.card_file_text`,
`_sheets`, and `_picture` for a HEIC, HEIF or TIFF, downloaded as it would be sent; it and
`api/sent-file-sources.ts` each give `withEngineFiles` in `api/engine-reads.ts` their pane ids and
engine requests); while the card waits and nothing of it is under way, ✕ takes one off this send:
`useCardVoice` keeps the positions taken off, so they hold while the user edits, the card stops
showing them, and a pressed yes adds `files` with the positions still shown (`filesNow`), nothing
when none came off; a spoken yes meanwhile waits for a press, as while the user has edits in it;
a decided card shows the files it went with and no ✕;
its What you changed names the files as Atlas attached them), and
for a reply `email-thread.tsx`: who it answers, and in the card that email or the whole thread,
each message run sealed with no scripts (`sandbox="allow-popups"`, so its links reach the
browser), its pictures from the web only on ask, and the user's unsent draft (`draft`) named
"Your unsent draft", never "You"; `CalendarCard.tsx`, times on the clock of
the card's `zone` (the user's when proposed; this computer's on an older card) with that zone
named ("9:15 am to 9:45 am EST"), the `other_zone`'s beside them when the card has one
("(6:15 am to 6:45 am PST)"), and its editor's fields named with this computer's zone; `TextCard.tsx`: to whom (a group with its people), the text it replies to, the Mac
it goes from, the files it carries (the same chips, opening and coming off with ✕), the words,
edited in place, and that the words and each file arrive as separate bubbles; a text keeps
words or a file, so the last file of one without words has no ✕ and its Send takes empty words
only while a file still goes (`TextInPlace`'s `ready`); its keys are Dismiss, Always allow and the
person ("Always allow Sam Ortiz", only when the engine offers `always_allow`: a click that adds
them to the allowed recipients once the text went, the settled line then saying "Added to your
allowed recipients", `ruleAfterSend`) and Send;
`NoteCard.tsx`: the note others can see, its folder and account, the Mac that adds
to it and the words, which Edit changes; `CostCard.tsx`: the app and what it does, the list,
how many, the estimate and the balance ("unknown" when the app wouldn't say), how many people the
user left out were dropped from the list first, with the engine's warnings, and once done what came back and the balance now; its Edit is how many only, its yes
held back past the list's most or a known balance; a cost card that runs an app's action
(`app_action`, `AppActionShown`) shows the app and the action, what it runs on (each argument),
the estimate ("up to 1 credit", "0.5 credits", "unknown") and the balance, with the warnings, and
once done what the app answered ("What came back") and the balance now, with no Edit; `RuleCard.tsx`: an
"Add rule?" card (`rule.change`, its `rule`): the list (before → after when an update moves it),
the rule as it stands on an update ("Now"), the exact sentence (struck through on a remove), "Nothing
is saved until you press it." while it waits and where the rule now is once it went, with no Edit;
`NeedsApprovalMenu.tsx`: on an email or Slack draft card
(`draft_mode`) no Ask first rule paused, an approval menu at the left of its keys, its
trigger reading the choice ("Needs approval ▾"), its choices ticked: Allow these recipients (only
while the engine offers `draft_rule` and it isn't saved), Needs approval (the default), Send
without a draft (`approval.drafts_off` through `api/draft-mode.ts`; the trigger then reads it and
Needs approval can't be chosen back here, only in Settings), then Manage rules, which opens
Settings → Auto-review. Allow these recipients saves nothing when chosen: a rule box says
"Adding to your Allow rules" with the sentence it will save, the engine's own wording for the
recipients typed on the card (`useRecipientsRule`, `approval.send_rule`; the card's `draft_rule`
while none were changed; typed recipients it can't allow show no box and carry nothing: the
trigger falls back to Needs approval and a line beside it gives the engine's why, "Can't allow
these recipients: more than 10 people.", `why_not`), and the
Send pressed then
carries it (`press(..., allowRecipients)`, `approval.decide {allow_recipients: true}`); the engine
adds it once the send went and says what became of it (`draft_rule_outcome`), which the card says
under its outcome and its settled line after the recipients (`ruleAfterSend`: "Added to your Allow
rules", "Not added to your Allow rules, as it didn't send", "Not added: your Allow rules are
full"), an open Settings reading the rules again (`api/auto-review.ts`). A spoken Send never
carries it (tests: `tests/renderer/draft-mode.test.tsx`; in place: `email-card.test.tsx`,
`slack-card.test.tsx`, `text-card.test.tsx`);
`LaunchCard.tsx`: a launch card, the
campaign to launch (or the people to add to one that is sending, getting its emails at once, and
who was left out), the workspace, how many people, the sending accounts, who every email is copied
and blind copied to, when it sends (with the days it starts and ends), the daily limit and
stop-on-reply, its emails in order with every version of each ("Version A", "Version B") and the
days waited between, a launch's warning that its yes sends nothing while someone the user left out
is in it, and once done what Instantly says; its yes (Launch) and Dismiss only; an app's launch
card (`app.launch`, `app_launch`, `AppLaunchShown`) shows the app and the action, the campaign or
sequence as the app calls it ("Sequence 42"), how many people ("everyone in the sequence" for a
start), that they get its emails as soon as the user approves and what it runs on, and once done
what the app answered ("What came back"), its yes and Dismiss only
(`card-parts.tsx`'s `RunsOn` and `CameBack` serve it and the app action's cost card); `FinanceCard.tsx`:
a Finance card, its one line, the app and account, the record as it stood and the change as
labelled lines, the app's warnings, "Nothing changes in Brex until you press Save memo." (its
yes word) while it waits,
and once done what the app says; its yes and Dismiss only; a purchase card (`finance.buy`, `PurchaseShown`), the item, merchant and site, amount and
the card paying (the Ramp Agent Card or a Link card), "Pay with" listing the others the user could
pay with (another is chosen by asking Atlas), Link's test mode, and a status line; paid with
Link it follows Link ("Waiting for you in Link", "Allowed in Link: paying on the site", "Paid",
"Denied in Link"), with Cancel (dismiss) and no Approve, since the user allows it in Link; paid
with the Ramp Agent Card it waits for Buy and Dismiss with no status line (the key says it;
V20), as Ramp asks nobody, its key naming the amount (the engine's `yes_key`, "Buy $399.00") and no sub under
its title, its body already naming what, from whom and with what card; then why it ended, or once paid what the site said, the confirmation page's words and
its picture (`approval.picture`). In a chat a paid purchase, or a paid Sales quote once its work is
done and it charged something, is followed under its settled line by its receipt card
(`ReceiptCard.tsx`, after `ChatCard` in `session/ReplyView.tsx`):
"Receipt" with the purchase card's worth tag and the time, a thumbnail (the confirmation page's
picture), the item (a quote's summary), "Paid {amount} · {paid_with} · Order {order}" from the
purchase's `receipt` (a quote's "Paid {charged} · Atlas balance"), a missing order left out, and
Open receipt to its https `page` when there is one; a purchase that failed or can't be confirmed has
none, its settled line saying what happened (`tests/renderer/purchase-card.test.tsx`,
`quote-card.test.tsx`); `SlackCard.tsx`: the workspace, where it goes and the message a reply answers, the
files it shares (chips with ✕, as the email card's; every one off posts the words alone), the words as Slack shows them with `@Name` mentions,
and the engine's warnings, such as a shared channel or notifying everyone, above the buttons,
recomputed once its words are edited in place, notifying everyone only while the words keep the
@channel, @everyone or @here the message had), with its yes (sending the words only when
changed, its files coming off with ✕) and Dismiss while it is pending, and once decided only
"Sending…", can't-tell or checking (`CardAfter`). A sent Slack card links to the message ("Open in
Slack", its https `link` only), which main opens in the user's browser. The Session page's replies
draw them (`app/session/ReplyView.tsx`); decisions go through `chat.decide` (`chat-cards.ts`,
whose `CardEdits` is the contract's edits), which the main window hands the cards through
`DecideContext`. Every decision says how it was made (`by`): a click is `pressed`, a verb heard
through Compose `spoken` (`useSpokenAfterUndo` passes it on). The card reads `click_only` from
the engine and never decides it: a spoken approve on a click-only card isn't sent, the card says
"This one needs a click." and keeps its keys, and its lit hint offers no yes to say; an everyday
card's hint offers its yes word ("Book"), which `heard.ts` sends `compose.app_act` as the lit
card's `yes_word` (`Actable.yesWord`), so it is read as approve, as "approve" still is
(`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`: only money and rule cards
are click-only). A verb from Compose
(`app/shell/heard.ts`) lands only on a card on screen, and only while the lit card's main key is
in view, else it is refused with "This one needs a click." (R205, `lit-in-view.ts` `mainKeyInView`;
a chat arrives with its lit card's heading and main key in the window, nearest its newest turn,
which wins when both cannot fit: `useChatArrivesLit`, `arrivalTarget`): each waiting card registers itself while
it shows, with what a spoken verb needs to know of it (`store/voice.ts` `$actable` and `Actable`:
a draft, click-only, what its yes does; Home's rows too, by the open card's rule
(`card-voice.ts` `takesVoice`: waiting and not set aside, so a paused line never registers alone and
the light never falls between two paused cards); a card shown twice answers as the
showing still on screen, `addActable` giving each showing its own drop), and the lit one is the one the user
aimed at, else the newest. Exactly one card on a screen is lit, in a chat with several waiting
cards too: every card asks `store/lit-card.ts` `useLitCard()` (`litNow(drafts)`, the card a
spoken verb lands on) whether it is the one; a card lit as it shows (`aimOnShow`) is lit once, so
what it says changing never takes the light back. Pointing at or focusing a card
lights it, so every waiting card keeps its hint's room, unseen and out of reach until lit
(`SayHint` `unseen`): lighting one never moves the key under the pointer. "Next" (and the "Show
me the next one" hint, a click too) lights the card after it, Home bringing it up in full; a card
lit from elsewhere ("next", Home's rows, the capsule's Open in Needs you: `store/voice.ts` `show`,
`$inView`) is scrolled to the page's nearest edge (`app/shell/lit-in-view.ts`, each card's
outermost element carrying `data-card`), without animation under reduced motion
(`lib/reduced-motion.ts`), and so is the card the light falls to when such a card is decided or
put aside, off Needs you, where the next in line opens; a card the pointer or focus lit, and a page opening on its lit card, stay put, but
every verb said (approve, not now, a change, a figure) brings its card into view the same way
as it lands, so its Undo shows on a card the user can see; a
revision (a spoken "make it shorter", or "change it" said with the change typed in; no card
spells its words out or names the voice key since 2026-10-22, so a change in words is said, never
clicked) goes to
`approval.revise` (`app/approvals/card-revision.tsx`), carrying the user's unsent edits when they
have some (the change is made over them): the card says "Heard “…”. Changing it…",
then shows the new version, still waiting, with Undo (`approval.revise_undo`), or the engine's
reason it couldn't; nothing is decided by a change in words; a figure waits for `approval.value`; with no
card on screen nothing is decided and the capsule says so. Every "hold … and say" hint names the user's
own Compose key and Hold or Tap (`lib/compose-key.ts`, `components/say.tsx` `SayHint`,
`ComposeKeycaps`), kept current as Settings changes them.

## Task to-do lists

See `docs/specs/2026-10-11-atlas-task-todos.md`: optional durable Task-local TodoWrite progress,
revision/owner/direction fences, bounded current context and read-only shared Task panels.
Statuses are recorded claims; plans, goals and new completion/continuation rules are deferred.

## Card decisions and receipts

Card decisions carry the displayed `content_revision` and an operation identity. Lost individual
approval acknowledgements query `approval.decision_status` rather than assume failure or repeat
a provider effect. `state_revision` prevents older list/events restoring obsolete controls.
The Send/Undo hold freezes the reviewed card, fields and attachment controls; Undo remains live.
It is window-local: closing Atlas before expiry cancels it; once accepted by the engine,
execution is durable. Unfinished editor fields and attachment choices persist locally against
their original revision (`store/card-drafts`), in separate editor keys with visible storage
failure. Acknowledgements and Cancel clear only the exact submitted snapshot; another editor's
fields and attachment choices stay separate and retained if a client completes different content.
Approval authority comes only from the displayed review snapshot, never a shared saved draft. They are not cross-device drafts. Email
buttons read Send while retaining action-specific yes words for other cards.
Required and optional chat question answers both use exact task/question identities through
`task.answer`; Not now, Bring back and Dismiss bind the same ask. The card frame and category
pill retain the GitHub main design.

Reviewed Twilio and WhatsApp sends retain the provider's message ID as their receipt. The card's
line under its heading (its receipt line's on Action updates), and the settled line's detail, say
the provider accepted the message and delivery is not yet verified; a generic
tool-action success is insufficient to claim delivery.
