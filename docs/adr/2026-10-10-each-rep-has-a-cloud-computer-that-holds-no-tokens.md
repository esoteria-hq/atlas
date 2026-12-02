# Each rep has a cloud computer that holds none of their tokens

**Status:** narrowed by `docs/adr/2026-10-29-the-cloud-computer-may-hold-the-users-command-line-logins.md` (CLI logins the user sets up), `docs/adr/2026-10-29-sign-ins-are-saved-once-for-every-task.md` (sessions shared across tasks) and `docs/adr/2026-11-02-the-cloud-computers-commands-get-the-users-secrets.md` (secrets the user saves, given to each command).

Atlas reaches apps with no connection (Sales Navigator, portals, registries) through a browser,
and works on files in a terminal. Both run on the rep's cloud computer: a small AWS machine of its
own, one per rep, separate from the server. It holds none of Atlas's keys, none of the rep's
connection tokens, and neither their database nor their memory. The rep's profile drives it over
one authenticated channel. Its Screen reaches the desktop through the gateway on the rep's own
token. The browser opens strangers' websites all day, which makes it the part of Atlas most likely
to be attacked. On its own machine, a break-in reaches one rep's site logins and nothing else: no
mail, no other rep.

Because the cloud computer holds no tokens, a shell on it can't send mail behind a card's back.
That is the reason `docs/adr/2026-10-09-google-and-microsoft-through-their-own-apis.md` gives for
refusing a terminal, and it doesn't hold here. The engine itself still has no terminal.

## Considered options

- **Inside the rep's profile on the server.** Rejected: anything running there can read the
  server's API keys and the rep's tokens, and Chrome's own sandbox fights the profile's hardening.
- **A container per rep on the server, or on one shared second server.** Rejected: a browser
  escape lands next to every rep's mail, or next to every other rep's site logins.
- **A hosted browser (Browser Use Cloud, Kernel, Browserbase).** Rejected:
  - the rep's logins live with a vendor;
  - sessions reset every few hours;
  - the live view is the vendor's link, which works like a password;
  - there is never a terminal.
- **A hosted desktop (E2B, Daytona).** Rejected: the vendor holds the rep's pages and logins, and
  the Screen would be the vendor's link, not ours.
- **The rep's own browser.** Old Atlas drove a browser inside the desktop app. Rejected: it stops
  when the laptop closes. Old Atlas's hidden headless Chrome was also stopped by Cloudflare on its
  first real task, so this one is a real Chrome on a virtual screen.

## Consequences

- The cloud computer holds the rep's site logins, so admins can read them, just as they can read
  the rep's mail on the server.
- It sleeps after 15 idle minutes, so a run that needs it may wait for it to wake.
- browser-use runs on the cloud computer as the browser's driver, with its exact version pins kept
  away from the engine's. Atlas's harness does the thinking, and browser-use's own agent is never
  used.

Current lifecycle: `docs/specs/2026-10-10-atlas-task-runtime.md` supersedes the original 15-minute
grace with a configurable five-minute initial default and bounded quiesce before ceiling shutdown.
