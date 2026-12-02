# The cloud computer's commands get the user's secrets

Narrows `docs/adr/2026-10-10-each-rep-has-a-cloud-computer-that-holds-no-tokens.md`.

A step like "run the report with your Stripe key", `vercel deploy` or an Apify actor reading
`APIFY_TOKEN` needs a key on the cloud computer, and Atlas had no way to give one to a command:
each command started with a clean environment, and the Vault held only website logins and contact
details. Grok Bot's box secrets do it (its host's `box-secrets`): the user types a key into a
masked box, the bot knows only its name, and every command on the box has it as an environment
variable. The developer chose the same on 2 Nov 2026.

- **Where they live.** In the engine's database beside the Vault (`store.cloud_secrets`), each
  sealed with the Vault's key and bound to its name, so the database and its copies hold only
  ciphertext and the secrets open and stay shut with the Vault.
- **How they reach a command.** Every cloud computer command of every task (`terminal`, a
  background command, a skill's helper) carries the saved secrets in its request; the terminal's
  user sets them in that command's environment, with `ATLAS_SECRET_NAMES` naming them. The
  machine keeps none at rest: a background command's receipt leaves them out even as a digest,
  and a value its command printed is saved as `[REDACTED]`, in a receipt only the terminal's user
  may read. They pass through the service, which runs as the browser's user, only in memory, per
  request. A cloud computer still on the release before secrets (until it next sleeps) refuses a
  request carrying them unread; the engine asks again without them, so commands that don't need a
  key keep working until it updates.
- **Where they never go.** A value comes in only on the user's own Submit or Settings save. Once
  saved or opened it is remembered by `credential_values`, which masks it, and its encoded
  forms, in every tool result, message, Trace and memory line. The model learns names only.
- **What can't hold one.** A name no variable can have, or one the runtime sets itself (`PATH`,
  `HOME`, `LD_*`, `XDG_*`, the CLI logins' variables, proxies), and Grok Bot's limits: at most 100
  secrets, 32 KiB each, 96 KiB together. Atlas adds two: a value of at least 8 characters, the
  shortest masking catches, so a shorter one a command printed would reach the model as it is;
  and no NUL, which no variable can carry. Engine and cloud computer both check.

- **Who asks for one.** Only the user's own chat shows the Secret request card
  (`request_secret`). A routine's run, Atlas's own work, Compose and every Subagent can't, as
  Grok Bot's helpers and routine runs can't send a secret request ("Automation subagents cannot
  send widgets or secret requests"). A run that finds a key missing carries on without it and
  names the missing `$NAME`, and what it's for, in its result; the chat that reads that result (a
  Subagent's main agent, or the user's next message in the routine's conversation) asks with the
  card, and the routine's next run has it.

## Considered options

- **Store them on the cloud computer, as Grok Bot's host does:** the box keeps them through
  restarts. Rejected: the engine already holds the Vault's key and every command passes through
  it, so sending them per request keeps nothing at rest on the most exposed machine, and a
  deleted secret is gone from the next command at once.
- **Mask them in the service's answers (`answer_hiding`):** the service would have to hold every
  value. The engine, which already masks known credentials in everything model-bound, does it
  with nothing new held.

- **Leave a Secret request card on Approvals from a background run, as a login card is left:**
  the key would arrive with nobody having said what it's for in a conversation, and Grok Bot
  doesn't. A routine that needs a key is usually one the user set up in a chat, where asking
  is natural.

## Consequences

- A command can now act with the user's keys, so it can do what the key allows. Auto Review
  already checks every cloud computer command, and the prompt forbids printing, copying or
  sending a secret; masking is a backstop, not a guarantee against a command that transforms the
  value.
- A Vault this Atlas can't open gives commands no secrets.
- Background work that needs a key the user hasn't saved stops short of the step that needs it
  until the user answers in a chat.
