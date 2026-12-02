# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- "From this chat (temporary, not saved, can't be edited)": values the user typed into a Secure Form in this chat, by name only. They expire on their own, and update and delete refuse them." — False about Atlas: ListVaultEntries lists saved entries only. A Secure Form value goes straight into the page, and one a fill missed is pointed at its new field with RemapSecureFormFields (atlas/tools/secure_form.py).
- "- Cards: the user types a card into the RequestUserForm card form; the `purchases` skill says when to open it and when to prefill it." — Atlas's Vault holds no cards, to stay out of PCI scope (.scratch/cloud-computer-grok/spec.md, The Vault).
- ", never through extra" — Atlas's Secure Form has no extra parameter (atlas/secure_form_fields.py).
- ", or give them to the subagent filling it" — Atlas fills pages itself; there is no subagent to hand them to (mapping table: computerUse subagent → the main agent's own browser tools).
- "For a card, also give it the expiry, name on card, and billing address to type." — Atlas's Vault holds no cards.
- "- Values from this chat: dispatch computerUse with the page and the value names from the list, written out exactly." — ListVaultEntries shows no values from this chat (see the first deletion).
- "; on a card also holder_name, expiry, and billing_address_id. For "use my work address for that card", list, pick the contact info entry the user means, and pass its id as billing_address_id; never type the address into another field" — Atlas's Vault holds no cards.
- ", with the entry link the result gives" — EditVaultEntry's result gives no entry link (atlas/tools/vault.py).

## Renamed beyond single names

- "The user's vault, in Settings › Vault, holds their logins and credentials, credit cards, and contact details" became "The user's Vault, in Settings › Vault, holds their website logins and contact details". Atlas's Vault holds website logins and contact details, never cards (GLOSSARY: Vault).
- "Vault reads and changes it. Saved passwords, card numbers, and security codes never reach you." became "ListVaultEntries, SaveVaultEntry, EditVaultEntry and DeleteVaultEntry read and change it. Saved passwords never reach you.". Grok's Vault tool is Atlas's four vault_* tools; there are no saved card numbers.
- "## What Vault list shows" became "## What ListVaultEntries shows", and "Vault list" became "ListVaultEntries" throughout (mapping table: Vault list → ListVaultEntries).
- "the id that update and delete take" became "the id that EditVaultEntry and DeleteVaultEntry take", and "with update and details.hint" became "with EditVaultEntry and details.hint" (mapping table: Vault update → EditVaultEntry).
- "- Cards and logins with their ids too, which update with details takes." became "- Logins with their ids too, which EditVaultEntry with details takes.". No cards.
- "- Logins and cards as metadata with their fill references:" became "- Logins as metadata with their fill references:". No cards.
- "Keep what the user gives in chat with Vault," became "Keep what the user gives in chat in the Vault,". Grok's Vault tool is Atlas's vault_* tools, named in the same sentence.
- "update that contact info entry;" became "update that contact info entry with EditVaultEntry;", and "else save a new contact info entry with kind "contact"." became "else save a new contact info entry with SaveVaultEntry and kind "contact".". Names the tool each step uses.
- "try 1Password next when it is connected, as the `sign-in` skill says; only when neither has it, ask with RequestUserForm kind "login", with parts for only what is missing" became "try a connected password manager next (UsePasswordManager: 1Password or Bitwarden), as the `sign-in` skill says; only when neither has it, ask with the Secure Form (RequestUserForm) with login set, with fields for only what is missing". Atlas's UsePasswordManager covers 1Password and Bitwarden; RequestUserForm takes login and fields, not kind and parts (atlas/secure_form_fields.py).
- "Vault save with kind "login" generates it" became "SaveVaultEntry with kind "login" generates it" (mapping table: Vault save → SaveVaultEntry).
- "- Logins and cards: dispatch computerUse with the page and the item's fill references from Vault list, written out exactly. It can fill only the references its task names, so never send a title alone." became "- Logins: fill the page with FillVaultLogin and the login's fill references from ListVaultEntries, written out exactly. It fills only the references you give it, so never send a title alone.". Atlas's main agent fills a login itself with FillVaultLogin, which takes fill references (atlas/tools/browser_fill.py); no cards.
- "## Memory and the vault" became "## Memory and the Vault", and "the vault" became "the Vault" in that section (GLOSSARY: Vault).
- "- Contact details, cards, and logins go in the vault, not memory," became "- Contact details and logins go in the Vault, not memory,". No cards.
- "call Vault update with its id" became "call EditVaultEntry with its id", "call Vault delete with its id. update can't clear a field" became "call DeleteVaultEntry with its id. EditVaultEntry can't clear a field", and "call Vault update with its kind, its id from list" became "call EditVaultEntry with its kind, its id from ListVaultEntries" (mapping table).
- "- A card's number and security code, and a login's password, username, and sites, never change through Vault:" became "- A login's password, username, and sites never change through EditVaultEntry:". No cards; EditVaultEntry refuses those fields (atlas/tools/vault.py).
- "a sign-up login an agent saved," became "a sign-up login SaveVaultEntry made (EditVaultEntry with details.new_password),". Names the call that makes the new password.
- "Cards and logins are removed only in Settings › Vault too." became "Logins are removed only in Settings › Vault too.". No cards.

## Added

- Atlas frontmatter (`name`, `description`). No catalog line was captured for this served skill, so the description is written from the skill's own opening section.
- "It holds no cards: the user's card goes into a checkout through the Secure Form, as the `purchases` skill says." — Atlas's Vault holds no cards, to stay out of PCI scope (.scratch/cloud-computer-grok/spec.md, The Vault), so the line says where a card goes instead.

## The Vault shipped

- When this skill was first imported, Atlas had no Vault: every step carried "Atlas can't do this step yet: the password vault" (eight lines), and an added line sent logins and cards to Take over. The Vault, the Secure Form and password managers have shipped (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md), so the can't-do lines and that line are gone and Grok's steps carry Atlas's names (renamed above). Following that ticket, the card parts are removed, since Atlas's Vault holds none.

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
