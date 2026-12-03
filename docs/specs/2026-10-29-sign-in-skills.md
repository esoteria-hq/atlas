# 15: Turn on the imported sign-in, vault and Secure Form skills

**What to build:** Grok's sign-in, vault and in-chat-forms skills, imported word for word on the skills-upgrade branch, become live: the can't-do lines are removed, the password-manager step comes back (1Password and Bitwarden), Grok's Vault and RequestUserForm map to Atlas's vault_* tools and request_user_form, 'the password vault' becomes 'the Vault' in the mapping table, and the card parts of vault are removed. The order: value sent in chat, already signed in, Vault, password manager, Secure Form with email codes, Take over. Google goes through its connection. The AGENTS.md sign-in invariant names the Secure Form, the Vault and password managers.

**Blocked by:** 10, 12, 13, 14, and the skills-upgrade branch merging

**Status:** ready-for-agent

- [ ] The imported skills have no can't-do lines for the Vault or Secure Form, and their CHANGES.md records each edit
- [ ] A scripted run on a sign-in page follows the order
- [ ] The AGENTS.md invariant is updated in the same commit, with the ADR it rests on

Spec: `docs/specs/2026-10-29-cloud-computer.md`.
