# Showing Atlas's browser lets the user watch

Status: accepted (2026-12-08). Amends the Take over bullet of
`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`.

On a Self-hosted Atlas, "Show Atlas's browser" was Take over under another name: the shown window
was the user's, and Atlas waited. On 2026-12-07 a developer's Atlas was searching Airbnb; they
pressed Show only to watch, then minimised Chrome. Atlas's next steps were refused in the cloud
computer's words, which name neither Atlas's browser nor Hand back; the search waited about 90
seconds and failed as superseded, and the chat told them to "hand it back" without saying where.
Three hand-overs stayed held for days.

## Decision

- **Show is watching.** Show Atlas's browser (`screen.show`, the service's `/screen/show`) opens the
  task's Chrome in its own window and changes nothing else: Atlas still holds the browser, its
  steps go on in that window, and no hand-over is recorded. The browser becomes the user's only by
  Take over, which the pane now offers beside Show under its own name, or when Atlas asks
  (RequestTakeOver). Take over of a window already shown keeps that window.
- **A watched window keeps drawing.** Chrome stops drawing a minimised or covered window's pages
  and slows their timers, so a shown Chrome starts with that turned off
  (`--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`,
  `--disable-background-timer-throttling`). A watched page is never frozen or closed as idle while
  its window is open.
- **Closing a watched window only hides it.** The service restarts nothing and hands nothing back;
  Atlas's next step starts Chrome hidden again on the page Atlas last read. Closing a window the
  user took over is still a Hand back with the closed ending, and on a Mac that close still saves
  what the user did in their password manager.
- **Clicks and typing in a watched window reach the page.** The pane says so: "To click or type
  there yourself, press Take over first." Nothing detects the user's input.
- **Words name the key.** While the user holds Atlas's browser, a browser step's refusal tells the
  model to tell them to "press Hand back in Atlas's browser pane in this chat"; the pane says "You
  have Atlas's browser, in its own window. Atlas waits until you press Hand back."; the stage
  says "Waiting for Atlas's browser…" or "You have Atlas's browser. Atlas waits until you press
  Hand back."; a step that never got its turn says "Atlas's browser is still busy"; and the
  working line says Atlas "is using its browser", not "is on its cloud computer".
- **A hold no window shows ends.** No window outlives the service, so as Atlas's Chrome starts it
  gives back every task it finds held from before, and releases their site holds. The engine's
  once-a-second look then ends their hand-overs with the closed ending, and so a hand-over whose
  task is gone too, since the service says Atlas holds it.
- **A press the engine lost is counted, not remembered by epoch.** The engine ends a hand-over its
  window closed only if no Take over or Hand back of that chat began since it looked, counted per
  engine (each count dropped at zero). An engine restarted, or a service whose task data was
  wiped (its epoch back at 0), can't strand a hand-over, and a Take over whose answer was lost
  (the 75-second timeout) asks the service who holds the browser and records the hand-over if the
  user has it.
- **The hosted cloud computer is unchanged.** Its Screen draws the computer in the app and is
  already look-only until Take over, so it has no Show (`screen.show` is refused there), and its
  refusal and stage words are as they were.

## Considered options

- **Make the watched window look-only** (Chrome DevTools' `Input.setIgnoreInputEvents`, as the
  hosted Screen is until Take over). It reaches only the page: Chrome's own address bar, tabs and
  back key stay live, so a click there would still move Atlas's page while the window claimed to be
  locked. Whether it also drops the input Atlas sends over the same protocol is untested. A
  half-lock reads as a promise it can't keep; plain words and a Take over that is one press away
  can.
- **Treat a click in a watched window as Take over.** The service can't tell the user's click
  from a click to bring the window forward, the engine wouldn't hear it as a hand-over, and a
  click to focus would block Atlas: the incident again.
- **Keep the Take over epoch in the hand-over's row** (a column). It guards only one service's
  life: a wiped service starts again at 0, and a stored epoch then never matches, which is the
  stranding it was meant to stop. The press count needs no column and no migration.

## Consequences

- **The user and Atlas can both act in a watched window.** Atlas reads the page again each step,
  so a user's click looks to it like the page changing; the pane asks them to take over first.
- **A watched window stays open until the user closes it**, with its Chrome running, where a
  hidden one would close after its idle minutes.
- **On engine start, a hand-over left held from a stopped service ends within a second**, with
  the closed ending, so its chat's sign-in wait goes on.
