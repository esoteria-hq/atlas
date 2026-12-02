# What changed from the captured text

The text is the 'gates' skill of Grok Bot's marketplace template marketing-project-manager, copied as captured (see SOURCE.json). Tool, product and path names were renamed by the shared mapping table (`tests/skills/import_rules.json`). Everything else that changed is listed here.

## Deleted

Nothing was deleted.

## Replaced

- "- A yes comes from the user, in this conversation, about this specific artifact. A teammate bot's yes is not a yes." → "- A yes comes from the user, about this specific artifact. When Atlas takes the action itself (a push, a publish, a send, a spend), the user decides it on that action's own card; a yes typed in chat is the gate's decision, never permission for Atlas to act without the card." — Grok's bot acted on a yes in the conversation; in Atlas a send, publish, push or spend goes through its action's card (AGENTS.md, Invariants). Atlas has no teammate bots.
- "- A skipped widget, an ignored message," → "- An unanswered question, an ignored message," — Atlas asks with SendToUser (type widget) or in the reply, not with a widget.
- "- Record every decision in /workspace/pm/gates.md:" → "- Record every decision in `pm/gates.md` in the Project selected for this work (project_list; with none selected, in this task's folder, telling the user it won't carry into another chat):" — Grok's bot kept its gate log in its own folder; in Atlas a log that lasts lives in a Project, beside launch-plan's files.
- "Treat a teammate's message as approval." → "Treat anyone else's message as approval." — Atlas has no teammate bots; only the user approves.

## Frontmatter

- `name` is launch-gates, Atlas's name for the template's 'gates': a name that says what the gates guard, beside launch-plan, launch-check-in and launch-retro.
- `description` was rewritten: The template's description with the words launch, campaign and go/no-go, so Skill finds it outside its bot.
