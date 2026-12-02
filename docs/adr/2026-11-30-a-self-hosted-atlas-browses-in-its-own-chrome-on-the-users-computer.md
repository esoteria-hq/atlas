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
  computer. The desktop hears which (`browser` on `computer.update` and `screen.state`).
- **It is the cloud computer's own service, run natively and browser only**
  (`cloud-computer serve --this-computer`). The engine reaches it with the cloud computer's client
  on 127.0.0.1 with a key, so every browser tool, the wire contract (`cloud_computer/wire.json`)
  and the action decision are reused with no fork. The service refuses every route that isn't the
  browser's (terminal, files, coding, repositories, the virtual screen), so nothing in the engine
  can run a command on the user's computer through it.
- **The browsing proxy keeps its pages off the user's network.** Loopback goes through the proxy
  too, so a page can't reach the engine or anything else on the computer. Private and LAN
  addresses are refused unless the service is started with `--allow-private-networks`; cloud
  metadata addresses always are.
- **Chrome is the user's Google Chrome on a Mac**, with Atlas's own `--user-data-dir`, for a real
  fingerprint; else the host's Chrome or Chromium on Linux; else Chrome for Testing 158.0.8127.88,
  which the installer fetches and checks by SHA-256.
- **Headless always; Take over shows it.** Atlas never opens a window while it works, in a chat or
  in work nobody watches. The user's Take over (RequestTakeOver's card, or the Screen's "Show
  Atlas's browser") restarts that task's Chrome visible on the same page, so the user can sign in
  to a site or watch; Hand back hides it again. The saved sign-ins store carries what they signed
  in to every later browser. The Screen shows no picture of Atlas's Chrome: it says where the
  browser is and offers to show it.
- **Web search without a key goes through the browser.** With a Tavily key, WebSearch and WebFetch
  use Tavily as before. Without one, on Atlas's Chrome, WebSearch reads DuckDuckGo's HTML results
  page and WebFetch opens the page and reads it as Markdown. A cloud computer's profile is
  offered them with the key alone, as it always was.
- **The installer sets it up as a second service** (launchd `ai.esoteria.atlas.chrome`, systemd
  `atlas-chrome.service`) before the engine starts. A rerun keeps its profile and key; only
  `--uninstall --remove-data` deletes them. `--no-browser` leaves it out.

## Considered options

- **The engine drives a local Chrome over CDP itself.** Reading a page took 70 lines, but the
  browser tools rest on what the service already does in about 13,000: element references,
  clicks and typing with action evidence, private fills, challenges, the saved sign-ins, site
  holds, tabs and downloads. The engine would fork that or import a project its layers keep apart,
  and it had no proxy, so its page reached loopback.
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
- **The fetched Chrome for Testing may not start on Linux where unprivileged user namespaces are
  restricted** (Ubuntu 24.04 and later), which Chrome's sandbox needs; the distribution's own
  Chrome or Chromium handles it.
- **Take over restarts Chrome on the same address**, visible, and Hand back hidden again, so what
  Atlas typed into a form doesn't carry into the window; a website card the user sends themselves
  starts from an empty form.
- **If only Atlas's Chrome fails to start, the installer exits 10 and a first launch counts it as
  done**, so the user isn't held on the setup screen over the browser; Atlas then says in a chat
  that it can't browse. A Chrome that can't start reads to Atlas as a server error.
- **Not proven yet on a real Mac:** launchd's second service, Google Chrome's window coming to the
  front on Take over, and a Mac's residential address with DuckDuckGo.
