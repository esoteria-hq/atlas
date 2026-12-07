# Atlas names the account its plan runs on

Status: accepted (2026-12-07).

A Self-hosted Atlas runs its chats on the user's Claude plan through their own Claude Code, or on
their ChatGPT plan through their own Codex
(`docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md`,
`...-chatgpt-subscription.md`). Neither screen said which account. A developer chose Claude at
the first launch, and Atlas ran on the account in Claude Code's default folder (`~/.claude`, Max
20x). The Claude Code they use every day signs in from another folder, to another account. They
found out only by asking.

## Decision

- **Atlas asks the program who it is, each time it shows the plan.** `model_key.programs` answers,
  for each plan, the account and plan its program names: Claude Code's `claude auth status
  --json` (`email`, `subscriptionType`, `planTier`) and Codex's `account/read` (`email`,
  `planType`), both read in the engine's own environment, which is the one every turn starts
  in. The plan is said as it is sold ("Claude Max 20x", "ChatGPT Plus"). Nothing of either is
  stored, so the words follow the user signing their terminal in as someone else. The engine
  never logs the email. A token pasted from `claude setup-token` names neither: Claude Code's
  status says only `oauth_token`, measured with Claude Code 2.1.335, so the app says the plan
  runs on the token pasted.
- **This is not reading the login.** Atlas opens no file of either program's login, keeps no
  secret of it and never calls Anthropic or OpenAI as the program. It reads what the program
  prints of itself, as `docs/adr/2026-12-05-a-plan-for-atlas-on-another-computer-is-set-up-there.md`
  already does for whether it is signed in.
- **An account for Atlas alone lives in a folder of the profile's.** "Use a different account"
  runs the program's own sign-in, which the app already runs at the first launch, with its folder
  set to `plans/claude/` (Claude Code's `CLAUDE_CONFIG_DIR`) or `plans/chatgpt/` (Codex's
  `CODEX_HOME`) under the profile (`paths.plan_sign_in_dir`). The program writes that folder,
  not Atlas, so it isn't in `credentials/`, but it holds a login all the same (Claude Code's
  `.credentials.json` off a Mac, Codex's `auth.json`): the app makes `plans/` and each folder
  the user's alone (0700), as `credentials/` is, and only the app's sign-in makes them. The
  login the user's terminal uses doesn't change. This Mac proves the two are separate: a Claude
  Code started with another `CLAUDE_CONFIG_DIR` names another account.
- **On a Mac Claude Code keeps the login in the Keychain, not the folder**, in an entry named
  for `CLAUDE_SECURESTORAGE_CONFIG_DIR` when that is set, else for `CLAUDE_CONFIG_DIR`; set and
  empty, it is the default entry, the terminal's (read in Claude Code 2.1.335's own code, not
  run). The engine and the app set both to Atlas's folder for each start and sign-in from it, so
  neither the engine's own environment nor the user's login shell can point Atlas at the
  terminal's entry. The engine passes a `CLAUDE_SECURESTORAGE_CONFIG_DIR` of its own through
  beside `CLAUDE_CONFIG_DIR` for the program's own sign-in, which would otherwise read the default
  entry.
- **The choice is one bit on the subscription row** (`model_subscription.atlas_sign_in`). Every
  start of the program reads it (`claude_subscription.signed_in_with`,
  `codex_subscription.signed_in_with`): a run's turn, a call beside it, the check and the status.
  A pasted token and Atlas's own folder never both apply, which the code holds, not a CHECK: the
  release before saves a token without knowing the column, and a token wins. Checking again keeps
  how the plan signed in.
- **Signed out of Atlas's own folder says so in its own words**: sign in again with Use a
  different account in Settings › Model, whether the check finds it, a chat's turn or a call
  beside it fails on it, or the folder is gone. It never sends the user to run `claude` or `codex
  login`, which would sign in their terminal.

## Considered options

- **Store the account when the plan is chosen.** Settings could show it without starting a
  program, but it goes stale the moment the terminal signs in as someone else.
- **The engine runs the sign-in itself.** It would work for Atlas on another computer too, but
  needs a long-running method with Open again and Cancel, which the app's main already has.
- **Use Atlas's folder whenever it is signed in.** No stored choice, but each turn would need a
  status check, and a sign-in left half done would move the chats.
- **Offer to switch the terminal's own login.** Atlas would sign the user out of the Claude Code
  they work in. Left to the user, in their terminal.

## Consequences

- **Settings › Model starts the programs to name the accounts**, up to four (each program's own
  sign-in, and Atlas's own folder when it exists), about a second each, side by side.
- **Atlas on another computer** shows the account the engine there names, and still signs in there
  with a pasted token for Claude, which names no account. Signing in to an account for Atlas alone
  there is left for later.
- **Forget everything signs both accounts for Atlas alone out and deletes `plans/`.** It runs
  each program's own sign-out on Atlas's folder (`claude auth logout`, `codex logout`), then
  deletes the folder. Claude Code 2.1.335's code shows its sign-out also deletes the Keychain
  entry it named for the folder; no run has proven it, since signing an account out on this Mac
  isn't done for a test. A sign-out that fails, or can't start because the program is gone, keeps
  its folder, and Forget everything ends not finished, saying so: deleting the folder alone would
  leave the Mac's Keychain entry signed in, and a folder made again later at the same place would
  find it. Run again, it signs it out. A folder that won't delete ends it not finished too; the
  steps after it still run. Deleting the Keychain entry itself was considered and left: its name
  and its overflow entries are Claude Code's own, unpublished, and Atlas would be reaching into
  the login it promises not to touch. Forget everything also takes the choice of an account for
  Atlas alone off the subscription row, so no chat runs on the account Atlas was told to forget,
  even one not yet signed out: the chats run on the program's own sign-in, the terminal's, as
  Settings › Model then shows. A default the developer may change.
- **Atlas never switches the terminal's own login.** It signs in only its own separate account;
  signing the user's terminal in as someone else stays with the user. A default the developer may
  change.
- **Anthropic's rules for Claude plan credentials, and the developer's decision (2026-12-07).**
  Claude Code's legal page (code.claude.com/docs/en/legal-and-compliance, "Authentication and
  credential use", read 2026-12-07) says, whole:

  > Claude Code authenticates with Anthropic's servers using OAuth tokens or API keys. These
  > authentication methods serve different purposes:
  >
  > - **OAuth authentication** is intended exclusively for purchasers of Claude Free, Pro, Max,
  >   Ultra, Team, and Enterprise subscription plans and is designed to support ordinary use of
  >   Claude Code and other native Anthropic applications. For the sign-in steps, see Logging in
  >   to your Claude account; for how Claude Code performs OAuth authentication, see
  >   Authentication.
  > - **Developers** building products or services that interact with Claude's capabilities,
  >   including those using the Agent SDK, should use API key authentication through Claude
  >   Console or a supported cloud provider. Anthropic does not permit third-party developers to
  >   offer Claude.ai login into their own applications, or to route requests through Free, Pro,
  >   Max, or Ultra plan credentials on behalf of their users. Moreover, developers may not
  >   collect, store, or intermediate Claude.ai credentials or session tokens — sign-in to a
  >   Claude account must complete through Anthropic's own flow.
  >
  > This does not restrict how customers provision and manage their own API keys or third-party
  > inference provider credentials — for example, configuring an API key in a development
  > environment, secrets manager, or machine image for use by the customer's own authorized users
  > — provided the resulting usage is billed to the key owner under their agreement with
  > Anthropic (or the applicable provider) and is not resold or intermediated as described above.
  > Nor does it prevent an end user from signing in to the unmodified Claude Code binary with
  > their own Claude subscription, including where a platform hosts Claude Code as described under
  > *Can customers offer Claude Code in their products?* above.
  >
  > Anthropic reserves the right to take measures to enforce these restrictions and may do so
  > without prior notice.

  Both clauses bear on Atlas: it runs the user's chats through the Agent SDK, which the page
  says developers should run on an API key, and on their own Claude plan through their unmodified
  Claude Code, which the last paragraph allows for an end user's own sign-in. Told this, the
  developer decided on 2026-12-07 to ship Use a different account as built: the sign-in runs
  through Claude Code's own flow, and Atlas never opens or keeps what Claude Code writes in
  `plans/claude/`. The rule is the developer's to keep under review, with Anthropic if needed.
