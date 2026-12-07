# A self-hosted Atlas browses in its own Chrome on the user's computer

Status: accepted (2026-11-30, ESO-621).

A Self-hosted Atlas had no browser unless the user added the Docker cloud computer by hand
(`docs/adr/2026-11-28-a-self-hosted-atlas-runs-its-cloud-computer-in-docker.md`), and its
WebSearch and WebFetch need a Tavily key a self-hoster won't have. So it couldn't look anything up.
Now it gets **Atlas's Chrome**: a Chrome of its own on the user's computer, headless, on a profile
of its own under the profile folder, driven by the same browser tools and the same action decision
as the cloud computer's Chrome. Hosted Atlas is unchanged.

## Why this flips here and only here

Hosted Atlas chose a cloud computer over the user's own browser for two reasons: a laptop closes,
and Old Atlas's hidden headless Chrome was stopped by Cloudflare
(`docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md`). The Mac route
turned down driving the user's real Chrome because it puts Atlas's clicks on the user's screen
and profile (`docs/adr/2026-10-24-a-mac-may-carry-its-cloud-computers-browsing.md`).

On a Self-hosted Atlas the user's computer already is Atlas's computer: the engine runs there and
stops when it sleeps, so a browser there loses nothing the engine still has. Atlas's Chrome is
never the user's own Chrome: it has its own profile, never touches theirs, and stays hidden unless
the user asks to see it. And the hidden Chrome no longer announces itself: it sends Chrome's
ordinary user agent, not `HeadlessChrome`, which in our trial was the difference between
DuckDuckGo's and Brave's bot walls and their results. Where a cloud computer is set, it still wins.

## Decision

- **Where Atlas browses is one of three**: its cloud computer, Atlas's Chrome, or none
  (`where_atlas_browses()`). The profile's `config.yaml` names Atlas's Chrome as `atlas_chrome:`
  with its key in the profile's credentials, as it names a cloud computer. Browser tools are
  offered on either; Shell, files, the Screen's recordings and coding jobs only on a cloud
  computer, but for coding jobs on the user's Mac, which need none (corrected 3 Dec 2026:
  `docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md`).
  The desktop hears which (`browser` on `computer.update` and `screen.state`).
- **It is the cloud computer's own service, run natively and browser only**
  (`cloud-computer serve --this-computer`). The engine reaches it with the cloud computer's client
  on 127.0.0.1 with a key, so every browser tool, the wire contract (`cloud_computer/wire.json`)
  and the action decision are reused with no fork. The service refuses every route that isn't the
  browser's (terminal, files, coding, repositories, the virtual screen), so nothing in the engine
  can run a command on the user's computer through it (corrected 7 Dec 2026: its Screen route
  serves a picture of the task's page:
  `docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md`).
- **The browsing proxy keeps its pages off the user's network.** Loopback goes through the proxy
  too, so a page can't reach the engine or anything else on the computer. Private and LAN
  addresses are refused unless the service is started with `--allow-private-networks`; cloud
  metadata addresses always are.
- **Chrome is the user's Google Chrome on a Mac**, with Atlas's own `--user-data-dir`, for a real
  fingerprint; else the host's Chrome or Chromium on Linux; else Chrome for Testing 158.0.8127.88,
  which the installer fetches and checks by SHA-256. The installer names the one it chose to the
  service (`--chrome`), so the service never picks another.
