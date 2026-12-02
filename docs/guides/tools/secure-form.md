# The Secret request, the Secure Form and sign-in cards

RequestSecret, RequestUserForm, a login card left for a run nobody watches, and EnterSignInCode. Moved from `atlas/tools/AGENTS.md`.

## The Secret request

`RequestSecret` (`secret_request.py`, chat only and defined up front there; Grok Bot's
`secret-request`) asks the user for an API key or token a cloud computer command needs: `name`
(the variable commands read; refused when `store.cloud_secrets.refusal` refuses it), `label` and a
one-sentence `description`, none holding a value. It makes the card (`store.secret_requests`) and
ends the run, its task waiting `answer`; the user's Submit saves it for every later command
(`$NAME`, `ATLAS_SECRET_NAMES`) and carries the chat on told only the name
(`api/secret_requests.py`). Routines, Atlas's own work, Compose and Subagents never ask
(`NEEDS_THE_USER_THERE`).

## The Secure Form

`RequestUserForm` and `RemapSecureFormFields` (`secure_form.py`; arguments are
`atlas.secure_form_fields`' models, which `api/contracts/secure_forms.py` shares) ask the user for
private values a page on the cloud computer needs: fields with an id, label, kind (`username`,
`password`, `otp`, `card_number`, `expiry`, `security_code`, `other_secret`, `plain`; every kind
but username, expiry and plain is secret whatever the call says, a username is never secret, and
any other field the call marks `secret` becomes `other_secret`: a field shown hidden is filled and
kept as a secret, as Grok Bot's masked field is one) and a target (`ref`, `selector` or
`label`), the address bar's `origin`, the `reason` (the card's title), `login`, and
`submit_after_fill` (one `otp` field only, and the preflight must find it single-line: a lone
password or security code pressed in would submit a form half made). The call first has the cloud
computer check every target, with its kind, on the live page (`CloudComputer.private.preflight`); a
field not of its value's kind (`not_a_password_field`, `not_for_secrets`) asks for a fresh snapshot
and the right target, another refused field is final for that page and the result's error quotes
its reason as written and points at `RequestTakeOver`; a missing one asks for a fresh snapshot.
Fills and remaps carry each field's kind. Otherwise it stores the
form (`store.secure_forms`, never a value) and ends the run (`ends_run`; the task waits on
`answer`, `harness/agent.py`). Offered where the user is (chat, `discussion`) and in a login
card's own sign-in work (`sign_in`), never in Compose, Subagents or runs nobody watches
(`routine`, `proactive`, `wake_up`, `brief`: they leave a login card instead, below), nor in runs
that never ask (`never_asks()`, `ROUND_NEVER_HAS`); defined up front beside `AskUserQuestion`
(`discovery._ADDED`). The user's answer comes through `api/secure_forms.py`; the values are filled
by `approvals.secure_form_fills`, which holds a missed field's value (not found, not a field, or
not taken; never a structural refusal) for `REMAP_WINDOW` seconds so `RemapSecureFormFields` points it
at a new target without asking again. Held values are dropped once they land, when the window
passes, when the run the receipt resumed ends, or, for a task's form, once the task ended
(completed, stopped, failed or deleted: `drop_ended`, each pass of `api.task_recovery`). The
receipt the run gets (`receipt_for_the_run`) is per field status and the service's words, `submitted`, and a `next`
line: filling is never approval to submit. A `login` form also carries `password_rules` (the
page's rules word for word, shown on the card, for a password the user picks); Submit's receipt
adds `saved` (Save to Vault, with the login's `fill_references`, or Use once; either way "Don't
offer to save it again") from `approvals.secure_form_saves`. Every secret field's value is masked
from Submit on in everything Atlas reads or keeps (`credential_values.remember`), so a page showing
it back reads `[REDACTED]` to the model, as Grok Bot blanks a Secure Form's values.

`LeaveLoginCard` (`login_card.py`; `store.login_cards`) is what a routine's, Atlas's own or an
event's run (`routine`, `proactive`, `wake_up`, `brief`, and the routine controls every routine
keeps) does at a sign-in saved sign-ins don't pass: it gives the sign-in page's address and goes on
with the rest of its work. One login card stays open per routine (`atlas` for work no routine owns)
and site: a later call while it is open reuses it. Only the user's Dismiss (not a Stop, not Atlas
withdrawing it) holds off a new one, for `DISMISS_HOLDS` (a day) or until the routine's revision
changes. A new card's own work is a task (trigger `event`, toolset `sign_in`: the browser,
`ListVaultEntries`, `FillVaultLogin`, `RequestUserForm`, `RemapSecureFormFields`,
`RequestTakeOver` and `ReportSignedIn`, all defined up front) waiting
`login-card` (a stuck wait) until the user's Continue on the card, which `task.continue` keeps as
the work's direction (`login_cards.CONTINUED`); it then opens the page (the address's plain form,
`web_origins.web_address`: origin and path only), fills the login the Vault holds for the site
(`FillVaultLogin` goes ahead only after that Continue: `users_chat.user_is_there`; a page the login
isn't saved for gets nothing typed and points at the Secure Form), else asks for the login with
the Secure Form on the card, its targets checked against the live page, or hands the user the
Screen (`docs/adr/2026-11-15-a-login-cards-sign-in-fills-the-saved-login-first.md`); the user's Submit or Hand back carries it on to press the site's own
sign-in button and check. Once the page shows the user signed in, it calls `ReportSignedIn`
(`login_cards.mark_signed_in`; only a card's own work may). Once that work completes after it, or
after the user declined its Secure Form (`secure_form.dismiss`) or dismissed the login card, the
recovery loop's upkeep takes the card off Approvals (`login_cards.signed_in`), and the routine's later runs start signed in
through saved sign-ins. A sign-in that completes without it keeps its card, its result saying why. In
a run that offers `LeaveLoginCard`, `RequestTakeOver` with purpose `sign-in` is refused and
points at it: work nobody watches never waits on a sign-in.

`EnterSignInCode` (`sign_in_code.py`, chat only, defined up front beside the Secure Form, which it
comes before for an emailed code) checks `users_chat.in_users_chat` first, so an unattended
continuation leaves a login card before reading a mailbox. Its account action is Read sign-in
emails (`reads`): a mailbox switched Off is excluded before looking across the rest, while
Auto Review separately checks the browser fill or opening the link. It gets a sign-in's emailed one-time
code or sign-in link from the user's connected Gmail or Outlook without asking (reading the user's own mail is permitted
research). The site is the page in front's registrable domain (`atlas.sign_in_mail.site_domain`),
from the bundled Public Suffix List including private hosting suffixes, after origin/IDNA
canonicalization. A shared suffix, IP or free-mail provider has none. Mail authentication and
sign-in links stay inside that registrant's domain, so other `com.cn`, `co.id` or `github.io`
registrants never count as the same site;
it reads only the newest email from an address on that domain or a subdomain that arrived at or
after this sign-in step sent it (when the run last acted on a page, `CloudComputer.since_acting`:
the click, key, typing, fill or page opened that sent it, less a few seconds for the mailbox's
clock; never more than 10 minutes back), across every mailbox, and looks once more after
`LOOK_AGAIN_AFTER` seconds. It uses that email only when the receiving mailbox's own topmost
Authentication-Results (`MailMessage.authentication`; Gmail's header, Outlook's
`internetMessageHeaders`) show DKIM passing for the site's domain or DMARC passing for a From on
it (`sign_in_mail.authenticated`); otherwise nothing in it is used and the run is sent to the
Secure Form, as a From header can say anything. `kind
code` picks out the one code beside a code word with fixed patterns (`one_time_code`; none or
several answers None) and types it through `CloudComputer.private.fill` as a `PrivateValue`,
pressing Enter unless `submit` is false: the model never sees the code. `kind link` opens the one
https sign-in link on the site's domain (`sign_in_link`); one on another website is refused. The
result names only the sender's address, the account and when it arrived; nothing else of the email
reaches the model, so none of it can instruct it. Nothing found, no single code, or no mailbox
connected: the error tells the run to send a one-field Secure Form (`kind otp`,
`submit_after_fill`), or, for a link, Take over.
