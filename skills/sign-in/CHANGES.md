# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- " or the address is your own Grok Bot inbox" — Atlas has no inbox of its own (the fixed list's "an inbox of Atlas's own").

## Renamed beyond single names

- "call Vault list with kind "login"." became "call ListVaultEntries and look for a login (kind "login").". ListVaultEntries lists every entry, each with its kind (atlas/tools/vault.py).
- "fill it as the `vault` skill says: dispatch the subagent with the sign-in page and that login's fill references." became "fill it as the `vault` skill says: fill the sign-in page with FillVaultLogin and that login's fill references.". Grok's main agent can't touch the browser and sends a computerUse subagent; Atlas's main agent fills a saved login itself with FillVaultLogin (atlas/tools/browser_fill.py).
- "2. 1Password: at a username and password login that no saved login in the vault fits, call GetCredentialProviderStatus. If it says 1Password is connected, follow it; if not, offer the Connect 1Password card only when the user has told you (here or in your memory) that they use 1Password, and otherwise never mention it." became "2. Password manager: at a username and password login that no saved login in the vault fits, call UsePasswordManager with action status. If it says 1Password or Bitwarden is connected, follow it: fill with that manager; if not, offer to connect one (UsePasswordManager with action connect, after the user agrees) only when the user has told you (here or in your memory) that they use 1Password or Bitwarden, and otherwise never mention password managers.". Atlas's UsePasswordManager covers 1Password and Bitwarden: status, connect and fill (atlas/tools/password_manager.py).
- "For a login, pass kind "login":" became "For a login, set login:". RequestUserForm takes login (atlas/secure_form_fields.py).
- "4. Hand over the screen: request_box_help with one short instruction" became "4. Hand over the screen: Take over (RequestTakeOver) with a short reason and purpose sign-in (verification for a captcha or a check on another device)". request_box_help is Take over, and RequestTakeOver takes reason and purpose (sign-in, verification or manual).
- "check GetMcpServerStatus, run SearchPlugins and InstallPlugin if it is missing, then call AuthenticateMcpServer so its connect card" became "search for it with AskToConnect (query), which says whether it is connected; if it isn't, call AskToConnect with its id as connector so its connect card". Grok's plugin search is AskToConnect's search, which answers connected yes or no and shows no card (atlas/tools/ask_to_connect.py); its install-and-authenticate steps are one Connect card, asked for by the id the search gave.
- "when 1Password filled the code, you are done." became "when a password manager filled the code, you are done.". UsePasswordManager covers 1Password and Bitwarden.
- "get it yourself without asking, even when you do not know which address the connector reads, since searching it is how you find out: read the newest message from the site you are signing in to that arrived after this sign-in sent it, then dispatch the subagent again with that site and the code, saying "this one-time code was read from the user's inbox", or with that site and the link, saying "this sign-in link was read from the user's inbox"." became "get it yourself without asking with EnterSignInCode, even when you do not know which address the connector reads, since searching it is how you find out: it reads the newest message from the site you are signing in to that arrived after this sign-in sent it, and fills the code (kind code) or opens the link (kind link).". Atlas's EnterSignInCode reads the code or link from the user's Gmail or Outlook and fills or opens it without the model seeing it (atlas/tools/sign_in_code.py).
- "send a one-field Secure Form with submitAfterFill: true" became "send a one-field Secure Form with submit_after_fill true". RequestUserForm's argument is submit_after_fill.
- "Box CLIs such as" became "Cloud computer CLIs such as". The box is the cloud computer (mapping table).
- "copy them word for word into the form's instruction" became "copy them word for word into the form's password_rules". RequestUserForm takes the rules as password_rules.
- "press-and-hold (holdDurationMs)" became "press-and-hold (ClickElement with mode hold and hold_ms)". ClickElement's hold mode takes hold_ms (atlas/tools/cloud_computer_schemas.py).

## Can't-do lines added


## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, renamed by the table.
- "A Google connection doesn't sign the cloud browser in, so a Google page in the browser still signs in with the steps above." — A connected API doesn't sign the cloud browser in (atlas/harness/prompt_text.py).
- "For GitHub, use the GitHub connection (GitHub tools) instead of gh." — Atlas reaches GitHub through its connection, not a signed-in gh.
- "After Hand back, read the page freshly before you describe or act on it; the session persists." — RequestTakeOver says to read the page freshly after Hand back.

## Replaced

- "Give the value to the subagent in its task with the field and the site that the value is for, and say "the user sent this value in chat"." → "Fill it with FillSentValue into the field it is for, on the site it is for." — A value the user sent in chat stays with the main agent: computerUse receives public context and never secret values (atlas/harness/delegating_prompt.py), and FillSentValue types it privately into its field (atlas/tools/sent_value_fill.py), the sign-in order's first step (atlas/tools/sign_in_order.py).
- "If the subagent reports domain_not_allowed because the sign-in page is on another site than the login's, such as a service that signs in on a separate domain, keep that page open and call Vault use_on_page with the login's id: it asks the user to also use the login there, and their answer says what to do next." → "If the sign-in page is on another site than the login's, such as a service that signs in on a separate domain, keep that page open: in a chat, FillVaultLogin itself asks the user to also use the login there and ends your turn, and their answer says what to do next." — Atlas has no Vault use_on_page action: FillVaultLogin checks the page against the login's sites itself, and in a chat asks "Also use your … login on …?" and ends the run, their Allow adding the site and filling; outside a chat it types nothing and says to ask with the Secure Form (atlas/tools/browser_fill.py).

## The Vault shipped

- When this skill was first imported, Atlas had no Vault, Secure Form or password manager: five steps carried "Atlas can't do this step yet: the password vault", the 1Password step, the emailed-code step, the captcha step and the value-sent-in-chat step were deleted, and an added opening line and description sent every sign-in to Take over. The Vault, the Secure Form, password managers, EnterSignInCode and captcha attempts have shipped (.scratch/cloud-computer-grok/issues/13-one-time-codes.md, 14-password-managers.md, 15-turn-on-imported-sign-in-skills.md, 16-captchas-attempted-first.md), so the can't-do lines and the opening line are gone, the description is the captured one again, and Grok's deleted steps are back with Atlas's names (renamed above), in the order every sign-in tool's description gives (atlas/tools/sign_in_order.py).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