- **Chrome's sandbox is never turned off (ESO-652).** Ubuntu 23.10 and later let only a program
  its AppArmor names make an unprivileged user namespace, which the sandbox needs
  (`kernel.apparmor_restrict_unprivileged_userns=1`), so Chrome for Testing aborts there ("No
  usable sandbox!"). Ubuntu names Google Chrome's own package, which also brings a setuid sandbox.
  So where that setting is 1 the installer tries each installed Chrome once, headless with its
  sandbox on, and uses the first that starts. With none it fetches nothing and exits 10, saying in
  plain words, in the terminal and on the app's first-launch screen, to install Google Chrome with
  one command (`sudo apt install` of Google's `.deb`), then run it again (the app's Try again).
  The rerun picks Google Chrome up. Ubuntu's Chromium is never used: it is a snap
  (`chromium-browser` a script that runs it), and a snap can't write the profile in the hidden
  `~/.atlas`.
- **Headless always; Take over shows it.** Atlas never opens a window while it works, in a chat or
  in work nobody watches. The user's Take over (RequestTakeOver's card, or the Screen's Take
  over) restarts that task's Chrome visible on the same page, so the user can sign in to a site;
  Hand back hides it again. The Screen's "Show Atlas's browser" shows it the same way for the user
  to watch while Atlas keeps it (amended 2026-12-08:
  `docs/adr/2026-12-08-showing-atlass-browser-lets-the-user-watch.md`). The saved sign-ins store carries what they signed
  in to every later browser. The Screen shows no picture of Atlas's Chrome: it says where the
  browser is and offers to show it. (Amended 2026-12-07.) Closing that window is a Hand back too,
  with the closed ending, which the engine ends itself once the service holds the browser again,
  so it needs no app on the chat, and the shown window's tabs sit in a tab group named Atlas, through a
  small extension of Atlas's own, so it never passes for the user's own Chrome. The chat names it
  `Atlas's browser`, with no stage, and its updates open no side pane: there is no picture to
  show, and the cloud computer's words (`Cloud computer · Awake`) read as a machine waking for a
  plain web search. (Amended again 2026-12-07, superseding "shows no picture" and "no picture to
  show" above: the Screen, once the user opens it from the chat's entry, shows the task's page
  live, and Take over happens in it, restarting nothing; only Show Atlas's browser opens the
  window, the watch-only window of the 2026-12-08 amendment above, which wins where the two
  differ. A Take over of that window keeps it. A web step still opens no pane; closing a window the
  user took over still hands back with no Chrome left, and closing a watched one only hides it; a
  Hand back pressed while the window is open starts the hidden Chrome again on the same page and
  form, so the Screen stays live:
  `docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md`.)
- **Web search without a key goes through the browser.** With a Tavily key, WebSearch and WebFetch
  use Tavily as before. Without one, on Atlas's Chrome, WebSearch reads DuckDuckGo's HTML results
  page and WebFetch opens the page and reads it as Markdown. A cloud computer's profile is
  offered them with the key alone, as it always was. (Amended 2026-12-07: WebFetch tries a plain
  request first, and the user can pick a search provider of their own;
  `2026-12-07-a-self-hosted-atlas-picks-its-web-search-and-reads-pages-plainly-first.md`.)
- **The installer sets it up as a second service** (launchd `ai.esoteria.atlas.chrome`, systemd
  `atlas-chrome.service`) before the engine starts. A rerun keeps its profile and key; only
  `--uninstall --remove-data` deletes them. `--no-browser` leaves it out.

## Considered options

- **The engine drives a local Chrome over CDP itself.** Reading a page took 70 lines, but the
  browser tools rest on what the service already does in about 13,000: element references,
  clicks and typing with action evidence, private fills, challenges, the saved sign-ins, site
  holds, tabs and downloads. The engine would fork that or import a project its layers keep apart,
  and it had no proxy, so its page reached loopback.
