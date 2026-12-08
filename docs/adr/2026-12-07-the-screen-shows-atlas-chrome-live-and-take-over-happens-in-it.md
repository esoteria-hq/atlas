# The Screen shows Atlas's Chrome live, and Take over happens in it

Status: accepted (2026-12-07).

A self-hosted user saw no picture of Atlas's Chrome in the chat's Screen
(`docs/adr/2026-11-30-a-self-hosted-atlas-browses-in-its-own-chrome-on-the-users-computer.md`).
Take over restarted the task's Chrome in a window of its own, which lost what Atlas had typed into
a form, and failed where there is no screen (a server, Docker). Now the Screen shows the page in
front of the task's Atlas's Chrome live, through the same ticket and `/screen` socket a cloud
computer's Screen uses, and the user takes it over there. Show Atlas's browser opens the real
window to watch, for what a picture can't show.

This builds on that ADR's 2026-12-07 amendment, and where the two differ, the amendment wins. The
user calls it Atlas's browser. A web step opens no side pane: the user opens it from the chat's
entry, and from then on it shows the page live. Closing the shown window hands the task back with
no Chrome started again, with its closed ending, the engine's own look and the `Atlas` tab group.
That ADR's "the Screen shows no picture" is superseded by this one, as its second amendment says.

It also builds on `docs/adr/2026-12-08-showing-atlass-browser-lets-the-user-watch.md` (#258), and
where the two differ, that one wins. Show Atlas's browser is its watch-only window (`screen.show`,
`/screen/show`): Atlas keeps the browser and keeps working, nothing is handed over, Show is refused
while the page holds what Atlas filled in for the user, a shown Chrome keeps drawing when covered,
and closing a watched window only hides it. Take over is separate: it stays in the pane with no
window, and a Take over of a window Show opened keeps that window. #258's words stand: the working
line, "Waiting for Atlas's browser…", "Atlas's browser is still busy" and the refusal naming Hand
back in Atlas's browser pane.

## Decision

- **The service owns the picture, behind the existing seams.** On the user's own computer the
  service screencasts the task's page (Chrome's `Page.startScreencast`) and sends Atlas's own page
  messages on `WS /screen`; the engine relays them as bytes, as it relays a cloud computer's
  screen, and never looks inside. `screen.open` and the relay stop refusing Atlas's Chrome. The
  renderer never speaks Chrome's protocol (`docs/adr/2026-10-10-the-screen-draws-in-the-main-window.md`):
  it paints pictures and sends what the user does.
- **One binary layout both ways.** Every message is one WebSocket binary message: a kind byte, a
  big-endian 32-bit header length (1 byte to 1 MiB), a UTF-8 JSON object, then a body (a frame's
  JPEG, empty otherwise). To the viewer: `frame` (0x01, `seq` and a JPEG in the page's own shape),
  `status` (0x02, `chrome` live or closed and `window`, on connect and on change), `copied` (0x03,
  the selection). From the viewer: `view` (0x41, the pane's CSS size, pixel ratio and whose keys,
  Mac or PC), `pointer` (0x42, 0 to 1 on frame `seq`'s picture), `key` (0x43, as the DOM saw it),
  `text` (0x44, composed or pasted, up to 262,144 UTF-16 units) and `copy` (0x45, `cut`). Modifier
  bits: alt 1, ctrl 2, meta 4, shift 8. A kind a side doesn't know is skipped, since the app and a
  service on another computer can be a version apart; a known kind with a bad header is refused
  (the service closes 4400, the desktop reconnects). The service lets every kind but `view` through
  only while the user holds the task. One codec a side, `page_screen_frames.py` and
  `page-frames.ts`, both held to `cloud_computer/tests/page_screen_frames.json`, as the Mac route's
  tunnel frames are.
- **Which tab.** While Atlas holds the task, the pane shows Atlas's own tab, so a tab Atlas
  switches to or a popup its click opened moves the pane. While the user holds it, the tab they are
  in, which follows a page opened from it (a popup, `target=_blank`) and goes back to its opener
  when that closes. Hand back puts Atlas on the tab the pane showed last, before Atlas hears it.
- **The socket follows Chrome.** A task's Chrome is replaced often (shown, hidden, restarted,
  closed when idle). The socket outlives each one; with none running it says `closed` and keeps the
  last picture, and frames start again when Atlas next browses. The desktop reconnects only when
  the connection drops. A ticket on this computer doesn't need a running Chrome.
- **Watching keeps Chrome for the ordinary idle time.** While at least one viewer watches the
  task's page, its run's end doesn't close its Chrome
  (`docs/adr/2026-12-01-atlas-chrome-gives-its-memory-back-when-its-work-ends.md`): it closes after
  10 idle minutes, as one whose run never let go does. Take over and Hand back count as use;
  watching alone doesn't, so a pane left open still closes Chrome 10 minutes after the last use.
  The socket still never holds the task's browser, so a crashed Chrome still restarts, and a held
  task is never closed to make room for another.
- **Layout.** Watching changes nothing about Atlas's page. While the user holds it in the pane,
  the tab is laid out at the pane's size (at least 768 wide, scaled below that, pixel ratio at most
  2), so text reads as in a browser that size; that comes off before Hand back answers.
