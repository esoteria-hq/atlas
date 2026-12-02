# What changed from the captured text

The text is Grok Bot's, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`, from `.scratch/skills-upgrade/spec.md`, "The mapping table"). Everything else that changed is listed here: each deletion with the removed text and why, each rename of a phrase rather than a single name, and each "Atlas can't do this step yet" line added above a step that needs something Atlas lacks.

## Deleted

- "- Note: the in-chat form card may not render on mobile; if the user says they can't see it, say so plainly and offer desktop chat or Take over (`RequestTakeOver`) as the fallback." — Atlas has no mobile chat; it runs in the desktop app.
- ", except a shipping address for an order card checkout, which the `purchases` skill collects with a contact form" — False about Atlas: Atlas has no order card, and its Secure Form has no contact kind (atlas/api/contracts/secure_forms.py, SecureFormFieldKind), so a shipping address is asked in chat like the other contact details, and the `vault` skill covers looking it up first.

## Renamed beyond single names

- "send RequestUserForm for the fields" (description) became "send the Secure Form (RequestUserForm) for the fields". Names the form the tool shows as well as the tool (mapping table: RequestUserForm → RequestUserForm).
- "call the first-party RemapUserFormTargets tool through CallDynamicTool (namespace "cursor") with each fieldId" became "call RemapSecureFormFields with each fieldId". Grok's remap tool is Atlas's RemapSecureFormFields, called directly (mapping table: RemapUserFormTargets → RemapSecureFormFields).
- "press-and-hold I'm-human button (holdDurationMs)" became "press-and-hold I'm-human button (ClickElement with mode hold and hold_ms)". ClickElement's hold mode takes hold_ms (atlas/tools/cloud_computer_schemas.py).

## Replaced

- "that no saved login, connected password manager, or saved card fills," → "that no saved login or connected password manager fills," — Atlas's Vault holds no cards (.scratch/cloud-computer-grok/spec.md, The Vault).

## Added

- Atlas frontmatter (`name`, `description`). The description is the captured catalog line, with request_box_help and RequestUserForm renamed by the table.

## The Vault shipped

- When this skill was first imported, Atlas had no Secure Form: twelve steps carried "Atlas can't do this step yet: the password vault", an added opening line sent every private value to Take over, the description said so, contact details were looked up in memory and the Rolodex instead of the `vault` skill, and the captcha attempt and the value-sent-in-chat line were deleted. The Vault and the Secure Form have shipped, and Atlas attempts captchas first (.scratch/cloud-computer-grok/issues/15-turn-on-imported-sign-in-skills.md, 16-captchas-attempted-first.md), so the can't-do lines, the opening line and those edits are gone, and Grok's text is back with Atlas's names (renamed above).

## Tool names in v2

- Tool names and tool families use the shared v2 mapping in `atlas/tool_names.py`, including SendToUser widgets and the merged Update tools. The capability and privacy corrections recorded above still apply.
