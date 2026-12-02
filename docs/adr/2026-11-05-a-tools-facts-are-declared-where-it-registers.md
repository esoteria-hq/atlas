# A tool's facts are declared where it registers

Status: accepted (2026-11-05).

A tool's `register()` call is its **tool declaration**. Every fact about one tool is declared
there, in the tool's own module:

- its step words;
- its Status kind;
- the gates a call goes through (`Effects`: scope checked, reviewed on a card or mixed, tells
  people, makes a card, deletes for good, access change, acts, and when Auto Review checks it);
- how a run counts a call (`InARun`), and what the task waits on when the call ends the run;
- its row on its account's Connectors page, and which sends a draft card goes through;
- where it works on the screen;
- how a call finds the account it acts on.

Readers ask the registry (`declaration`, `effects`, `tools_where`, and one accessor per fact;
the declarations live in `atlas/tools/declarations.py`, which the registry re-exports). The
gates' facts are read by a tool's name now (`declared_now`), the rest by an old name too
(`declaration`): `declared_now`'s docstring says why. None of the tables the change was mapped
from is kept outside the registry, and a set of tools is computed from the declarations when it
is read, never at import. Some smaller per-tool tables remain in their readers' modules, listed in
`.scratch/tool-declarations/spec.md` under "Left for later". A fact every tool has (its step
words) is a required argument. A fact few tools have is optional, and its absence means none. A fact that depends on the call's arguments is a function declared beside the tool.

Before this, a tool's facts were spread over about 14 tables keyed by its name in `atlas/tools/`
and `atlas/harness/`. Adding a tool meant editing about ten files: `step_words` and `toolsets`
changed together in 43 commits in two weeks. Six tests existed only to keep the tables in step
with the registry, and they checked one direction only, so a stale name passed. The copies had
also drifted. The dispatcher, the harness and the tool each held a different list of which
UpdateOpenItems calls only read. Twice, the permission gate worked out a call's account
differently from its handler (b5a6b7275, and RunAppAction's padded `connection`), and in both
cases a call skipped the user's permission level.

## The rules stay separate

The tables were not one fact written many times. They were different rules over names that
overlap. Being "checked against the user's scope" is not the same as "changes something": the
scope check covers looks such as Screenshot. Counting as "progress for the loop guards" is not the
same as "acts for the user": progress covers the Notepad and navigation. So each rule is its own
declared field with its own name, and none was merged into a single "effect". Merging them would
have changed behaviour without anyone deciding to.

Each table was moved without changing behaviour. A dump of the old table was compared, name for
name, with what the declarations give before the table was deleted. The drift was then fixed
separately, each fix test-first: the Linear and Figma writes act, and the runs that never ask leave
out every tool that may wait on the user. What still needs a product decision is recorded in
`.scratch/tool-declarations/spec.md`, under "Left for later".

## Considered options

- **One `effect` per tool, from which every gate is derived.** Each gate would be a rule over one
  value, which is the deepest interface. The map of the tables showed the gates disagree on about
  a third of their members for reasons of their own: a read-only Subagent must keep Screenshot,
  and a card tool is gated by its card rather than by the scope check. Deriving them from one value
  would change those decisions. It stays open as its own decision, per gate.
- **Keep the tables, and add a test that checks both directions.** This would catch stale names.
  But adding a tool would still mean editing ten files, the rules would still be read in ten
  places, and the copies of a handler's account search in the permission gate would stay.
- **Declare the facts in one central table of specs, not in each tool's module.** Wording could
  then be reviewed in one place. But the tool's handler, schema and card are in its own module, and
  that is where a change to the tool is made. Wording that depends on the arguments is still
  written once, by `step_words`' helpers, which the declarations name.

## Consequences

- A new tool declares its facts in one call. Leaving out a required fact fails type checking and
  import, and so does a contradiction: a reviewed write with no card, a row for a tool through no
  account, a `waits_on` on a tool that never ends the run.
- Some leaves outside `atlas/tools` (the store, `browser_state`, `connector_action_words`) answer
  from the declarations through a lookup the registry installs as it loads, as the level gate is
  installed. Each such leaf refuses to answer before any tool has registered, instead of giving an
  empty answer.
- A call's account is found once, by the resolver its tool declares, and the permission gate and
  Auto Review's account line read that one answer. Slack, the CRM change, GitHub, Instantly and
  finance's handlers take it too. RunAppAction and a custom MCP server's call still search in
  their handlers, and so do the tools that name their account by an argument (Google, Microsoft,
  Notion, Linear and others), because which names an account answers to is a product decision.
  Each such search is within the account the gate bound, so none acts through another.
- The order of an account's rows on its Connectors page is still a list of tool names
  (`connector_actions._PAGE_ORDER`). It is the page's order, not a fact about one tool, and a new
  tool needs no entry in it.
