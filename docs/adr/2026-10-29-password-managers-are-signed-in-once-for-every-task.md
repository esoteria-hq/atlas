# Password managers are signed in once for every task

Amended by `2026-11-15-commands-never-read-the-saved-sign-ins.md`: no command reads the
managers' state.

Atlas reaches for a connected password manager before the Secure Form, so the user isn't asked
for a password their manager already holds: 1Password and Bitwarden, as extensions in the cloud computer's Chrome. Each task browses in
its own Chrome profile, and a manager keeps its sign-in in that profile's extension storage, which
saved sign-ins (cookies and site storage) don't carry. So `cloud_computer/password_managers.py`
keeps one copy of each manager's extension storage outside the profiles, written only by the
service's user (commands read it:
`docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`), copies it into every starting browser, and takes it back at Hand back and as a
browser closes: the user signs in once with Take over and every task can use it. Atlas never reads
a manager's contents. It opens the manager's own inline menu on the field the engine named and
learns only whether the fields now hold a value; a filled password is then hidden as a private
fill's is.

## Considered options

- **Policy force-install from the Web Store.** Every new task profile would download about 45 MB
  and lack the extension for its first seconds.
- **Carrying the unlock** (chrome.storage.session) between running browsers over CDP. Not built:
  it moves vault keys through the service, overrides the lock the manager chose, and whether a
  manager accepts unlock state it didn't write can only be tested with real accounts.
- **Unlocking with the master password through a Secure Form**, typed into the manager's unlock
  field by the private fill. Not built: every new task would send the master password, which
  opens the whole vault, through the engine, and the unlock field can only be found with a real
  account.
- **One long-lived extension process for every task.** Chrome can't share an extension between
  browsers. 1Password's desktop app is that process (its extension stays unlocked while paired
  with it), but it needs a desktop session, its own sign-in and the image's Chrome allowed as its
  browser: a later step if 1Password users find a Take over per task too many.
- **1Password's own agent autofill**, a remote browser paired with the user's 1Password app and
  each fill approved there. It would need neither the shared sign-in nor a per-browser unlock;
  worth a look once 1Password opens it to other hosts.

## Consequences

- Chrome 156 ignores `--load-extension`, so Chrome runs with `--enable-unsafe-extension-debugging`
  and the service loads every extension (the ad blocker and consent-banner handler too) over
  Chrome's remote-control socket at each start. Only the service reaches that socket.
- A browser writes its copy back only if no other browser wrote since it loaded, except one the
  user worked in with Take over, which always wins. So a browser started before the sign-in can't
  sign the manager out again.
- Atlas never carries the unlock. A manager stays unlocked for later tasks only by its own
  setting, which the user chooses as they sign in: Bitwarden's vault timeout Never keeps its key in
  its own chrome.storage.local, carried with the rest. 1Password has no such setting without its
  desktop app ("1Password will always lock when you quit this browser — even if auto-lock is off",
  its own words). The status says which (`stays_unlocked`); a locked manager costs a Take over.
- 1Password's status is read from its own state: its toolbar button opens a popup only while an
  account is signed in, and its popup marks the page `locked` in every view but Unlocked.
- A break-in as the browser's user reaches the managers' stored state, still encrypted by their
  master password or key, beside every saved session; for a Bitwarden the user set never to lock,
  the key is there too.
- How it was built, measured and proven, and the live check left:
  `.scratch/cloud-computer-grok/issues/14-password-managers.md`.
