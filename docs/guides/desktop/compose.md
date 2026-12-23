# Compose and the capsule

Compose, its selection identity, the capsule's look, light and clock, the press flow over another app and sounds. Moved from `desktop/AGENTS.md`.

A fresh press outside Atlas can name the device where it began only if that computer has
app or screen access enabled and the capture has an allowed app and picture. Reused context
alone never enables control. An app grant continues its original session. Full-screen control
requires the click in the main window. Its Stop button takes priority over progress, even if a
meeting ends. Moving the pointer, pressing Command Shift Escape or locking the Mac ends control.

Compose retains a native selection identity separately from writable insertion permission. A
read-only browser highlight can be copied after the shortcut is released without granting any
right to insert there; the helper checks the captured app, window, tab and focused element again.
Cancelled context reads cannot submit a task. Pending Dictate/Compose delivery rechecks the take
identity before starting another insertion, paste or clipboard effect.

Compose: `src/main/key-shortcut.ts` holds the key from other apps
(`globalShortcut`; each press a tap of it when the helper's tap isn't armed),
`compose/controller.ts` runs a press: `capture` the front window beside listening (with
`compose/never-look.ts`'s `composeBlocked`: the contract's canonical `CAPTURE_BLOCKLIST` of
password and sign-in apps and pages, plus Firefox by name and Orion and Zen by verified bundle id).
A native private/unchecked/blocked refusal wins over any image, title, URL, selection or target
in the reply (`onlyTheName`); `screenOf` sends only the app and `unseen` reason. A refused
follow-up replaces the old capture, with no lazy selection read or insertion target
(`docs/adr/2026-11-14-compose-carries-why-a-window-was-not-read.md`). `compose.submit` on main's own `/ws` connection
(`docs/adr/2026-10-10-compose-runs-from-main-on-its-own-socket.md`; `compose/engine.ts`), then
the sheet's working, answer and questions views (`CapsuleView`; the renderer's
`ComposeViews.tsx`, plain text). On Mac, Ask Atlas offers Type on a fresh listening press. Choosing it
cancels the voice take and opens a blank, focusable prompt. The typed request can use the original
permitted app, title, URL and selection. It drops any image and the write destination. Ask can
already have captured a picture before the switch. A stale or signed-out prompt cannot submit.
The answer names the available context and says when no screenshot was sent.

