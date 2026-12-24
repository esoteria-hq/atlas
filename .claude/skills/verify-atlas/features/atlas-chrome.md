# Atlas's Chrome

A Self-hosted Atlas with no cloud computer browses in Atlas's Chrome: a Chrome of its own on the
user's computer, hidden while it works, on a profile under the profile folder
(`atlas-chrome/`), run by the installer as a second service (`atlas-chrome.service`, or launchd's
`ai.esoteria.atlas.chrome`). The same browser tools, cards and Take over drive it; with no search
key and `Settings › Search` set to `DuckDuckGo` (`web_search: free`; when a Claude or ChatGPT
subscription is connected, `Settings › Search` defaults to `"subscription"` until `Use DuckDuckGo`
is chosen), WebSearch goes through it, and WebFetch only for a page a plain request can't read.

## Sub-features

- `chrome-installed`: the installer sets it up before the engine; `config.yaml` names
  `atlas_chrome: http://127.0.0.1:8791`, or the next port while another user's Atlas's Chrome on
  this computer holds it (remembered as `chrome_port=` in the install's `settings`).
- `chrome-search`: with no search key, WebSearch reads DuckDuckGo's results in Atlas's Chrome; the
  engine logs `a web search went through Atlas's Chrome: <n> results`.
- `chrome-plain-pages`: with no search key, WebFetch reads a page with one plain request first
  (named `Atlas/1.0`, within the site's robots.txt, public https hosts only), and opens it in
  Atlas's Chrome only when it needs a browser; the engine logs `<url> needs a browser: <why>` for
  each one that does, and the page's `provider` in the tool's answer is `a plain web request` or
  `Atlas's Chrome`.
- `chrome-card`: an input that sends a form waits on its website card, as on the cloud computer.
- `chrome-show` (#258's watch-only window): at the foot's end the pane offers `Open in a window`
  (its reason, `For dropdowns, autofill or file pickers`, as its title and description), #258's
  Show Atlas's browser, while Atlas holds the browser and while the user does. It opens a visible Chrome window on the same
  page alone, in front, with what its form held and where it was scrolled, once Atlas's step under
  way ends, with no Chrome warning bar ("unsupported command-line flag") above it, its tabs in a
  blue tab group named `Atlas`; Atlas keeps holding
  it and its steps go on there, minimised or not, and the pane says `Atlas's browser is open in
  its own window for you to watch, and Atlas keeps working in it. To click or type there
  yourself, press Take over first. The window closes once Atlas is done with it.` While the
  window opens the page area says `Opening Atlas's browser…`, once, with Open in a window and Take
  over greyed (a Take over in the pane says no Opening). `Take over` then keeps that window, the
  pane saying `You have Atlas's browser, in its own window. Atlas waits until you press Hand
  back.`; `Hand back` with the window open closes it, and the pane draws the page again at once,
  with what the user typed in the window. Show
  while a send waits on its card is refused (`Atlas's browser can't be shown yet: …`) and the
  send still goes once approved; another chat's steps go on while Show waits for a step under
  way. Closing a watched window only hides it, with no hand-over, and the pane's watching line
  goes within a few seconds. A watched window closes within about a minute of its run ending;
  with the pane open, the pane stays live on a hidden Chrome.
- `chrome-take-over`: `Take over` (in the pane header or the main key of Atlas's sign-in card; clicking inside the picture while idle no longer takes over) gives the user the page in the pane with no restart and no window, the pane says
  `You have Atlas's browser. Atlas waits until you press Hand back.`, and a web step meanwhile is
  refused in words that say to press Hand back in Atlas's browser pane. `Hand back` gives Atlas
  the same page and tab.
- `chrome-window-take-over`: `Take over` while a window is shown keeps that window, and the pane
  says `You have Atlas's browser, in its own window. Atlas waits until you press Hand back.`
  `Hand back` with the window open closes it, and the pane draws the page again at once, with what
  the user typed in the window. The user closing the window hands back instead: on Linux and
  Windows that Chrome exits; on a Mac the driver opens a tab in a minimised window and the service
  closes that Chrome; either way no new window shows and no Chrome is left for the task (a Hand
  back with the closed ending).
- `chrome-held-from-before`: a task the user still held when Atlas's Chrome's service stopped is
  Atlas's again as it starts, and the engine ends the chat's hand-over within a second, the card
  settled as Closed.
- `chrome-entry`: when a web step reaches `ready` with a `page_url` or `task_id`, the side pane offers to open automatically unless the user already closed it in that session. Direct chats (started via `Start a new chat` or Home's `Ask Atlas`) and Teammate chats toggle it via the top-bar `button "Toggle chat panel"` and render a tabbed `SidePane` (`tablist "Chat panel"` / `"Teammate panel"` with `tab "Files"` and `tab "Browser"`, framed `BrowserStatusPill` `Awake`/`Browsing`/`Yours`/`Sleeping`, and `Take over`/`Hand back`); only legacy non-direct, non-teammate chats render the separate `CloudComputerEntry` (`Browser` + status) beside the title.
- `chrome-names`: nothing in the app names where Atlas browses as the cloud computer: the side
  pane is `complementary "Atlas's browser"`, the fallback working line for browsing (`is using its
  browser`) displays as `Using its browser` (with animated dots) and `aria-label="Atlas is using
  its browser"`, an ask card's top line names `Atlas's browser`, and a chat reopened after launch
  never shows `Cloud computer` on its entry first. On a Mac, Connectors has no `Browsing through
  this Mac` tile. Status lines are owned by `StatusLineDirector` (async side-model authoring;
  `SetStatus` no longer exists), and once an authored status line is published, starting a browser
  tool keeps that authored line rather than replacing it with the fallback — asking the main model
  not to set a status has no effect. Driven 2026-12-07 on Linux, live model, Atlas's Chrome's
  service started by hand with a `--no-sandbox` Chrome: runs `2026-12-07-19-14-48-2499712`
  and `2026-12-07-19-16-27-2518195`; on main, run `2026-12-07-19-17-32-2526009` read
  `complementary "Screen"` and `On its cloud computer`.
- `chrome-live`: opened in the side pane, the pane is a plain browser on the task's page, live:
  `tablist "Tabs"` (`Close <tab>`, `New tab`), `toolbar "Browser"` with `Back`, `Forward`, `Reload`, `textbox "Address"` (enabled/editable whenever idle and auto-acquiring control via `takeOver` before acting), `Copy address`, media controls, and when held `Find in page` and zoom buttons (`Zoom out`/`Reset zoom`/`Zoom in`), plus in-pane JS dialogs, file-upload modal, `Downloads` strip, and `Page actions` context menu. The page fills the pane to its foot at a readable size (laid out at the pane's size between Atlas's steps), and the foot reads `Press Take over to click inside the page.` with `Open in a window`. Pressing `Take over` makes it the user's with no restart: the
  header key reads `Hand back`, the foot `You have Atlas's browser. Atlas waits until you press
  Hand back.`, the bar's keys work
  (`click button Back --exact --in toolbar:Browser`, since the page has a `Back` of its own; `fill
  textbox Address <host/path>`, then `press Enter`), and presses, keys, typed and composed text,
  paste and copy reach the page (copy lands on the system clipboard). A press while Atlas is
  browsing takes nothing and says `Atlas is browsing. Press Take over to use the page.` `Hand back`
  gives Atlas the same page and tab. While the pane watches, the task's Chrome stays up to 10 idle
  minutes after its run ends. Opened after the Chrome closed, the pane starts it again on its last
  page and form; only a Chrome with nothing to reopen says `Atlas's browser is closed. It opens
  again when Atlas browses.`, and one Atlas is browsing in right now (the chat's entry lit)
  that hasn't started yet says `Opening Atlas's browser…`. Either way the foot offers no click.
  An address the bar won't open (this computer's own, a private one, or not a web address) says
  `Atlas's browser can't open that address` under the bar, keeps what was typed, and the page
  stays.
- `chrome-browser`: the plain-browser look. Driven 2026-12-07 on a Linux host's virtual screen
  (`Xvfb :183`), live model, the service started by hand as below. Before, on #262's head
  `e875167dd`, run `2026-12-07-21-19-28-376429`: the page small in a black letterbox with `Show
  Atlas's browser`, and a minute after the answer a black box saying it is closed. After, run
  `2026-12-07-21-37-15-803814`: watching fills the pane; with the pane open Atlas clicked
  `Checkboxes` on `the-internet.herokuapp.com` and read the heading, the address following; held,
  `Back` and `Forward` moved between the two pages, a typed `httpbin.org/forms/post` opened it, a
  number typed in the picture was read back by Atlas after `Hand back`; `Open in a window` opened
  `httpbin.org/forms/post - Google Chrome for Testing` (`xwininfo`), gone after `Hand back`; the
  pane closed, the task's Chrome closed 65 s later, and the pane reopened on the page with the
  typed number. Run `2026-12-07-22-07-56-1610499`: a pane opened at once on a chat whose Chrome
  had closed showed the page live from the first look; with the pane open and a task running, the
  task's Chrome killed (`pkill -f 'atlas-chrome/tasks/.*browser-profile'`), the page area said
  `Opening Atlas's browser…`, then the page came back and Atlas finished. Run
  `2026-12-07-23-25-27-2760020`, after the review's fixes: the pane closed and opened again from
  the entry 0.6 s into Atlas's 20-second `WaitForPage` showed the page 1.3 s later (the wait's
  start and end read from the profile's `messages`); during a non-browsing essay, the task's
  Chrome killed, the pane said closed, not `Opening…`; held, `http://127.0.0.1:<the service's
  port>/` typed in the bar said it can't open that address and the form stayed.
- `chrome-closed-window`: the user closing a window they took over hands back instead: on
  Linux and Windows that Chrome exits; on a Mac the driver opens a tab in a minimised window and
  the service closes that Chrome; either way no new window shows and no Chrome is left for the
  task (a Hand back with the closed ending).
- `chrome-rerun`: running the installer again keeps `atlas-chrome/` (its sign-ins) and its key.
- `chrome-gives-back`: within a minute of a run letting go of the browser its task's Chrome
  closes (after 10 idle minutes instead while the Screen watches that task), any other after 10
  idle minutes, and a closed one's caches go with it, so an idle Atlas
  runs no Chrome; the next web ask starts one with the saved sign-ins and the task's profile, on
  its last page with what its form held. A page a Secure Form waits on keeps its Chrome until the
  form is filled.
- `chrome-gone`: a rerun once the service's Chrome is gone (Google Chrome removed) exits 10, stops and
  removes `atlas-chrome.service` and leaves `config.yaml` at `atlas_chrome: null`; the key and
  `atlas-chrome/` stay, and a rerun with Chrome back sets the service up again.

## Drive

Only in a throwaway place, as the First launch recipe ([Onboarding and
takeovers](./onboarding-and-takeovers.md)) runs: a container with systemd, a user of its own,
`--network host`, and the host's virtual screen (`DISPLAY`), so a shown window has somewhere to
open. The live model needs the developer's Claude plan lent in. Then: `up --first-launch`,
`Get started`, `wait button Next --exact --timeout 600000`, `Next`, then on `Choose your AI` click
`Continue` on the signed-in `Claude` row (or `Configure` to pick a model/effort) and confirm with
`I understand, use Claude`. If mail offers appear, `Skip for now` (or `Continue`); on Linux
onboarding then finishes automatically (no `Open Atlas` button unless finishing fails), while on a
Mac `Let Atlas in on this Mac.` shows `Skip for now` until all required grants are granted (then
`Open Atlas`).

- Search: `click button "Start a new chat" --exact`, `fill textbox "Message Atlas" "Search the web for the
  latest news about Anthropic"`, `press Enter`, then wait for the answer; the engine's journal has
  the line above and no search key.
- The card: in a new chat, "Open https://httpbin.org/forms/post in your browser, put Proof Test as
  the customer name, and click Submit order." A `browser.send` card waits (`sqlite3 -readonly
  <home>/atlas.db "select kind, status from approvals order by rowid desc limit 1"`); httpbin's
  test form reads as an order, so it offers `Discard` and `Send it myself`. Discard it.
- Live: open the pane if closed via `button "Toggle chat panel"` › `tab "Browser"` (the side pane offers to open automatically on `ready` unless already closed in that session). In a new
  chat, "Open https://httpbin.org/forms/post in your browser. Then hand the browser over to me so
  I can type my phone number into the Telephone field myself. Wait until I hand it back, then tell
  me exactly what the Telephone field says." The ask card `Atlas needs you for a step only you can
  do` shows and the pane draws the form. Press `Take over` first (clicking the canvas while idle no longer takes over), then click a spot on the canvas (Playwright over the app's DevTools
  port: `getByRole("complementary").locator("canvas")`) and
  `keyboard.type` a number in Telephone, `click button "Hand back" --exact`; Atlas answers
  with the number exactly. Paste: put text on the clipboard (`xclip -selection clipboard`), press
  a field, `Control+V`. Copy: `Control+A`, `Control+C`, then `xclip -o -selection clipboard`.
- Show: `click button "Open in a window" --exact`, then `DISPLAY=<the screen> xwininfo -root
  -tree` lists `<page> - Google Chrome…` whose class names the task's profile under
  `atlas-chrome/tasks/`; `ffmpeg -f x11grab` in the container pictures it with the page as its
  only tab, and the pane says the watching line with `Take over` still offered. `click button
  "Take over" --exact` keeps the window; type there, then `click button "Hand back" --exact`: the
  window is gone and the pane draws the page with what was typed.
- Driven 2026-12-07 on a Linux host's virtual screen, live model, the service started by hand with
  `--chrome` pointing at a wrapper that adds `--no-sandbox` (this host's AppArmor blocks Chrome's
  sandbox). Before, run `2026-12-07-12-24-35-1189342`: no picture, `Atlas's Chrome runs hidden on
  this computer.`, and Show opened a window with a blank `Starting agent` tab in front. After,
  runs `2026-12-07-13-42-27-2823258` (watch, take over, typing with `café 東京`, paste, copy; it
  found the blank tabs and the close right after Hand back, since fixed) and
  `2026-12-07-14-49-09-3490929` (the ask, typed number read back by Atlas, Show on the page alone).
  A chat's next message carries on in its previous message's Chrome (ADR 2026-12-07, a chat's
  next message carries on in its Chrome): Atlas fills a form, Show Atlas's browser (the window
  shows what Atlas typed), type in the window, Hand back (the pane stays live), then a new
  message reads the form back. Before: runs `2026-12-07-16-05-20-4123523` and
  `2026-12-07-16-07-33-4137457` (empty window, `closed` after Hand back, the next message on
  about:blank). After: runs `2026-12-07-16-18-37-215002` (window and Hand back only) and
  `2026-12-07-16-45-18-464248` (all of it: Atlas read back `Proof Test` and the number typed in
  the window, and a new chat's Chrome was its own, on about:blank).
- Closed Screen: Atlas fills Customer name and Telephone, `click button "Close" --exact` on the
  pane, wait until no Chrome runs on `atlas-chrome/tasks/` (`pgrep -f -- --user-data-dir=…`),
  then a new message asks what the two fields hold; Atlas reads both back. Before: runs
  `2026-12-07-17-10-55-600891` and `2026-12-07-17-15-39-659045` (both fields empty). After:
  runs `2026-12-07-17-25-36-912030` and `2026-12-07-17-28-21-948640` (11 Chrome processes, then
  none, then both values read back).
- Closed window: with Atlas's form open in a window from `Open in a window` and taken over
  there (`Take over`), the user closes it (`xdotool windowactivate`, then `ctrl+shift+w`). Within
  6 s the pane says `Atlas's browser is closed. It opens again when Atlas browses.` with `Take
  over`, `rpc screen.state` reads top-level `holder` `"atlas"` (`computer.held_by` `"atlas"`), and no Chrome runs on that task's profile then
  or 30 s later. A watched window closed the same way (no Take over) only hides it: nothing is
  handed back (#258).
- Again on the branch rebased onto #251 as it builds on #227, a web step opening no pane, so each
  case opened it from the chat's `Atlas's browser` entry. Before, on #251's head, run
  `2026-12-07-20-24-31-3608110`: no picture, `Atlas's browser runs hidden on this computer.`
  After, run `2026-12-07-20-26-20-3648932` (the pane draws the page live; a press takes over;
  typing, paste and copy reach the page; after Hand back Atlas read all three back; then the
  ask: the card's Take over opened the pane, a typed number was read back), run
  `2026-12-07-20-45-10-4013080` (Show keeps the form, typing in the window, the pane live after
  Hand back with the window open, the next message reads both fields, another chat on
  about:blank, then the closed window above) and run `2026-12-07-20-49-17-4092097` (the closed
  Screen: 11 Chrome processes, then none, both values read back).
- Popup: have Atlas open `https://the-internet.herokuapp.com/windows` (its `Click Here` opens a
  new tab, `target=_blank`) with the pane opened from the chat's `Atlas's browser` entry, `Take over`, and press `Click Here` on the
  picture: the pane shows `New Window`. Close that tab (`/json/close/<id>` on the task's Chrome,
  its port in the profile's `DevToolsActivePort`), and the pane shows the opener again. Press
  `Click Here` again, `Hand back`, then ask Atlas, without opening or switching anything, for its
  page's address and heading: `https://the-internet.herokuapp.com/windows/new`, `New Window`.
  Driven 2026-12-07 on a Linux host's virtual screen, live model, the service started by hand as
  above: run `2026-12-07-18-15-47-1667529` (`popup/*.png`).
- Rerun: have Atlas open `https://httpbin.org/cookies/set?atlas_proof=kept`, take a digest of
  `atlas-chrome/sign-ins/` and `credentials/atlas-chrome.key` (never their contents), run the
  installed `scripts/install.sh --no-app --machine` with the run's `ATLAS_HOME`, and the digests
  match.

- Gives back: no model needed. As the installed user, ask the service itself (`127.0.0.1:8791`,
  the key in `credentials/atlas-chrome.key`, never printed) as the engine does: `/tasks/claim`,
  `/browser/navigate`, and `/browser/release` as a run ends; one task opens
  `https://httpbin.org/cookies/set?atlas_proof=kept`, one is never released. Count the processes
  under Chrome's folder (`ps -u <user> -o rss=,args=`) and `du -sm atlas-chrome/tasks`: two
  minutes on only the unreleased task's Chrome is left, eleven minutes on none. A new task opening
  `https://httpbin.org/cookies` reads `atlas_proof: kept`, and its Chrome goes a minute after its
  release.

- Plain page reads (`chrome-plain-pages`, scripted, no installer): `infra/verify-linux/verify up --fixture productivity`, `fixture free-search` (`free_search.py`: the pretend cloud computer stands in for Atlas's Chrome, DuckDuckGo's results page and a synthetic Northwind pricing page the plain request reaches), `click button "Start a new chat" --exact`, ask `Search the web for Northwind's partner pricing`, and see `The team tier is $42 a seat a month from January.` Because `WebSearch` and `WebFetch` run on an isolated `:web-search` background session and are not screen-showing steps, a search/fetch-only chat shows no `Atlas's browser` entry beside its title (no pane, no `Awake`). `fixture evidence` shows the browser asked only `/browser/navigate` and `/browser/find` (the search), and the WebFetch answer's page names `a plain web request`; on the start branch the same chat also asks `/browser/navigate` and `/browser/read` for the page. Driven 2026-12-07, run `2026-12-07-10-02-56-35` (after) against `2026-12-07-09-55-05-35` (start branch), `free-search/answer.png`. Each `fixture free-search` queues one chat's answers: a second chat asked without it ends `Didn't finish`.

## Gotchas

- Pages on loopback and private addresses are refused by design: a test page must be public
  (httpbin's).
- On a Linux host that restricts unprivileged user namespaces (Ubuntu 24.04 and later, and a
  container on one), the fetched Chrome for Testing aborts at start (code -6) and every browser
  call fails as a server error. Give its `chrome_sandbox` to root with the setuid bit, as
  `chrome-sandbox` beside `chrome`, as the container's root, then restart `atlas-chrome.service`;
  that step is the test machine's, not the product's.
- For Atlas's Chrome (`picture === "page"`), the pane renders a live tab strip and browser bar
  whose address (`textbox "Address"`) updates live from `PageShown` frames as the user navigates or
  opens popups (the static header line above the picture is only rendered for the cloud computer).
- Opening the pane after a task's Chrome has closed restarts Chrome headless on its saved page and
  form; it only reports `Atlas's browser is closed. It opens again when Atlas browses.` when there
  is no saved page to reopen (or when capacity is full / memory is low).
- A container without `unzip` unpacks the fetched Chrome with Atlas's own Python.
- "Search or ask" from a chat may open an earlier chat of the same title, whose `Good answer`
  button already shows: start each question with `New chat`.
- Show, Hand back and the next web ask after `chrome-gives-back` closed Chrome restart it on the
  same address and carry the tab's form across, but never a password, a file or a value a private
  fill typed: those fields show empty after any of them.

On a Mac without the installer: `up`, `ATLAS_HOME=<run home> .venv/bin/atlas chrome set-up --port
<free port>`, start `cloud_computer/.venv/bin/cloud-computer serve --this-computer --data-dir
<home>/atlas-chrome --key-hash-file <home>/atlas-chrome/key.sha256 --port <that port> --chrome
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"`, `restart engine`, and Settings ›
Models › Language › under `Subscriptions`, expand `Claude` and click `Connect` (or `Save` if
already active; `Use it` only appears for an already-signed-in Atlas-only account). Close the shown window as the user does by closing
its tabs over its own debugging port (`DevToolsActivePort` in the task's `browser-profile`,
`/json/close/<id>`), and picture only that window (`screencapture -l <window id>`), never the
whole screen. `chrome-entry`, `chrome-show` and the closed window driven 2026-12-07 this way:
runs `2026-12-06-20-43-01-98665` (main) and `2026-12-06-21-04-40-41229` (after).

In the Linux verify container, off the developer's screen: `infra/verify-linux/verify up`, then
in it (`verify exec`) Playwright's Chromium (`node desktop/node_modules/playwright-core/cli.js
install chromium`, behind a wrapper adding `--no-sandbox`, as the container runs as root), the
service from `cloud_computer` synced into its own environment (`UV_PROJECT_ENVIRONMENT` outside
the engine's), `atlas chrome set-up`, and an engine on the run's port whose scripted model hands
each chat one `OpenUrl` of `https://example.com/` to the computerUse Subagent (scripted: real
engine, service, Chrome and UI). There Chrome quits as its last window closes, as on Linux and
Windows, so closing every page over its debugging port is the user closing the window.
`chrome-entry`, `chrome-show` and the closed window driven 2026-12-07 this way: runs
`2026-12-07-10-00-15-35` (main) and `2026-12-07-10-25-45-34` (after).

`chrome-show`, `chrome-take-over` and `chrome-held-from-before` driven 2026-12-08 the same way,
with the scripted fixture's helper asked to open a page "slowly" (it waits 20 s on the page twice,
reading it after each) so Show, the minimise (`xdotool windowminimize`) and Take over land while
it works, and `pkill -9` of the service and its Chrome, then the service and `restart engine`,
for the hold from before: runs `2026-12-07-19-27-50-35` (main) and `2026-12-07-19-43-20-35`
(after).

`chrome-gives-back` driven 2026-12-01 in the Tester's systemd container with Google
Chrome, the app on run `2026-12-01-03-04-22-7647`; main kept 48 processes (4.1 GB summed RSS) and
every profile for the eleven minutes.

Driven 2026-11-30, run `2026-11-30-10-45-00-117` (after) against main's run
`2026-11-30-09-12-14-130` (before): every case above, on Linux in a systemd container, live model
on the Claude plan. Not driven: a Mac (launchd, Google Chrome's window coming to the front, a
residential address).
