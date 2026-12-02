# The Vault

The Vault's tools, sign-ups, the order of sign-in tools, how FillVaultLogin fills a login, and a password manager. Moved from `atlas/tools/AGENTS.md`.

`ListVaultEntries` (every run kind but a Subagent's and a routine's run, as Grok Bot gives none of
its helpers or routine runs its vault tools: `toolsets.USERS_SIGN_INS`; defined up front in
`discovery.CORE`), `SaveVaultEntry`, `EditVaultEntry`
and `DeleteVaultEntry` (chat only) in `vault.py`, offered while the key file holds `ATLAS_VAULT_KEY`
and it opens the profile's Vault (`vault.available`). `ListVaultEntries` says how many entries won't
open, for the user to remove in Settings › Vault.
Their arguments are `atlas.vault_entries`' models and their descriptions carry Grok Bot's vault
skill: look in the Vault before asking or searching, save what the user gives in chat once the task
is done and say so in one line, update instead of saving twice, and keep details out of memory.
`EditVaultEntry` never clears a field (blank keeps the saved value; a list given replaces the list);
clearing is Settings › Vault's. `UpdateMemory` refuses a fact repeating a detail the Vault
holds (a contact's address, phone or email, a login's password), unless the threat scan refuses
it first, and keeps nothing while the Vault holds entries it can't open (`saved_details` None); its description steers the user's own details and those of people they name as theirs
to `SaveVaultEntry`, while a prospect's email or phone may stay in memory.
`ListVaultEntries` shows a login as its sites, nickname, "When to use" line, `created_by` and
`fill_references` (a list: a `"password"` key would read as a secret to `text_security.redact`),
never its username or password. `EditVaultEntry` changes a login's nickname and hint, and its
password only as a sign-in's or sign-up's outcome: `signed_in: true` once the page shows the user
signed in with a password typed into a Secure Form in this chat saves that password in place of
the old (`vault.new_password_worked`), and `signed_up` and `new_password` are below. It refuses
any other change to its password, username and sites in words pointing at Settings › Vault;
`DeleteVaultEntry` refuses a login the same way. Auto Review checks an `EditVaultEntry` that
changes a contact's name, label, addresses, phones or emails, as it checks a "When to use" line
(`VAULT_CONTACT_CHANGE`): later orders, messages and forms use them, so text from a page, email
or file must not set them; a new nickname alone goes unchecked. `DeleteVaultEntry` names the
entry's kind as well as its id, so the call alone says it removes a contact: such a call is a
delete for good (`Effects.deletes_for_good`), which waits on its card ("Allow Atlas to remove <name>
from your Vault?", Allow or Deny) whatever the user's settings, and a `kind: login` call is refused at once
with no card. Grok Bot leaves both to its model unchecked; Atlas is stricter here by the user's
choice (November 15, 2026).

Sign-ups (Grok Bot's vault and sign-in skills): `SaveVaultEntry` with kind `login` (`NewLogin`: the
sign-up page's address, the username, and `password_rules`, the page's rules read into
`atlas.vault_passwords.PasswordRules`: lengths, required and forbidden kinds of character, the
only symbols allowed, characters not to use) generates the password into a login `created_by`
generated for the page's origin, marked as signing up in this chat; the result is the login as
`ListVaultEntries` shows it (`sign_up: "not confirmed yet"`) and a `next` line, never the password. Rules
no password can follow, or a login already saved for that site and username, are refused.
`EditVaultEntry` on a login takes `signed_up: true` once the page shows the account was made, and
`new_password` (`rejected_before_account_existed: true`, the page's words, new rules) to replace
a password the page rejected; that is refused, pointing at Settings › Vault and telling the model
to ask when unsure, unless the login was generated and its sign-up is still under way in this
chat. Sign-up done is the model's report (or the user editing the login), not a fill: the sign-up
form itself is filled by reference, so a fill proves nothing.

Every sign-in tool's description (`RequestTakeOver`, `FillSentValue`, `FillVaultLogin`,
`UsePasswordManager`, `EnterSignInCode`, `RequestUserForm`) ends with one line,
`sign_in_order.SIGN_IN_ORDER`, Grok Bot's order: a value the user sent in chat (`FillSentValue`,
below), already signed in, a Vault login, a connected password
manager, a mailed code, the Secure Form, and Take over last, only for single sign-on, passkeys,
approvals on another device, QR codes, bank or card checks, a captcha tried and failed, a refused
form, or when the user prefers; before any of these, a site of an app Atlas can connect (GitHub,
HubSpot, Salesforce, Notion, Google, Microsoft and the rest) is read through its connection, asked
for when missing (AskToConnect, or a stuck card's Connect in work nobody watches;
`tools/connect_first.py` enforces it), and the "This browser or app may not be secure" page means
stop and use it. Ticket 15's imported sign-in
skills replace that line.