An answer offers Insert or Replace on Mac only for an explicit `to_type: true` draft with an
insertion target. A read-only answer, missing classification, pending approval, action or check-in
never arms that key. Clicking the current draft or pressing Tab disarms the key before awaiting
the capture. Both enter the [checked writer](dictate.md) once. An old click cannot apply a new
draft. Lost focus or a changed selection never triggers automatic Copy. Other platforms retain
the existing delivery and fallback through `compose/insert-draft.ts`. Esc stops a run or closes, one layer a press; the key while Atlas works stops nothing and says "Still on your last ask."; a press while an answer
shows follows it up, and one that ends with no words (Esc, spoiled, four silent seconds, nothing
heard) brings back what stood with only the cancel tone: an answer with no Tab and at least 20 s,
a card with its 60 s afresh, questions with their clock as it was (`bringBack`, P-R201); a click elsewhere closes an answer; Tab never types an answer after a run
that acted (`message.complete`'s `acted`). A press that drafted cards shows the first in its answer
(`compose/drafted-card.ts`; the line says how many more wait in Approvals). It follows each card's
`approval.update`: cards decided or set aside in Approvals while the run works aren't offered (all
of them: the line says "Already decided in Needs you."), and while the card shows
(`ComposeEngine.onCardChange`, heard until the capsule leaves it) one decided or set aside there
offers nothing more and says "Already decided in Needs you."; one reworded there shows as it now
reads. The capsule's own decision
ends by its own answer, never by the update it causes. The card offers: its yes in the card's
own word (`CapsuleCard.yes`, the engine's `yes_word`: "Book", "Send"; its key says
`CapsuleCard.yesKey`, the engine's `yes_key`, where it names who a message reaches) and Not now (`not_now`: set
aside until the morning, the sheet then saying "Set aside. Back tomorrow at 8am."), clicked or said
("book" or "approve", "not now"; "dismiss it" dismisses for good) with the key held while that card waits (the words read by
`compose.app_act` with the card's `yes_word`, whichever window is in front; a spoken approve on a click-only card says "This
one needs a click.", as does a spoken approve or dismiss on a card the press did not draft (`CapsuleCard.asked` false:
the card "what needs me?" brings up; it is drawn unlit, P-R197: no light, no main key, no
invitation, its yes the window's quiet key in the same place, `.sheet-act[data-quiet]`), which stays as it was, decided by a click or a spoken "not
now" (a change or a figure said still reaches it, deciding nothing); a change said, "make it shorter", calls `approval.revise` and the card waits
again as rewritten, "Changed. It waits for your yes.", never a second card; a figure, "it's worth
30k", calls `approval.value` at once, "Set to $30,000. It waits for your yes.", and "forget my
figure" takes the user's figure back the same way, "Forgot your figure. It waits for your yes.",
or says "No figure of yours on this card." when it carries none ("A payment has no worth to set."
on a payment); the engine's
refusal is said on the card; "show me the next one" and anything else run as an ordinary press),
go at once, with no Undo (docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md):
`approval.decide` on main's connection with `by` pressed or spoken, and the sheet then says what
became of it in the card's words (`shared/card-outcome.ts`, the main window's too), following its
`approval.update`; a click-only card offers Open in Needs you instead of its yes,
which brings the
main window up on Approvals with that card lit (`MainWindowPage`'s approvals target). Out of
reach is said one way, the window's (`shared/reach.ts` `OUT_OF_REACH`, "Atlas can't be reached."),
and on the window's clock (`SAY_OUT_OF_REACH_MS`, 2 s): past it a waiting card's keys wait in
place with that line and no invitation, a click or a word decides nothing, and when Atlas is back
its keys return with nothing queued (`ComposeEngine.onReach`, P-R202). A press on a card that
never left this computer (inside those 2 s) says the window's own past-tense sentence,
`shared/reach.ts` `NOT_SENT` ("Atlas couldn't be reached, so nothing was done."). A Compose press cancels a Dictate take; the Dictate key is
quiet while a Compose press listens (`one-mic.ts`). It refuses at the press when client.json is
missing, the last sign-in check (`SignInState`) said signed out, or its socket isn't open. The
photographed window is rimmed for a second (`compose/capture-ring.ts` and `ring-window.ts`, old
Atlas's capture flash, from `capture`'s `bounds`). With Atlas's main window in front as the key
goes down (focused, the capsule never taking focus, and its screen taking the key: a takeover or
the Screen while the user has taken over doesn't, `app/shell/use-heard.ts` telling main through
the bridge's `compose.takesKey`) and nothing shown in the capsule, the words go to that window
and nothing is captured (the capsule comes first while what it shows holds the words: questions or
a drafted card waiting, whichever window is in front; an answer alone only over another app, and
with Atlas's window in front it leaves at the press (P-R199); a drafted card waiting leaves, fast,
when Atlas's window takes focus; while questions stand main sends `compose:capsule-holds` and the
page hides its say lines in place, `data-capsule-holds` in paper.css; a notice doesn't count;
`docs/adr/2026-10-14-inside-atlas-compose-works-the-page.md`;
`compose/atlas-window.ts`, the bridge's `compose.onHeard`). The window takes them at once
(`compose:taken`) and answers what they did through `compose:outcome`. A page command or refusal
gets its short acknowledgement. An ambiguous phrase asks for a choice. An accepted question
returns `following` and then `reply` under the same press ID. A plain `sent` with no reply to
follow gets the check alone. Only an explicit `unhandled` falls back to an ordinary press about
Atlas's window. Words the window doesn't take within
1.5 s (loading, hung) run as an ordinary press, and the window, told their `takeBy`, never takes
them after that; once taken, the capsule works until the answer comes, Esc dropping them in the
window. The first outcome has 45 seconds. Once the window accepts an ask, main waits up to five
minutes for its answer. A new press lets go of that reply and can address a waiting card without
stopping the chat. Esc stops the matching chat turn if it is still active. A page lookup stays
on its page after Esc. In the window
(`app/shell/heard.ts`) the say phrases showing come first: words that are one exactly (case,
punctuation, apostrophes and "please" aside) do what clicking it does, before any reading, so "Do
it" on a person's page hands the promise over rather than being read as a yes. The say registry
(`store/say.ts`) holds them: `SayHint` and `LineActs` (its quoted move) register each phrase with
a click while it shows (`components/say.tsx` `useSaid`; an unseen hint and a phrase with no click
register nothing), each declaring what it does said (`Sayable`/`LineAct` `effect`, `doing`,
`clickOnly`, and `spoken` when saying it does other than its click, as where the click waits out
an Undo of its own): `goes` runs at once ("Drafting a check-in."), `changes` and `sends` wait out a
5-second Undo where the phrase shows, in the card undo bar's look (`UndoBar`: "Heard “do it”.
Handing it to Atlas in 4 s", "Handing it to Atlas in 5 seconds. Undo is on the page."), and click-only
answers "This one needs a click."; a phrase that declares nothing is a change. Clicks are
unchanged. A page ask's suggestions, a meeting transcript's question and the Routines line naming
Atlas's own routines ("turn off the morning brief", or "turn on the …" for one that is off) register the same way; an `example` (words
whose click only opens where to type them, Routines' "Every Friday at 4, …") and a quoted phrase
with no click are no phrase, and said fall through. The shell registers each page's name (as the
rail and ⌘K name it) and Needs you's old name, Approvals, on every screen but a takeover
(`app/shell/shell-phrases.ts`). Only a page's name opens a page: a question ("what did you do
today?", "what needs me?") is asked like any other words, and a printed one (Home's door line and Needs you's empty screen: the first of the day's starters,
`api/starters.ts` `useDayAsk`, else "What did you do today?") asks in a new chat clicked or said
(`useAskPhrase`). A page's own phrase
with the same words comes first, and a page's name also matches after a way of going there
("open", "go to", "show me", "take me to", then "the" or "my", and "page" after; `store/say.ts`
`GOING`). A card's own phrases (`SayHint` `card`) keep the lit-card path below. Two things
showing the same words are never guessed between: said exactly, or chosen from loose words, they
answer "Two things here go by that name. Click the one you mean." and nothing runs (`store/say.ts`
`phrasesSaid`; development warns of them); one thing shown twice, a card drawn twice, is one phrase.
`useSaid` registers a hint's phrases again only when what they say changes, each running its click
as it is when said. Else the
engine reads the words (`compose.app_act`, on the window's own socket) with the phrases showing
(`store/say.ts` `phrasesToRead`: each set of words once, as an exact match would pick it, a
page's own before the shell's, at most 60; a card's own words are left out, its card verbs read
them; a label cut short with "…" goes in full, `SaidAs.whole`), ids `p1`, `p2`, … for this press
only, whether a card is lit, and `question_waits` (true while a question Atlas asked waits in the
chat on screen). One phrase id runs that phrase as an exact match would, if it still shows as the
reading lands; two or more answer `which` and run nothing; a phrase that sends, chosen from words
that aren't its own and carry no plain send word (or carry "no", "not", "don't", "never"), is
dropped without the model (`sendsPlainly`, the engine's own guard again). A verb goes to the lit
card, decided from what is on screen as the reading lands: no card says "No card here for Atlas
to act on.", a spoken approve on a click-only card "This one needs a click.", a figure on
anything but a draft "Only a draft takes your figure.", "not now" on a meeting's promise (which
offers no Not now) "This one can't be put aside here.". "not now" (`not_now`) sets an approval card
aside until the morning and "dismiss it" (`dismiss`) removes it for good; on a routine proposal or
a suggestion either is its own Not now. A change goes to a draft as a revision; said to any other
card (a routine suggestion, a promise) "This one can't be changed here.". Anything else goes into the window (`store/conversation.ts`, the conversation
target): `none`, a dropped phrase, a reading that fails (the words are never lost), and a
stand-in word with no card lit while a chat takes the words ("yes" answers Atlas there; with no
chat it is "No card here for Atlas to act on."). What takes them registers itself while it shows,
as phrases do (`useConversationTarget`), the most specific first: a question Atlas waits on in
the chat (`question`: the user's own answer, see Task controls), the open chat (`SessionPage`,
`chat.send`: the user's next
message, or a correction while a run goes), the page ask (`PageAsk` wherever
`usePageAsk` is available: asked as if typed, the page's own job first, refused while it can't
ask; live, a meeting, a person and a document), else a new chat (`startSession`, which goes to it, so the top bar's Back returns
to the page). Each carries `on_screen`: the page's name (`screen-meta.tsx` `pageName`, the window
title less "Atlas", else the section's label) and the lit card's id, kind and summary
(`Actable.kind`, `summary`), cut to the engine's bounds. Typed words never carry it. The window
submits the ask once. For a chat or a spoken starter, `store/spoken-reply.ts` follows the local
reply ID and returns only the visible words. For a page, `usePageAsk` shares its answer with the
capsule. These replies have no insertion target. A stopped or replaced turn cannot write over
a later press. `unhandled` is left for a
press the user stopped, words nothing can take now (Atlas not reached; no toast) and words handed
over while the screen doesn't take the key. Main's own
`compose.app_act` sends the words alone (a lit card, no phrases) for the capsule's card. Tested
through fakes of every port (`tests/main/compose-harness.ts`, `compose-in-atlas.test.ts`,
`atlas-window.test.ts`) and in the window (`tests/renderer/speaking-in-atlas.test.tsx`,
`say-phrases.test.tsx`, `say-phrases-pages.test.tsx`, `say-page-names.test.tsx`,
`say-loosely.test.tsx`, `find-time-by-voice.test.tsx`, `say-into-the-window.test.tsx`,
`answer-questions-by-voice.test.tsx`, `one-lit-card.test.tsx`;
`fake-reader.ts` `fits` answers as a model choosing phrases would). A verify-atlas run (the
app unpackaged and started with `--atlas-verify`, `main/verify-run.ts`) has one more bridge call,
`window.atlas.verify.say(words)`: the words as a finished press with Atlas's window in front (its
screen taking the key counts, its focus doesn't; `ComposeController.said`), resolving with what
they did (a `PressOutcome`: the window's outcome and the capsule's notice, an ordinary press, the
capsule's card, or nothing); a packaged release never offers it (`tests/main/verify-run.test.ts`).

The capsule's look (ADR-345 and ADR-1790; `src/renderer/app/capsule/`, no Tailwind): the thin ink capsule, 28px tall and as wide as what is
on it, holds the orb and the 11-bar wave (`wave.ts`) and no words but a notice's; Compose's sheet
sits above it in the app's paper (`ComposeViews.tsx`, `sheet-parts.tsx`, `sheet.css`). The orb
says what Atlas is doing (`orbStateFor` in `Capsule.tsx`): listening while the mic is open,
thinking while the words are read and the window captured (the working view's `going` false), working
while the run goes and while its answer or questions stand. It is the one orb engine at 20px on the
capsule's void (`orb/CapsuleOrb.tsx`, ground `ink`), each capsule state the engine state of its name.
`stage.ts` follows a press: up (unfurling for its first 170 ms), closing (the sheet files down into
the capsule, then the capsule furls, narrowing to the orb's bead, which folds; `exit.css`), and
parked, where the capsule stays drawn at opacity 0 (on Linux the window hides instead, as a
desktop with no compositor draws a transparent window black) and the orb holds its frame; a view mid-exit
drops the exit. The wave breathes down until the `Microphone` says the mic is live (`onLive`). The
sheet shows the faded answer a follow-up replies to, one line while Atlas works (the engine's
Status line, `status_line.set` shown and held at least 800 ms as the chat shows it,
`shared/status-line.ts`'s `HeldLine`, or a note on the press: Screen Recording off,
reconnecting; the working light alone while Atlas thinks; never a
step, which the engine doesn't send Compose; the sheet keeps its size), and the answer written out a word
at a time (`reveal.ts`) as markdown (`sheet-markdown.tsx`; links open through the bridge), never the
user's own words as heard (they land where they're typed); the answer's sheet takes its whole
answer's measured width from the first word (`sheet-width.ts`), so as the words come it grows only
upward. Letting go of a selection in an answer copies it. The renderer reports the height of what
shows for every view, with the sheet's and the bar's boxes, and `capsule.ts` sizes a 600px window
to it (`shared/capsule-place.ts`), its foot on the work area's edge with 40px over for the light
and 38px under for the shadow (P32). The stack is laid out from the window's foot at its content's
own height, never squeezed to the window, so one report is right whatever the window's height. A
sheet's body scrolls (and fades) only past the sheet's own cap. While an answer is being written
the report holds the room its sheet may still grow into, up to that cap (empty glass), so no line
is ever cut; once it is written the window comes down to what it holds. A sheet new to the stack
is drawn only once the window holds it, so it comes up at its full size in one step. Its empty glass is not there (P-R206): main
passes the mouse through it to the app behind (`setIgnoreMouseEvents(true, { forward: true })`),
the page says when the pointer crosses onto the sheet or the bar (`glass`), and main takes the mouse
only there; a click outside is measured against those boxes.

A Compose press samples the pointer once. The orb stays there while the user talks and the
sheet grows above it, or below it near the top edge. The work area bounds the panel. Dictate
and meetings keep their original position. If the front window is on another display, its
display takes priority. A press opens on the display of the window the user works in: the press-time check
asks the helper's `frontmost`, whose `window_bounds` is the window `capture` would picture
(`Front` in `listening.ts`). A bead shown at key-down, before the helper answers, opens under the
pointer and moves once it does (`CapsuleWindow.frontWindow`); a view that stood before the press
stays where it is, and without bounds the pointer's display is used. The capsule hides from
screen recordings, screenshots and screen shares (`setContentProtection`) unless the user turned
on Settings' Show the capsule in recordings (`main/capsule-recordings.ts`); Compose's picture is
taken by window id and never holds it either way (`native/contract.md`, `capture`), and the ring
always hides. On a verify run `capsule state`'s `press` times the bead from the key itself
(`fromKey` true) when the helper stamped the key's `at_ns`, placed on main's clock as key events
are routed (`Helper.keyTime`); a verify run's own bead counts from main's call (`fromKey` false).
A click on the sheet or the bar leaves the app the user was in at the front, keyboard and all. On
a Mac, Electron's panel window lets that click make Atlas the active app at mouse-up, telling main
nothing, so the page reports the button going down and
up (`pointer-down`, `pointer-up`) and main gives the front back (`main/capsule-front.ts`): it reads
the front app at the press and, for about 600 ms after the release, gives it back (the helper's
`activate`) once Atlas became the active app with none of its windows focused. A key that takes the
user elsewhere (Open in Atlas, Open in Approvals, Connect, a meeting's brief, a notice's or the look
row's settings key) or a link opened from the sheet leaves the front where that put it. The menu
bar still names Atlas for a few tens of ms per click; that flash is accepted for now, and the
issue says when to draw the sheet in a native panel instead.

The capsule's light (`capsule-v5.css`, P31, P-R198) is made of dots, each on its own seat, and
means three things: plum round the bar while Atlas works, chalk round it for the done beat, and
behind the sheet of a card this press drafted (cobalt Grow, oxblood Save, ink with no dollar),
three breaths then still, never started again for the same card. An answer or questions at rest,
and a card the press did not draft, are not lit. Under a sheet the bar is the bead (P33).

The press flow over another app: once the
picture is taken the line says `Looking at {name}` (after what Atlas heard has its 600 ms), and
the answer carries one look row (`compose/seen.ts`, `SeenRow`): an eye and the page's host or the
app's name, never the title; when Atlas did not look, P18's sentence with `Allow` only where
allowing would make it look (Screen Recording off; no window with Accessibility off). A
never-look app or browser is named by the app, a never-look page by its host, which never leaves
this computer. The foot's left holds one thing: Connect (the catalog's Connect card on a press),
the Tab hint (on a Mac only with the capture's field), the ask-more hint (the
first three answers, `answers_taught`), else the look. A click outside never closes an answer: it
settles (Esc, Tab and ⌘J go back to the app, at least 20 s left). A follow-up looks again
over another app. Mac writing never reuses the first destination after a failed recapture. An answer
is written out whole within 600 ms (`REVEAL_MOST_MS`). Engine fields not in the contract yet are
read once each in `compose/engine-fields.ts` (`to_type`, `visual`, `bigger`, `openable`) and
`shared/time-options.ts`, and drawn only when present: Atlas's own small visual
(`components/answer-visual/`), the door to the press's session (a glyph or text key, ⌘J while
unsettled), the time card in the questions' place. `compose.pressed` and `compose.answered` carry
`compose/beat-detail.ts`'s details, never words, titles, addresses or answers.

The capsule's clock is `src/shared/capsule-pace.ts`, which main
and the renderer share: hiding what showed sends `{ kind: "hidden", closing: true }` and parks the
window only after the exit's length; an answer is written out 45 ms a word, and main's reading time
counts that. Answers render markdown in the capsule, while Tab and Copy give plain words
(`src/shared/plain-text.ts`); a selection copies just that part. Both keys show the user's words as
they are heard (`listening.words`).

Sounds: both keys' presses ask the capsule for a cue
through `CapsulePort.cue`, played by the capsule's renderer (`app/capsule/cue-player.ts`, one
`AudioContext` kept across presses, every cue built once from `cue-spec.ts`): `start` once the
renderer says the mic is live (`MicEvent` `live`) and the press has begun, never for a press
spoiled before it began, and with it the helper announces `Listening` once, which VoiceOver says
while focus stays in the user's app (`announce`; the capsule never takes focus), as it does every
notice the capsule window shows, in its live region's words (`shared/notice-words.ts`): a quick
tap in Hold mode that hears nothing ends saying `Hold ⌥ Space and speak`; `success` when text is typed, an answer arrives or words over Atlas's window acted; `clipboard`;
`cancel` for a begun press dropped, nothing heard, or words over Atlas's window that did nothing;
`error` with every refusal at the press. To try it locally: `swift build` in `native/mac`; run
`echo dev | uv run atlas token set` once, then `uv run atlas serve` (it downloads its local
speech model once a desktop connects; no key needed);
point `~/.atlas/client.json` at it (`{"server_url": "http://127.0.0.1:8700", "token": "dev"}`);
then `bun run dev`.
