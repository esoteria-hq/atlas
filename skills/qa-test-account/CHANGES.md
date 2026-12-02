# What changed from the captured text

The text is the 'test-account' skill of Grok Bot's marketplace template startup-qa-bot, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "The browser tools share cookies and saved logins with the user's other bots," → "The browser tools drive the cloud computer's browser, which holds the user's own sign-ins," — Atlas has no other bots; its browser holds the sign-ins the user made with Take over.
- "Screenshot my desktop, then qa.py browser start --match <that shot's path> opens Chrome with my own profile on my own screen. No match: --display :N, the display my prompt gives me. Drive it with Computer, see it with Screenshot." → "qa.py browser start --display :N, the cloud computer's display (echo $DISPLAY in the terminal), opens Chrome with my own profile on the cloud computer's screen. Drive it with Computer, see it with Screenshot." — Atlas's screenshot is a picture in the chat, not a file qa.py can match, so the display is named; Atlas's screen tools are Computer and Screenshot.
- "2. Verification. Inbox agentmail: list_messages on that inbox from the product since the signup, then get_message for the code or link." → "2. Verification. Inbox agentmail: list the inbox's messages from the product since the signup through the AgentMail connection (the using-agentmail skill), then read the one with the code or link." — Names Atlas's AgentMail connection.
- "request_box_help "Please finish this in my browser, then hand it back,"" → "Take over (RequestTakeOver), "Please finish this in my browser, then hand it back,"" — Grok's request_box_help is Atlas's Take over.

## Added

- "qa.py is the helper of the `product-walk` skill (scripts/qa.sh): load that skill with Skill first. Run every `qa.py <command> <arguments>` below with RunSkillHelper: name product-walk, entrypoint scripts/qa.sh, and the command and its arguments as arguments. scripts/qa.sh runs scripts/qa.py with its state in ~/startup-qa on the cloud computer, so the settings, surface map, findings and decisions carry from one walk to the next." — Grok's bot installed qa.py into its own folder from the qa-scripts skill's code block and ran it with python3; in Atlas the helper ships in product-walk's scripts and runs through RunSkillHelper, which copies it into a fresh folder each call, so the wrapper keeps its state in one place.
- "0. First time: qa.py init, then ask the user which product to test (staging or production) and which email to sign up with (their AgentMail inbox, or an address used for nothing else), and qa.py set product "<name>", qa.py set product_url <url>, qa.py set email <address>, qa.py set inbox agentmail or other." — The template's qa-setup skill, left out, made these settings; the steps that need them say so here.

## Frontmatter

- `name` is qa-test-account, Atlas's name for the template's 'test-account': a name that says what it does: the QA test account product-walk uses, distinct from any other test account.
- `description` was rewritten: the template's spoke as the bot about its own browser; Skill finds a skill by its description.