- **Take over is the pane taking input.** Nothing restarts, so a form keeps what Atlas typed, and
  no screen is needed; it takes no window flag. Show Atlas's browser (#258) starts the task's
  Chrome again in a window to watch (409 with no screen, taking nothing), with the streamed tab in
  front, and Atlas keeps it. A Take over of that window keeps it, and Hand back pressed while it is
  open starts the Chrome headless again at once, so the pane stays live. The user closing a window
  they took over instead hands back with no Chrome left, and the pane says it is closed until Atlas
  browses again; closing a watched window only hides it (#258), and with the pane open its Chrome
  starts again hidden on the same page and form, as it does when the idle check closes a watched
  window once its run lets go, so the pane stays live. Both restarts, Show's and that Hand
  back's, carry the tab's form and scroll across in memory, read before Chrome closes and put back
  through each field's own setter with `input` and `change`; a password, file or hidden field, and
  a value a private fill typed, stay behind. Show is still refused while the page holds a private
  fill's value, a send held on its card or a form waiting for its fill, as #258 decided. A click on a view-only picture is never passed to the page: it takes
  over unless Atlas is browsing right now, when the pane says to press Take over.
- **Copy, paste and keys.** The app's own copy and cut (its shortcut and its Edit menu) become
  `copy` while the user holds; the service reads the selection (never a password field's, held
  private-fill values hidden) and the app writes it to the clipboard. Paste and input-method text
  go as `text`. One service rule swaps Command and Control when the user's keys and Chrome's
  computer differ, since the app on a Mac may watch Atlas on a Linux server.

## Amendment (2026-12-07): a plain browser

At the user's request the pane looks and works like a normal browser, with no tab list and no step
list. This reverses two choices above. It builds on #258
(`docs/adr/2026-12-08-showing-atlass-browser-lets-the-user-watch.md`) as the decision above does:
where the two differ, #258 wins.

- **Layout, while watching.** The page is laid out at the pane's size while anyone watches, not
  only while the user holds it: at least 768 wide, scaled below that, as on Take over. While Atlas
  holds the task the pixel ratio stays Atlas's own (`BrowserScreen.layout`), since a pixel
  observation refuses any other (`browser_pixels.Pixels._remember`), and the layout changes only
  between Atlas's steps: the follower changes it only while no browser request of the task's is
  under way (`OwnedBrowser.requests`), holding the task's mutex so a request that starts meanwhile
  waits before it acts. That is the same gap Show, Take over and Hand back wait for (#258), one
  helper (`Browsers.between_steps`): they wait for the step under way outside the lock every task's
  browser shares, while the pane neither waits nor takes that lock, keeping the layout it has until
  a gap comes. Once the last viewer leaves, Atlas's own layout
  comes back the same way, or after 60 s at the latest; a viewer arriving before then keeps the
  pane's layout and the picture, and a task with no Chrome has nothing to wait for. A layout change between steps can't
  mislead a pixel click: an observation binds the page's width and height, so one taken before the
  change is refused ("Use LocatePageTarget again") and Atlas looks again
  (`docs/adr/2026-10-12-browser-pixel-clicks-use-fresh-task-observations.md`). Numbered clicks
  find their element as they act. What does change is what Atlas sees: a narrower page, which may
  show a site's smaller layout.
- **A viewer opens a closed Chrome.** A viewer arriving while the task's Chrome is closed starts it
  headless on its last page and form, as a browser request would, but holding nothing: watching
  keeps it for the ordinary 10 idle minutes and it closes as an idle one does. Not for a deleted
  task, one with no page yet, when the room limit is reached, while another task waits in the
  display queue, or while memory runs low; then the pane says it is closed,
  on the pane's own colour. This reverses "a viewer never starts one" (The socket follows Chrome),
  so that the pane a user opens after Atlas answered shows the page.
- **Three more messages.** To the viewer, `page` (0x04, the shown tab's `url` and `title`, on
  connect and on change, each with private fills' values hidden and cut to 8,192 UTF-16 units),
  for the bar's address. From the viewer, `nav` (0x46, `action` back, forward, reload or go, and
  `url`, at most 8,192 UTF-16 units, empty but for go), let through only while the user holds the
  task like other input. `go` opens only http or https with a host and no name or password in it,
  that the browsing proxy would carry as for a page Atlas opens (its host resolved, never this
  computer, its network unless allowed, or a cloud's metadata address); anything else is answered
  `go_refused` (0x05, its `url`) and the page stays.
- **The pane.** Under the header, back, forward, reload and the address (host, then the path
  dimmed), dimmed and inert while Atlas holds the task; the page fills the pane to its foot on the
  pane's own colour; the foot says "Click the page to take over", #258's watching line while a
  window is shown, or that the user has the browser (and in its own window, when Show opened one),
  with "Open in a window" at its end. Open in a window is #258's Show: the behaviour is #258's, and
  only the pane's label differs, at the user's request. It is offered while Atlas holds the browser
  and while the user does, but not while a window is already shown; a window to watch while Atlas
  keeps working, refused as Show is while the page holds what Atlas filled in. The foot's lines wrap rather than cut short, so #258's
  watching line reads whole, and while the window opens the foot offers no click.
  "Opening Atlas's browser…" has one wording and one place, over the page area: while Show's
  window opens (#258's Opening, which said it in the pane's status line before) and while Atlas is
  browsing right now (the chat's entry lit) and its Chrome isn't up yet, never once Chrome can't
  start. The page is what is opening either way, so the line sits where the page will be, and the
  cards' Screen says it in the same place. With no page the foot offers no click. An address the
  bar won't open says "Atlas's browser can't open that address" and keeps what was typed.

## Considered options

- **Chrome's protocol to the renderer, the renderer driving the screencast.** The desktop would
  learn sessions and acknowledgements, and the engine would forward an endpoint that can run code
  in Atlas's pages, which the Screen's ADR rules out.
- **A socket and RPC of its own beside `/screen`.** A second ticket path, relay and reconnect in
  every layer for the same job; the place the desktop already knows says which picture it gets.
- **The socket holding the task's browser, as a cloud computer's does.** It would keep Chrome open
  for as long as a chat's pane is open and block a crashed Chrome's restart.
- **Reconnect on every Chrome change.** Each run's end and each Show would blank the pane; the
  service already knows when Chrome changes.
- **A fixed, smaller viewport for every task.** It would change what Atlas sees in every task to
  suit a viewer.

## Consequences

- **Text is small while watching** a 1920-wide page in a side pane; it reads at the pane's size
  once the user takes over. (Superseded by the amendment: watching lays the page out at the
  pane's size too.)
- **What a screencast can't show needs the window**: native select lists, autofill, permission
  prompts, file pickers. Show Atlas's browser is for those, and needs a screen; to use a dropdown
  there the user presses Take over, which keeps that window.
- **A pane left open keeps the task's Chrome** for 10 idle minutes after its run ends, and so
  that Chrome's memory; then the picture stays at its last frame, and the pane says that Chrome
  is closed until Atlas browses again.
- **The Screen names the Chrome's task.** On Atlas's Chrome a chat's later messages browse in the
  Chrome its earlier message used
  (`docs/adr/2026-12-07-a-chats-next-message-carries-on-in-its-chrome.md`), so Take over and Hand
  back name that task, and a Hand back naming it carries on the chat's newest message waiting
  there.
- **A field a private fill typed shows in the pictures**, as on a cloud computer's Screen; only
  copied text hides it.
