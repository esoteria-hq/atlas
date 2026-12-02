# Tools are found by folder

Status: accepted (2026-11-14).

A new tool used to mean a new file and a line in a 146-line import list in
`atlas/tools/__init__.py`, which imported 146 of the folder's 277 modules. A tool whose module
nothing imported never registered. Now the tools package imports every module in `atlas/tools/`, in
name order, so a new tool is a new file and its `register` call is its whole declaration
(`docs/adr/2026-11-05-a-tools-facts-are-declared-where-it-registers.md`). This is Dune's way: "the
build collects them; there is no shared registry file", and "the app checks the catalog when it
starts and each error names the fix" (`~/code/atlas-studies/grokbot/DUNE.md`, lines 60 and 74).

Start refuses three mistakes, each naming the file and what to do: a module that fails to import, a
second tool registering a taken name (both files named), and a file in a subfolder that registers a
tool, which the folder's import never reaches. `tests/tools/test_tools_found_by_folder.py` holds
each. The order tools register in reaches the model and its prompt cache, so the move was pinned:
every declaration in order and every toolset's definitions came out byte-identical before and after.
Five modules that loaded on the first tool call now load at start, about 10 ms.

## The exception: Subagent groups are a list by name

Which tools a Subagent gets stays an explicit list in `atlas/tools/subagent_types.py`, not a fact on
each tool. Before, the executor's work was every tool no other group named, so a new tool (a send
among them) reached executor and knowledgeWork with nobody deciding. Its 166 tools are now named in
`_WORK`, and the move left every Subagent's manifest byte-identical. A tool in no group reaches no
Subagent, and `tests/tools/test_subagent_manifests.py` fails naming it and where it goes. So a new
tool is a new file plus a line in that list: a tool reaches a Subagent only because someone put it
there.

## Consequences

- Every module in `atlas/tools/` is imported at start. A module that is no tool's and must not load
  there moves out of the folder.
- The tools guide's checklist for a new tool names both steps: the file, and its Subagent group.

## Considered options

- **Keep the import list.** Rejected: it was the one shared file every new tool edited, and a tool
  it missed registered only if something else imported its module.
- **Declare a tool's Subagent group on its `register` call.** It would make the group a fact like
  the others, and a new tool would touch one file. Not taken here: the list was a pure move that
  could be proved byte-identical, and each group's written reason for what it withholds stays beside
  the tools it names, read in one file. Moving the group onto `register` remains open.