- **Where AppArmor restricts user namespaces (ESO-652):** an AppArmor profile for Atlas's Chrome
  for Testing, as Chromium's docs suggest for developer builds, needs root, and since that Chrome
  lives in a folder the user writes, anything named `chrome` there would get past the restriction.
  Installing Chrome for Testing's own `chrome_sandbox` setuid root started it sandboxed in our
  trial, but needs root too, a setuid binary Atlas places and keeps in step with each Chrome.
  Turning the setting off weakens the whole computer, and `--no-sandbox` (Hermes Agent's fallback)
  browses untrusted pages unsandboxed. Google Chrome needs root once as well, through the user's
  own `sudo apt install`, but it is a package Ubuntu already allows and apt keeps up to date.
- **Copy the user's own Chrome profile**, as Hermes Agent's real-profile mode does. It would bring
  their sign-ins, and with them every cookie of every site they use. Atlas's Chrome starts empty
  and the user signs in only where Atlas should go.
- **The Docker cloud computer by default.** Docker isn't on most Macs, needs a privileged
  container, and a self-hoster would install it only for a browser.

## Consequences

- **A browser there is only as awake as the computer.** A Routine or Wake-up while the Mac sleeps
  doesn't run, as the engine's own work doesn't.
- **Sites see the user's own address**, residential and familiar, but also theirs: a site that
  bans Atlas's browsing bans the user's address.
- **On Ubuntu 23.10 and later with no Google Chrome, Atlas can't browse until the user installs
  it**, which takes their `sudo` once. The command fetches Google's x86-64 package; Chrome for
  Testing has no ARM64 Linux build, and there the installer says how to get Chromium or Google
  Chrome on that distribution, and in a container which settings let Chrome's sandbox start
  (`docs/adr/2026-12-03-a-self-hosted-atlas-runs-without-systemd.md`).
- **Take over restarts Chrome on the same address**, visible, and Hand back hidden again, so what
  Atlas typed into a form doesn't carry into the window; a website card the user sends themselves
  starts from an empty form (corrected 7 Dec 2026: Take over in the Screen keeps the page as it
  is, and Show Atlas's browser and a Hand back from its open window restart it with the form
  carried across, less passwords, files and what a private fill typed:
  `docs/adr/2026-12-07-the-screen-shows-atlas-chrome-live-and-take-over-happens-in-it.md`).
- **If only Atlas's Chrome fails to start, the installer exits 10 and a first launch counts it as
  done**, so the user isn't held on the setup screen over the browser: the screen shows the
  installer's words for why (and the command, when one fixes it) with Try again beside Next, and
  Atlas then says in a chat that it can't browse. On Linux the installer starts the Chrome it
  chose once, headless with its sandbox on, before it sets up the service: one that can't start
  ends the install with exit 10 and the line Chrome stopped on, or the Google Chrome words when its
  sandbox stopped it (ESO-686). One that can't load its libraries (a bare server or container)
  gets, on Debian and Ubuntu, the apt command for the packages Chrome for Testing needs under that
  release's names (renamed for 64-bit time from Debian 13 and Ubuntu 24.04), and elsewhere the
  libraries `ldd` finds missing, to look for in the system's packages. On a Mac it checks only that the service answers. A Chrome that
  can't start later, at a page Atlas asks for, is refused by the service (424) in words that name
  Atlas's Chrome, never as a server error; on Linux they add that running the install command
  again says what to fix. A rerun that fails to set Atlas's Chrome up, when the Chrome an earlier
  run's service names can no longer run either (gone, or on Linux it no longer starts; Google
  Chrome removed since), stops and removes that service and runs `atlas chrome off`, so the
  engine browses nowhere, as after a first install whose Chrome failed, rather than at a service
  serving from a Chrome that's gone (ESO-752). A failure that leaves the earlier Chrome able to
  run (a download or a set-up that failed this once, or a service this run set up that was slow
  to answer, a fresh install's included) keeps its service for systemd or launchd to retry; the
  check reads the Chrome the service names once the run has failed. `--no-browser` runs `atlas
  chrome off` too, with a service to remove or none. The profile and its key stay, and a rerun once Chrome
  works brings it back.
- **Each user on a computer has a Chrome of their own on a port of their own.** Atlas's Chrome
  listens on 127.0.0.1:8791 unless something other than this profile's own Chrome answers there
  (another user's Atlas, whose Chrome refuses this profile's key); then the installer takes the
  next port that is free or this profile's, says so, remembers it in its settings, and `atlas
  chrome set-up --port` writes it into the profile. The installer counts the service as up only
  when `/activity` answers this profile's key, so another user's Chrome is never taken for it
  (ESO-749). Refusing a second user's Chrome was the other way; it would leave that user with no
  browser for no reason of their own.
- **Not proven yet on a real Mac:** launchd's second service, Google Chrome's window coming to the
  front on Take over, and a Mac's residential address with DuckDuckGo.
