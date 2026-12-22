# Working on Atlas

Make changes to Atlas in this repository. Use “user” for the person Atlas works for and
“developer” for the person building Atlas.

## Use the shared paths

Keep tools and approvals on the shared action decision path. Read behavior from the profile
configuration, and secrets from the engine's environment: the key file fills it, and on a Mac the
login Keychain gives it the Vault key. Keep every file in the profile's credentials folder sealed
(`write_private`).

## Build and verify

Before editing code for any feature, bug fix, refactor, or perf change, read and follow
[`.claude/skills/poteto-mode/SKILL.md`](.claude/skills/poteto-mode/SKILL.md): pick the matching
playbook, run `scripts/check changed`, and prove the change in the real app with
[`.claude/skills/verify-atlas/SKILL.md`](.claude/skills/verify-atlas/SKILL.md) (including before
and after screenshots for UI changes). End your reply with what is done and what is left to do.

For questions, investigations, or design previews, stay read-only until the developer asks to
build or fix.

Before drawing or changing anything the user sees, read [the design reference](docs/design.md): the
one part for each job, and how it looks and behaves.

Use the [README](README.md) to install the checkout's dependencies.

When bringing in third-party material, keep its license and attribution with
the files and update [third-party notices](THIRD_PARTY_NOTICES.md).