`FillVaultLogin` (`browser_fill.py`, in chat and a login card's sign-in work, defined up front
beside the Secure Form: other runs never fill a secret unattended, and the tool itself refuses any
call the user isn't there for, `users_chat.user_is_there`, before a value leaves the Vault: a login
card's sign-in after the user's Continue on the card, or the chat's own run on the user's
newest words, carried on only through their answer, Hand back, yes on a card or the report of
a helper the chat started (`waits.STILL_THE_USERS_TURN`;
`docs/adr/2026-11-18-the-chat-its-helpers-wake-is-still-the-users-turn.md`); a run of the chat's
work that ended otherwise since those words (answered, stopped, failed, or waiting on a command,
a background command or a busy provider; `runs`), or that Atlas picked up after it lost its place
(`task_resumes`), is no longer the user's chat, nor is a helper) takes
fields, each a fill reference and a target (`ref`, `selector` or `label`), all of one login (a
call naming two is refused). It reads the login from the Vault and checks the page in front
(`/browser/tabs`) is on one of its sites (origins match exactly). When it isn't, nothing is typed:
the call stores a saved-login row asking (`store.saved_login_rows`, its fields' references and
targets, never a value), returns `saved_login_ask` with words saying nothing was typed, and ends
the run waiting on the user's answer (`registry._ends_run`, `register(waits_on="answer")`);
`api/saved_logins.py` takes Allow (the site added to the login, `store.vault.add_login_site`, then
filled) or Don't allow (the model told to offer the Secure Form or Take over). Otherwise it
stores a `filling` row, shown at once through `saved_login_fills.show_rows_with` (the engine
installs the chat publisher), and calls `CloudComputer.private.fill` with `PrivateValue`s, a username part as kind `username`
and a password part as `password`, so the service types a password only into a password field
(`not_a_password_field` otherwise); the service checks the origin again.
A reference may repeat (a sign-up's confirm-password field): the service takes one id per field,
so a repeat goes as `<reference>#2`, and the receipt names the reference. Its result is the
receipt per field (`reference`, `status`, and a refusal's `reason` and
`detail`), never a value or the username; the row settles `filled`, or `failed` with the first
missed field's words (`saved_login_fills.fill_showing`). No fill waits on a Deny · Allow once: no
fill today needs the user's say before it goes ahead, so the row has no keys. Nothing is clicked: the model submits with the page's own button through
`ClickElement`, under the usual rules.

`FillSentValue` (`sent_value_fill.py`, chat only, beside `FillVaultLogin` and like it kept off
the computerUse Subagent and every run nobody watches) types a password, code or username the user
sent in this chat, as Grok Bot's helper does: the cloud computer refuses the model's own typing
into a credential field, so the value goes through `CloudComputer.private.fill` (a password only
into a password field). It takes `site`, the website the user sent it for, and fields, each its
value written out exactly and a target. Before anything is typed, `users_chat.in_users_chat` must
hold and every value must be in the user's own words in this chat (not Atlas's carried in, nor a
summary), so a value a page or email wrote is never typed as theirs; then the page in front must
be on that site. The result is a status per field by its place, never a value. Each secret it
filled is masked from then on (`credential_values.remember`), so the model reads the user's
message with it blanked; a pasted value Atlas never types stays in the chat as the user wrote it.

`UsePasswordManager` (`password_manager.py`, chat only, defined up front beside the Secure Form,
which it comes before) checks `users_chat.in_users_chat` before connecting or filling, so a
continuation nobody watches leaves a login card before a manager is used. It reaches the user's
1Password or Bitwarden on the cloud computer through
`CloudComputer.password_managers`: `status` (each manager's installed, connected, unlocked and
`stays_unlocked`, whether later tasks' browsers find it unlocked by its own setting; null where the
manager didn't say), `connect` (loads it into this and every later task browser; the result points
at `RequestTakeOver` for the user's own sign-in, saying in its reason that Bitwarden stays
unlocked only if they set its Vault timeout to Never, and that 1Password locks whenever its browser
closes) and `fill` (a manager and the
form's field `ref`, shown as a saved-login row naming the manager, the page's origin read first,
`failed` when no password was filled; the result lists which of `username` and `password` hold a value, as a list
since a `"password"` key reads as a secret to `text_security.redact`; an empty password is an error
pointing at the Secure Form). Its description carries Grok Bot's rule: at a username-and-password
sign-in no Vault login fits, check the status, follow a connected manager, and offer to connect
one only when the user has said they use it, otherwise never mention it.
