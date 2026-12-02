# What changed from the captured text

The text is Stripe's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "Before running a command that can send money, show the exact `stripe pay ...` command you plan to run and get confirmation." — It made a yes in chat the authority to send money; in Atlas money leaves only on a card the user approves with their passkey, which no Stripe transfer has (the floor, docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md). A can't-do line marks the step instead, and the rules after it are numbered on.
- "Use `--agent` or `--json` first so the user can review the transfer details." — The review step of the same chat-confirmed transfer.
- "Don’t pass `-y` or `--yes` until after the user confirms the reviewed transfer." — It sent money with no passkey once the user said yes in chat.

## Can't-do lines added

- Atlas can't do this step yet: sending money between Stripe businesses (in Safety Rules, where the chat-confirmed `stripe pay` steps were)

## Frontmatter

- `name` is the plugin's own, stripe-pay, which already starts with the app's name.
- `metadata` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and the plugin's version and author are in SOURCE.json.
- `allowed-tools` is dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`, and Atlas offers its own tools to a run; a skill doesn't widen them.
