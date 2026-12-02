# Every tool takes Grok Bot's format

Every tool Atlas registers is named PascalCase with the verb first (`SearchSlack`, `CreateLinearIssue`), except six bare nouns Grok Bot uses (`Shell`, `Read`, `Skill`, `Screenshot`, `Task`, `Computer`). Every tool has a description and every argument has its own. Where a tool does the same job as one of Grok Bot's, it takes Grok Bot's name, arguments and description word for word, with product words changed (box to cloud computer, MCP server to connector, box help to Take over, Grok Bot to Atlas). Each thing Atlas owns (memory, routines, skills, the Rolodex, Open items, brief notes, campaigns) has one `Update…` tool with an `action` argument. `Edit…` is for one change to something the user owns. Old names exist only in the old tool names map, `atlas/tool_names.py`. We chose this so Grok Bot's tested prompt text works unchanged, and so that one job has one name everywhere. Before this, chat had 227 snake_case tools with descriptions in several styles, the same job had different names in different places, and the tools that overlapped Grok Bot's took different arguments (`.scratch/atlas-harness-v2/spec.md`, Tools).

`tests/tools/test_tool_format.py` checks every registered tool's name and descriptions, with no allow-list. It also checks that every old name reaches a registered tool, that no tool is registered under an old name, and that engine code names no old name outside the old tool names map.

## Considered options

- **Keep snake_case.** This is the cheapest option, but Grok Bot's prompts name its tools in PascalCase. Every sentence we took would need rewording, and we would have to check each rewording again.
- **Rename only the tools that match Grok Bot's.** This leaves two naming styles in one tool list. The model would see `SearchEmailThreads` beside `rolodex_search`, and every new tool would raise the question of which style to use.
- **Join the old words, as the Atlas-only tools were renamed on 30 Oct** (`rolodex_search` to `RolodexSearch`). This keeps the noun first, while Grok Bot puts the verb first (`SearchPlugins`, `CheckSubagent`). Those names were replaced before they shipped.

## Consequences

- The old tool names map stays as long as stored data may name an old tool. That data includes a session's pinned tools and history, a saved Auto Review rule, a card's payload, an Auto Review block, a permission level, a campaign operation, a reviewed call's receipt, a skill's `requires_tools`, and a task step the desktop shows. Code that decides permission from a stored name resolves it through the map (`current_name`, `current_tool_call`, `old_names`). It never compares the stored name as written.
- The desktop keeps an old name next to its new name only where it reads stored history: the Notepad and chore step sets (`session/steps.ts`), the Screen's tools and Take over (`screen/screen-words.ts`, `store/screen.ts`), and Compose's restored question (`compose/engine.ts`).
- The skills bundled with Atlas, and the imported Template skills, were rewritten to the new names. A user's own skill still loads, because its `requires_tools` are resolved through the map.
- The test checks names and descriptions only. It does not check that a description says when not to use the tool and what it returns, so reviewers keep that.
