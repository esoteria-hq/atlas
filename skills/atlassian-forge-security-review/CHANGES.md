# What changed from the captured text

The text is Atlassian Forge's plugin skill for Grok Bot, copied as captured with every captured file (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- Storage API Security → `@forge-secrets-storage/storage-api-security.mdc` - Token and Credential Handling → `@forge-secrets-storage/token-handling.mdc` - Secrets in Logs → `@forge-secrets-storage/secrets-in-logs.mdc` -->" — A hidden HTML comment listing three rule files the plugin never shipped; Atlas's skill security scan refuses a hidden comment that names a secret (html_comment_injection, atlas/memory/threats.py) and would block the whole package. The quote leaves out the comment's opening, which the same scan refuses in any package file, this one included. (in assets/security-rules/forge-secrets-storage/_index-secrets-storage.mdc)

## Renamed beyond single names

- "'sk-1234567890abcdef1234567890abcdef'" became "'sk-1234567890…'" (in assets/security-rules/forge-secrets-storage/hardcoded-secrets.mdc). Atlas's skill security scan (hardcoded_secret, a credential-shaped literal of 20 or more characters, atlas/memory/threats.py) refuses the whole package for the captured example; the shortened literal keeps the example of a hardcoded key.
- "'super_secret_password'" became "'super_secret_pass…'" (in assets/security-rules/forge-secrets-storage/hardcoded-secrets.mdc). The same scan (hardcoded_secret); the shortened literal keeps the example.
- "'abc123-client-secret-xyz789'" became "'abc123-client-sec…'" (in assets/security-rules/forge-secrets-storage/hardcoded-secrets.mdc). The same scan (hardcoded_secret); the shortened literal keeps the example.
- "'example-token-replace-me'" became "'example-token-repl…'" (in assets/security-rules/forge-secrets-storage/hardcoded-secrets.mdc). The same scan (hardcoded_secret); the shortened literal keeps the placeholder example.

## Can't-do lines added

- Atlas can't do this step yet: helpers RunSkillHelper doesn't run

## Frontmatter

- `name` is atlassian-forge-security-review, Atlas's name for the plugin's forge-security-review: a plugin skill is named `<app>-<skill>` unless its name already starts with the app's.
- `license`, `metadata` are dropped: Atlas's frontmatter is `name`, `description` and `requires_tools`; the licence (`license: Apache-2.0`) is recorded in SOURCE.json.
- `description` is folded onto one line; its words are unchanged.
