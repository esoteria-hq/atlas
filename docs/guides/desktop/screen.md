# The Screen

The Screen and a chat's Cloud computer entry, Take over and Hand back, Teach a task and the cloud computer's lifecycle. Moved from `desktop/AGENTS.md`.

A chat that used the cloud computer has one Cloud computer entry at its top (The Screen, below):
its stage as the engine last said it, lit while Atlas or a helper is on it. Its only card in a
chat is the hand-over card (and a helper's sign-in), whose control wording follows the holder
after an explicit Hand back. History alone never claims a stage: the entry says none until the
engine does, from what it told the chat (`screen.endings`' `computer`).

`app/screen/` (`docs/adr/2026-10-10-the-screen-draws-in-the-main-window.md`): the user's cloud
computer live, in the session's side pane (`app/side-pane/SidePane.tsx`).
`store/screen.ts` (`createScreen(engine, sidePane)`, made once by the main window and handed down
through `ScreenContext`) follows the open session's `computer.update` events and offers the Screen
to the side pane when one says Atlas is using the browser on a page; the pane takes it only while
empty and not closed by the user in that session. Atlas's Chrome's updates offer nothing, so a
web step there opens no pane: the entry and the pane name `Atlas's browser`, the entry shows no
stage (its Chrome starts for a step and closes after the run), and the user opens the pane from
the entry, which then draws the page live. Take over takes it there, with no window. Its pane
offers Show Atlas's browser (`screen.show`, `showBrowser`,
`docs/adr/2026-12-08-showing-atlass-browser-lets-the-user-watch.md`), which opens the window for
the user to watch while Atlas keeps it, and says clicks there need Take over
(`PlaceWords.watching`); a Take over then keeps that window. Held in the pane, its line says
"You have Atlas's browser. Atlas waits until you press Hand back."; held in the window Show
opened, #258's "You have Atlas's browser, in its own window. …" (`ScreenState.inWindow`,
`PlaceWords.heldInWindow`). While Show waits for the window, the
pane says "Opening Atlas's browser…" and its keys wait (`ScreenState.opening`,
`PlaceWords.opening`), and say so again when the user comes back to that chat before the window
is up; Show's answer then applies to the chat it was for. A Take over in the pane opens no
window and says no Opening. The watching line follows
`screen.state`'s `shown`, read every two seconds while the window is shown (`readWhileWatching`)
for the pane's own task, so it goes once the user closes the window; a read begun before Show
answered is dropped. A refused Show says why in the pane.
The user closing a window they took over ends the hand-over in the engine,
which keeps `closed` for the waiting ask and tells the chat Atlas holds it; the app sends no Hand
back. Following a chat reads its Screen before its endings, so a chat opened within the second
before the engine ends it still hears the user holding it, and re-reads the endings on the update
that follows. Its `showing` follows the pane. A window that
follows a chat, or reconnects, hears none of its updates from before, so the store reads the
chat's Screen (`screen.state`) then too: what the computer last said (the same update `screen.endings` carries), and the
user's control with its task, and it offers the Screen only while the user holds the computer or a website card waits
on its page, so after a reload Take over or Hand back is there again and a chat nothing waits on
opens with the pane shut. The read changes nothing once an update, a take over or a hand back
came after it went out. A website card's Send it myself takes over for that card
(`useSendItMyself`; `ScreenState.ask` is the card's id), so its Hand back, or closing the Screen,
names it and Atlas wakes once to check the page; a Hand back naming something else that asked
for the Screen meanwhile ends the hand-over all the same, and a later one, with no hand-over
holding a card, wakes nothing. Send it myself on a second card before the Hand back names the
newer card, and the engine's one hand-over holds both, so the one Hand back wakes Atlas once to
check both. After a reload, or an engine restart, the read's `ask` brings the name back, so that
Hand back still wakes Atlas once, and a later Take over and Hand back names nothing. The card's
pill says the engine's word for each stage (its `outcome`): "You're sending it" while the user
holds the Screen, the card whole with the line to press Hand back, then a settled "Handed back"
(or "Screen closed") once the Hand back ends it: Atlas's check of the page says in the chat
whether it went.
Where Atlas browses names every one of these (`placeWords(browser)` in `screen-words.ts`, from
the engine's `browser` on `computer.update`, `screen.state` and `browser.health`): Cloud computer
on a cloud computer; Atlas's browser on a self-hosted Atlas browsing in its own Chrome
(`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`),
whose Screen shows the page in front of the task's Chrome live and takes the user's input there
after Take over, with no window, while Open in a window is #258's Show Atlas's browser: it opens a
window to watch while Atlas keeps working, refused as Show is while the page holds what Atlas
filled in (`docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md`,
`docs/adr/2026-12-08-showing-atlass-browser-lets-the-user-watch.md`). In the side pane it looks like
a normal browser (`PageBody` in `ScreenPane.tsx`): under the header a bar (`BrowserBar.tsx`) with
back, forward, reload and the address of the shown tab (from the page view's `onPage`), dimmed and
inert while Atlas holds it; the page fills the pane to its foot on the pane's own colour; the foot
says "Click the page to take over", #258's watching line while a window is shown, or who holds the
browser and where once the user does (wrapped, never cut short; nothing while the window opens),
with Open in a window at its end, its reason as its title and its description, so the header keeps
room for the switcher's whole name beside Take over. No second window is offered while one is
shown (`showOffered`).
"Opening Atlas's browser…" (`placeWords(...).opening`) is said in one place, over the page
(`OpeningCover`, also in the cards' Screen): while Show's window opens, and while Atlas is browsing
right now (`cloudComputerUse`'s `now`, what lights the chat's entry), the service says no Chrome is
up and the health line doesn't say Chrome can't start; otherwise a closed Chrome says "closed", and
either way the foot offers no click. An address the bar or the service won't open (`go_refused`)
says "Atlas's browser can't open that address" under the bar and keeps what was typed.
The entry, the side pane's switcher line and the pane's label take that name. With no browser
(`none`) a chat has no entry and the pane is never offered the Screen.
A chat that used the cloud computer has a **Cloud computer entry** beside its title
(`app/session/CloudComputerEntry.tsx`), which opens the side pane's Screen. Used means a stored or
streaming reply part on it, a computerUse helper job of the chat's job, or a `computer.update`
for the chat; so it stays after the work ends, after the Screen is closed and after a reload.
Which parts are on the computer is one helper, `onCloudComputer` in `screen-words.ts`: Atlas's own
step that shows something there (generated `SCREEN_STEPS.shows`; never the terminal), a `Task` to
a helper there (`SCREEN_STEPS.helpers`, the engine's `ON_THE_CLOUD_COMPUTER`), or an ask (the
hand-over card's rule, `askIn`). The engine's Status line reads the same lists: those steps say
"On its cloud computer". The page hands the entry two answers, on it now and used
(`cloudComputerUse`), never the transcript, so it doesn't draw again with each streamed word
(the renders budget). The entry shows the stage (`stageWords`: Sleeping; Waking up… while
starting, recovering or updating; Awake; Can't be used; nothing until the engine said one), with
what the word leaves out in its description and tooltip (`stageDetail`: why it can't be used,
another chat's turn, the user holding it). Following a chat (opening it, a
reload), the store takes the update the engine last told it from `screen.endings`' `computer`,
without its page or task, while no push came first, so an old chat says Sleeping and a waiting
ask's card shows before the engine's next change; a chat the engine hasn't told since it started
has none. It is lit
exactly while the engine says a step on the cloud computer runs (`status_line.set`'s
`on_cloud_computer`, kept on the reply as `onCloudComputer`, and `inflight.on_cloud_computer`
after a reload mid-run): Atlas's own screen step or a hand-off to a computerUse helper, whatever
words Atlas set on the Status line (`cloudComputerUse`, from the agent's running
computerUse helpers, not its status words) and for 2.5 s after (`LIT_AFTER_MS`), its description then
"Atlas is using its cloud computer right now" ("Atlas is using its browser right now" on
Atlas's Chrome); once lit, the chat counts as having used the
computer, so the entry shows from a chat's first message. A
click opens the Screen, or hides it while shown (`aria-expanded`); it only watches. The reply
draws no compact status card for Atlas's own browsing or a helper's: the only cloud computer card
in a chat is an ask: the
newest reply's `RequestTakeOver`, carried by `screen.requested` and its history part in quiet runs,
is a `CardFrame` (`app/session/CloudComputerCard.tsx`) once the computer's state is known, with
the place's name ("Cloud computer", "Atlas's browser") and the time on its top line, its title by
`HumanControlPurpose`
(`controlWords`: "Atlas needs you to sign in", "Atlas needs you to verify it's you", "Atlas needs
you for a step only you can do"), Atlas's instruction as its sub, a live 16:10 preview
(`ScreenPreview`) that takes over on click and shows a Take over pill on hover, and Skip · I'm done ·
Take over from the start. Taken over, the preview says You're in control and the keys are Skip ·
I'm done (the main key), until the control comes back: this window's hand back, or the engine's
word that Atlas holds it (`computer.update`'s `held_by`, for the update's task in every update, so
a hand back on another device clears it too; `ScreenState.holder` is that `HeldBy`, set from the
field and, for this window's own Take over or Hand back, from its answer, since a helper job's
session sends this window no updates; an update from an engine before `held_by` moves nothing).
The update's task is the one whose browser the chat uses (`tasks.browser_owner`): on Atlas's
Chrome, the earliest of the chat's messages carrying on in one Chrome. Hand back naming it resumes
the newest message waiting there. Skip and I'm done send `screen.hand_back` with `skipped` or `done`,
taken over or not; closing the Screen sends `closed`. Each hand back names its ask (`ask`: the
ask's call id, or a helper's task id; `ScreenState.ask` is the one being answered, so the Screen's
own Hand back and Close end it too), and the engine keeps how it ended: the store reads a followed
chat's endings (`screen.endings`, on follow, on reconnect, and on an update that gives control
back to Atlas from the user) into `$endings` with those handed back in this
window, so after a reload the card still settles to "Cloud
computer · Done | Skipped | Closed · {instruction}" with Open computer. A helper job's sign-in
(`SignInCard`) is the same card on that job's computer, under the reply whose Task call started
the job whatever turn came later, and staying there as its settled line once handed back; only a
helper still waiting shows Take over, and one waiting whose reply isn't read in sits under the
newest reply (`HandOverCards.tsx`). The preview never opens a second stream for a computer the Screen is drawing: the Screen's
view says so on `screen.$drawing` and the preview plays its canvas (`captureStream`); otherwise it
draws a passive view of its own (`screen-stream.ts`, shared by both). Opening watches the current Screen without waking
or restoring the machine;
Atlas wakes it when requested work needs it. What stage of its lifecycle the cloud computer is at
(sleeping, starting, recovering, updating, ready, out of hours, unavailable) is the engine's
`computer.update` `lifecycle`, kept as `ScreenState.lifecycle` (from an engine before it, the stage
the state names, else ready); `stageWords`, `routeWords` and `screenTrouble` read it, every
window the same. The user typing in a chat whose cloud computer worked is told to the engine (`Composer` →
`screen.present`, `computer.presence`), at most once a minute;
an edit that leaves the message box empty (clearing it) is not typing. The engine
decides whether to wake it early and answers what it did, which the desktop doesn't read. Opening
a chat, focusing the window or the message box, Show and opening the Screen tell nothing
(`docs/adr/2026-11-10-the-cloud-computers-state-is-the-engines.md`). In the pane the Screen has Take over or Hand back,
Teach a task, Expand and Close, without a redundant working-state chip. The page title/address
remain; `ScreenBody` keeps a compact 16:10 display at the top of the normal side pane with
blank space below. Expand fits the display into the available page while preserving its aspect ratio,
without repeating tool steps or discovery logs. Only connection/recovery failures and private
control explanations remain below the desktop. While put away, the chat's Cloud computer entry
alone says the stage, and its description and tooltip what the stage's word leaves out
(`stageDetail`: why it can't be used, another chat's turn, the user holding it); no note is drawn
beside the chat. Pages without a side pane (a meeting's task, a routine's result) keep
`ScreenPane` with its own Show, Take over and Close. The view asks for a passive ticket (`screen.open`, `wake: false`),
opens `engine.screenSocket(ticket)` (the engine's `/screen`, the token riding as a subprotocol, as
on `/ws`) with noVNC (`screen-view.ts`, view-only and scaled to fit), and on a dropped stream asks
for a fresh ticket and draws again after 2 s. Take over (`screen.take_over`) makes the view take
the user's mouse and keys; Hand back (`screen.hand_back`) makes it view-only again. On a Mac,
while the user has control, ⌘ shortcuts reach the cloud computer's Linux Chrome as Ctrl (⌘C, ⌘V,
⌘L…; ⌘Q, ⌘H, ⌘M and ⌘Tab stay the Mac's) and ⌘V types the Mac's clipboard text into it key by
key, since its screen takes no clipboard from a viewer (`app/screen/mac-keys.ts`, text read through
`window.atlas.clipboard.readText`, which main answers only to the main window in front:
`main/clipboard-text.ts`; never logged). Before typing, it lets go on the cloud computer of the
Shift, Option and Control the paste was pressed with (⌘⇧V would otherwise type capitals and
symbols wrong), composes the text so an accent copied as a separate mark types as one letter, and
types at most `PASTE_LIMIT` (2,000) characters, saying on the Screen when the rest wasn't pasted.
That note shows only while nothing more important does: what stops the Screen working
(`screenTrouble`: a refusal, the cloud computer asleep or not up, a stream that won't draw) always
shows instead, and clears the note for good. A
`RequestTakeOver` step (Atlas asked for the user: a sign-in, a code) is the ask card above, and
handing back
sends `continue_session`, so the engine resumes the same waiting task without adding a synthetic
user message (the chat store reloads, as for any run it didn't start). The Screen pane on a page
with no side pane (`ScreenPane`) does the same when its own Take over is pressed while the
session's task waits on a sign-in (`useTasks`). Tests draw through
`tests/renderer/fake-screen-view.ts` (`drawn`), which `dom-setup.ts` mocks `screen-view` with,
and drive `computer.update` through `engine.publish`.

- `app/teaching/` owns Teach a task on the Screen, a chat's cloud computer and the only place the
  user teaches (`docs/specs/2026-11-03-teach-a-task.md`).
  Teach a task beside Take over starts recording at once (no goal, no dialog) and gives the user
  control; while it records, the header shows `Recording · m:ss` (with "Less than a minute left"
  in its last minute), Stop recording and Discard recording. Stop recording has Atlas learn the
  task in the chat: the user's message and Atlas's turn arrive through the chat's own events. The
  ten minutes running out does the same with no press. A finished recording waiting for its chat
  to be free shows "Recording ended · Atlas learns from it once it's free" with Discard recording
  only; an empty one says so beside Teach a task. There is no review window. Its keys are the app's
  `Button`s.

Teaching reads use `api/teaching.ts` (the chat's newest demonstration, read again while it
records) over the live `AtlasSources` methods. Healthy reads refresh every second; failed reads
stop polling and show Try again, with the existing connection banner refreshing failures when
Atlas reconnects.

Successful browser navigation and native app opening identify the task owning the display.
Screen replaces its stream with a fresh ticket when that task changes within a chat, clearing
the previous page and control display; the engine still resolves and enforces the task identity.

Cloud-computer lifecycle events include sleeping, recovering and updating. These states describe
machine readiness independently of private Take over: a ready event never silently hands control
back to Atlas. Passive Screen reconnect reads broker status without waking EC2. A new connection
uses a fresh ticket; held/failed recovery has meaningful copy before any work resumes. See the
EC2 hibernation ADR.

Screen human-step wording follows the typed request purpose. Take over retains its selected
task; explicit Hand back asks the engine to resume only that task's eligible human wait, including
after local asked-state loss. Returned control and queued/refused continuation are separate.
Completed handback clears the old waiting label until a new successful human request arrives.

A chat's cloud computer shows in its Cloud computer entry (The Screen): the stage the engine
last said, never one inferred from history or from readiness, and an old sign-in request never
comes back as a card.
