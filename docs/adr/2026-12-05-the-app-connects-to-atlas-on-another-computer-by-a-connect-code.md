# The app connects to Atlas on another computer by a connect code

Status: accepted (2026-12-05).

A user may run Atlas on another computer they own: a Mac mini, a Linux box, a home server. Until
now the app's first launch always set Atlas up on the computer it ran on, and the only way to use
another computer was Docker's `atlas-connect`, which printed a shell line to paste in a terminal
on the app's computer. The one-line installer served the engine on 127.0.0.1 alone. The app had no
screen for any of it, so a user who already ran Atlas elsewhere and opened the app got a second,
empty Atlas. Hermes Desktop keeps this in its settings (Local, Remote with an address and token,
SSH, Cloud) and never asks at first launch.

## Decision

- **A connect code carries the engine's address and token.** It is `atlas1_` and the unpadded
  base64url of client.json's own two fields, `{"server_url", "token"}`. The prefix says what the
  text is and which version, so the app tells a code from a pasted address or token and can refuse
  a later version in words. base64url has no space, quote or character a shell, a chat or a
  terminal's line wrap changes, so it survives one copy and paste. The fields are client.json's,
  so the app writes what it reads. The code is a secret: everything that prints or takes it says
  so.
- **`atlas connect` prints it** (`atlas/connect_command.py`), with `--address` for how the other
  computer reaches the engine. It reads this computer's own client.json and never makes a token, so
  no app already connected is signed out. Plain http off this computer gets a warning that the key
  and everything Atlas shows cross the network unencrypted: a private network or Tailscale, and
  HTTPS across the internet. Docker's `atlas-connect` is gone; the image runs `atlas connect`.
- **The installer can serve other computers.** `--listen <address>` serves the engine on every
  address of the computer and prints the code for `<address>`, this computer's address on the
  user's network or Tailscale. It is remembered like `--port`, and `--no-listen` undoes it. The app
  on the same computer still connects at 127.0.0.1. The default stays 127.0.0.1 alone. The Windows
  installer takes the same flags (`-Listen`, `-NoListen`, or install.sh's spelling) with the same
  meanings, and treats client.json and `client-here.json` by the same rule.
- **The app checks a code before it switches** (`desktop/src/main/where-atlas-runs.ts`). The
  Atlas the code names must answer `/health` with the code's token and take this app's version
  (`/client/compatibility`). Only then does main write client.json (0600) and Atlas open again on
  it, as Setting up's Next does. A wrong code, one out of reach, an answer that isn't Atlas and an
  app too old each say why in plain words, and nothing changes.
- **This computer's own Atlas is set aside, never changed.** Connecting elsewhere moves a
  client.json at this computer's own address to `client-here.json` (`atlas.paths.client_here_file`).
  Use this Mac moves it back. Both files stay 0600 whatever mode the moved one had. With none set
  aside, Use this Mac sets Atlas up here. Pressed again after Atlas failed to open again, it only
  tries the reopen. The installer treats client.json as its own engine's only at a loopback
  address; while the app uses another computer it keeps `client-here.json` pointed at this engine
  and leaves client.json alone. This computer's own address is one rule for `atlas connect`, the
  desktop and both installers: a host, as written, of 127.0.0.0/8 as four plain numbers, ::1 or
  localhost (`tests/this_computer_addresses.json`). Any other spelling of loopback (127.1, hex,
  one number) is another computer, since their URL parsers disagree on it. Switching never moves or deletes the user's data on
  either computer.
- **Settings › Where Atlas runs** names the computer Atlas runs on and its address: This Mac (This
  PC, This computer), another computer by the name its engine says on `/health` (a Mac's own name,
  else its host name), or Esoteria's server. The user's chats, what Atlas knows and their
  connections live there. It holds the code box, and Use this Mac while connected elsewhere.
- **Welcome keeps its keys and adds one quiet link**, "Atlas already runs on another computer?
  Connect to it", where Atlas can run here. It opens the same code box as a takeover; a code it
  takes skips this computer's setup, and the app goes on as one connected to that Atlas, its
  onboarding included.

## Considered options

- **An onboarding question, "Where should Atlas run?".** Most users run Atlas on the computer in
  front of them, and a question every one of them must answer to serve the few with a second
  computer slows the first launch for everyone. Hermes asks nothing at first launch either.
- **SSH, as Hermes offers.** The app would keep an SSH key, run a tunnel and depend on the user's
  SSH setup on both computers. A connect code over a private network or Tailscale reaches the same
  engine with nothing to install. SSH can come later as another way to reach an address.
- **Many connections at once, switched like Hermes's gateways.** One profile per user is how Atlas
  keeps the user's chats, memory and connections in one place. Remembering one other computer
  besides this one (`client-here.json`) covers going back and forth without a list to manage.
- **Pasting the address and token as two fields.** Two copies, two places to get wrong, and a
  token that reads like any other secret. One code carries both and says what it is.
- **A new token per code.** `atlas connect` would sign out every app already connected, as
  `atlas setup` does, which the Docker decision already turned down
  (`docs/adr/2026-12-03-a-self-hosted-atlas-runs-in-docker.md`).

## Consequences

- **One-click connections stay on the computer with the browser.** Google, Microsoft and Slack's
  one-click sign-ins return to the computer whose browser signed in, and Esoteria's built-in
  desktop app IDs reach only an Atlas the Mac app installed
  (`docs/adr/2026-12-04-a-self-hosted-atlas-connects-google-and-microsoft-through-esoterias-built-in-app.md`).
  An Atlas on another computer connects apps through the user's own app
  (`docs/adr/2026-11-30-a-self-hosted-atlas-connects-apps-through-the-users-own-app.md`). Not
  built here; since built by the app's sign-in relay (`docs/adr/2026-12-05-the-app-hands-a-sign-ins-return-on-to-atlas-on-another-computer.md`).
- **The Claude and ChatGPT plans need their program on the engine's computer.** Claude Code or
  Codex runs where the engine runs, so a plan used from the app on a laptop is signed in on the
  Mac mini, not the laptop.
- **The app on this computer doesn't update another computer's Atlas.** An updated app updates
  only an engine the installer runs here (`installedHere`); another computer's Atlas updates when
  its own installer runs again.
- **A Docker container names itself by its container id** unless started with `--hostname`, so
  Settings may show that id as the computer's name.
- **Windows Firewall stands between a PC's engine and other computers.** The engine's first listen
  on every address makes Windows ask whether Python may use the network, and until someone
  presses Allow it blocks that Python with rules that win over any allow rule. The installer has no
  administrator rights to answer, so every run with `-Listen` ends with the administrator's command
  (with `-Machine` too, and when the code has to wait). It removes those blocks for the install's
  programs, then replaces the rule named for the engine's task with one that lets in the engine's
  Python on its port. That Python's path changes when an update moves Atlas to a new Python patch,
  so each run prints the command for the current one. The rule covers private and domain networks,
  not public ones: on a café's Wi-Fi the engine stays out of reach, and Tailscale marks its
  network private. `-NoListen`, and `-Uninstall` of an install that listened, print the command
  that removes the rule.
- **Not proven yet:** two real computers over a real network or Tailscale (the proof used a second
  engine in one container, and a Windows PC in a VM reached through its host's NAT), a Mac's own
  computer name on `/health`, and install.sh's `--listen` with a real service.
