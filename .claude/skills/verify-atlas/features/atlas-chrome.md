# Atlas's Chrome

A Self-hosted Atlas with no cloud computer browses in Atlas's Chrome: a Chrome of its own on the
user's computer, hidden while it works, on a profile under the profile folder
(`atlas-chrome/`), run by the installer as a second service (`atlas-chrome.service`, or launchd's
`ai.esoteria.atlas.chrome`). The same browser tools, cards and Take over drive it; with no Tavily
key, WebSearch and WebFetch go through it.

## Sub-features

- `chrome-installed`: the installer sets it up before the engine; `config.yaml` names
  `atlas_chrome: http://127.0.0.1:8791`.
- `chrome-search`: with no search key, WebSearch reads DuckDuckGo's results in Atlas's Chrome; the
  engine logs `a web search went through Atlas's Chrome: <n> results`.
- `chrome-card`: an input that sends a form waits on its website card, as on the cloud computer.
- `chrome-show`: the Screen draws no picture, says `Atlas's browser runs hidden on this computer.`
  and offers `Show Atlas's browser`; pressed, a visible Chrome window opens on the same page,
  with no Chrome warning bar ("unsupported command-line flag") above it, and the pane says `Atlas's browser is open in its own window. Atlas waits until you hand back.`;
  `Hand back` closes it.
- `chrome-rerun`: running the installer again keeps `atlas-chrome/` (its sign-ins) and its key.

## Drive

Only in a throwaway place, as the First launch recipe ([Onboarding and
takeovers](./onboarding-and-takeovers.md)) runs: a container with systemd, a user of its own,
`--network host`, and the host's virtual screen (`DISPLAY`), so a shown window has somewhere to
open. The live model needs the developer's Claude plan lent in. Then: `up --first-launch`,
Skip, On this Mac, `wait button Next --exact --timeout 600000`, Next, `Use it` on My Claude plan,
`Open Atlas`.

- Search: `click button "New chat" --exact`, `fill textbox "Message Atlas" "Search the web for the
  latest news about Anthropic"`, `press Enter`, then wait for the answer; the engine's journal has
  the line above and no search key.
- The card: in a new chat, "Open https://httpbin.org/forms/post in your browser, put Proof Test as
  the customer name, and click Submit order." A `browser.send` card waits (`sqlite3 -readonly
  <home>/atlas.db "select kind, status from approvals order by rowid desc limit 1"`); httpbin's
  test form reads as an order, so it offers `Discard` and `Send it myself`. Discard it.
- Show: `click button "Show Atlas's browser" --exact`, then `DISPLAY=<the screen> xwininfo -root
  -tree` lists `<page> - Google Chrome…` whose class names the task's profile under
  `atlas-chrome/tasks/`; `ffmpeg -f x11grab` in the container pictures it. `click button "Hand
  back" --exact`, and the window is gone.
- Rerun: have Atlas open `https://httpbin.org/cookies/set?atlas_proof=kept`, take a digest of
  `atlas-chrome/sign-ins/` and `credentials/atlas-chrome.key` (never their contents), run the
  installed `scripts/install.sh --no-app --machine` with the run's `ATLAS_HOME`, and the digests
  match.

## Gotchas

- Pages on loopback and private addresses are refused by design: a test page must be public
  (httpbin's).
- On a Linux host that restricts unprivileged user namespaces (Ubuntu 24.04 and later, and a
  container on one), the fetched Chrome for Testing aborts at start (code -6) and every browser
  call fails as a server error. Give its `chrome_sandbox` to root with the setuid bit, as
  `chrome-sandbox` beside `chrome`, as the container's root, then restart `atlas-chrome.service`;
  that step is the test machine's, not the product's.
- A container without `unzip` unpacks the fetched Chrome with Atlas's own Python.
- "Search or ask" from a chat may open an earlier chat of the same title, whose `Good answer`
  button already shows: start each question with `New chat`.
- Take over and Hand back restart Chrome on the same address, so a form Atlas filled shows empty
  in the window.

Driven 2026-11-30, run `2026-11-30-10-45-00-117` (ESO-621, after) against main's run
`2026-11-30-09-12-14-130` (before): every case above, on Linux in a systemd container, live model
on the Claude plan. Not driven: a Mac (launchd, Google Chrome's window coming to the front, a
residential address).
