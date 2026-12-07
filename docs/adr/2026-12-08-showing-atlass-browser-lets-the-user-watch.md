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
  task's Chrome in its own window: Atlas still holds the browser, its steps go on in that window,
  and no hand-over is recorded. The browser becomes the user's only by Take over, which the pane now
  offers beside Show under its own name, or when Atlas asks (RequestTakeOver). Take over of a window
  already shown keeps that window.
- **Show reopens the page, so it waits for what the page holds.** Showing restarts the task's Chrome
  on the address of the tab in front, which reloads it. While that page holds something Atlas filled
  in that waits for the user (a send held for its card, a Secure Form's values, a form waiting for
  its fill), Show is refused in words that say to answer Atlas's card first, and that Take over
  reloads it too, dropping what Atlas filled in. Take over itself isn't refused, so the user can
  always do the step themselves. Show and Take over wait for the task's step under way without
  holding the lock every task's browser shares, so other chats' steps go on meanwhile, and the pane
  says "Opening Atlas's browser…" with its keys waiting until the window is up.
- **A watched window keeps drawing.** Chrome stops drawing a minimised or covered window's pages and
  slows their timers, so a shown Chrome starts with that turned off
  (`--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`,
  `--disable-background-timer-throttling`). A watched page is never frozen while its window is open.
  Once its run lets go of the browser, the idle check closes it as it closes a hidden one; a window
  shown after its run had ended waits for a later run to let go, or for the idle minutes counted
  from the Show, so it isn't closed while the user reads it. A watched window the user hasn't taken
  over can be closed to make room for another task's Chrome.
- **Closing a watched window only hides it.** The service restarts nothing and hands nothing back;
  Atlas's next step starts Chrome hidden again on the tab that was in front. Closing a window the
  user took over is still a Hand back with the closed ending, and on a Mac that close still saves
  what the user did in their password manager.
- **Clicks and typing in a watched window reach the page.** The pane says so: "To click or type
  there yourself, press Take over first." Nothing detects the user's input.
- **Words name the key.** While the user holds Atlas's browser, a browser step's refusal tells the
  model to tell them to "press Hand back in Atlas's browser pane", and so does a step that was under
  way as they pressed Take over; the pane says "You have Atlas's browser, in its own window. Atlas
  waits until you press Hand back."; the stage says "Waiting for Atlas's browser…" or "You have
  Atlas's browser. Atlas waits until you press Hand back."; a step that never got its turn says
  "Atlas's browser is still busy"; and the working line says Atlas "is using its browser", not "is
  on its cloud computer". The pane's watching line goes once the user closes the window: the
  service's `/screen/control` says whether the window is open, and the app reads it every two
  seconds while the window is shown.
- **A hold no window shows ends.** A Chrome can outlive the service that started it (on Windows, or
  on Linux with no systemd to stop it with the service), so as the service starts it first closes
  any Chrome left running on its profiles, over the DevTools socket each one noted. No window is
  then left, so it gives back every task it finds held from before, and releases their site holds.
  The engine's once-a-second look then ends their hand-overs with the closed ending, and so a
  hand-over whose task is gone too, since the service says Atlas holds it.
- **A press the engine lost is counted, not remembered by epoch.** The engine ends a hand-over its
  window closed only if no Take over or Hand back of that chat was under way as it looked or began
  since, counted per engine (each count dropped at zero). An engine restarted, or a service whose
  task data was wiped (its epoch back at 0), can't strand a hand-over, and a Take over whose answer
  was lost (the 75-second timeout) asks the service who holds the browser, up to four times a second
  apart, and records the hand-over if the user has it. That fallback also applies to the hosted
  cloud computer, and to a Secure Form's Do it on the screen.
- **The hosted cloud computer is unchanged but for that fallback.** Its Screen draws the computer in
  the app and is already look-only until Take over, so it has no Show (`screen.show` is refused
  there), and its refusal and stage words are as they were.

## Considered options

- **Make the watched window look-only** (Chrome DevTools' `Input.setIgnoreInputEvents`, as the
  hosted Screen is until Take over). It reaches only the page: Chrome's own address bar, tabs and
  back key stay live, so a click there would still move Atlas's page while the window claimed to be
  locked. Whether it also drops the input Atlas sends over the same protocol is untested. A
  half-lock reads as a promise it can't keep; plain words and a Take over that is one press away
  can.
- **Treat a click in a watched window as Take over.** The service can't tell the user's click from a
  click to bring the window forward, the engine wouldn't hear it as a hand-over, and a click to
  focus would block Atlas: the incident again.
- **Defer Show until the held page is answered.** Show would then open a window long after the
  press, or never, with nothing on screen saying why. A refusal that names the card, and Take over
  for a user who would rather fill it in themselves, says what to do now.
- **Keep the Take over epoch in the hand-over's row** (a column). It guards only one service's life:
  a wiped service starts again at 0, and a stored epoch then never matches, which is the stranding
  it was meant to stop. The press count needs no column and no migration.

## Consequences

- **The user and Atlas can both act in a watched window.** Atlas reads the page again each step, so
  a user's click looks to it like the page changing; the pane asks them to take over first.
- **A watched window closes once Atlas's work in it ends**, as a hidden Chrome does, so the user
  shows it again for the next task.
- **On engine start, a hand-over left held from a stopped service ends within a second**, with the
  closed ending, so its chat's sign-in wait goes on.
