# Sign-ins are saved once for every task, and passwords live in the Vault

Supersedes `docs/adr/2026-10-10-site-sign-ins-are-explicit-private-selections.md`.

Making the user pick a sign-in for each task meant a new chat started signed out, and every
password or code meant Take over. Grok Bot signs the user in once for every bot and reaches for
saved logins, a password manager, an inbox code or a Secure Form before handing over the screen.
Atlas does the same:

- **Saved sign-ins.** Each task keeps its own Chrome profile for tabs and history, but loads one
  per-user store of cookies and local storage when its browser starts, and writes back to it. The
  store is readable only by the browser's user.
- **No turn-taking between tasks.** Tasks on the same site no longer wait for each other. The one
  exception: Atlas stays off a site while the user holds Take over on it.
- **The Vault.** Logins and contact details are kept encrypted on the server and filled by
  reference, so the model never sees a password.
- **The Secure Form.** It puts what the user types straight into the page and saves logins to the
  Vault unless the user picks Use once.

Atlas works for one person, and every task is theirs, so separating sessions between tasks bought
little safety for a lot of friction. The real boundaries stay:

- commands can read sessions only read-only, and only the prompt rule and Auto Review stop
  them being sent out (changed by `docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`);
- no value reaches the model, logs or Traces;
- routines never fill a secret unattended;
- submitting still follows Auto Review and the code floor.

## Considered options

- **Grok's linked cookie files**, where every profile's cookie database is a link to one shared
  file. Rejected for now: Chrome keeps its cookie database locked while it runs. Atlas uses
  browser-use's storage-state load and save instead.
- **Use once only, with no password store.** Rejected because the user wanted Grok's convenience.
- **Cards in the Vault**, as Grok has. Rejected because storing card numbers brings PCI scope.
  One-time cards and Use once cover payments.

## Consequences

- Existing per-task sign-ins are merged into the store once, at upgrade, with the newest per site
  winning. The selection endpoints and the "Site accounts" hand-back refusal go.
- Two browsers can hold different versions of one session. A browser's change replaces only the
  stored version it last saw; where another browser wrote first, it takes the stored one. So a
  task whose session expired can't sign the others out after a newer sign-in, but a sign-out made
  in a browser that hadn't seen that newer sign-in is undone in that browser too.
- A break-in on the cloud computer as the browser's user reaches every saved session at once, as
  it would on Grok. The Vault itself stays on the server.
- Routines, Atlas's own work and helpers start signed in to every saved site too, as Grok's bots
  and helpers share one set of logins. What guards them is Grok's: Auto Review checks each of
  their clicks, typing, uploads and commands on the cloud computer, and each fill of a Vault
  login, an emailed code or a password manager, against what the user asked, under the code
  floor (`docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md`). Like Grok's,
  it leaves reads and browsing alone, so a run misled by a page or an email can still open and
  read any signed-in site; only what it then changes or sends is checked. A routine's toolset
  never holds the Secure Form, Vault fills, emailed codes, the password manager or Vault edits
  (`toolsets.USERS_SIGN_INS`).
- The AGENTS.md sign-in invariant names the Secure Form, the Vault and password managers next to
  Take over.
- Spec: `.scratch/cloud-computer-grok/spec.md`.
