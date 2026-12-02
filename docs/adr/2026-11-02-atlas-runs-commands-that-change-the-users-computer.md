# Atlas runs commands that change the user's computer

Amends `docs/adr/2026-10-23-atlas-runs-read-only-commands-on-the-mac-inside-a-box.md`, which kept
every command on the user's Mac inside a box that can read but never change it.

Amended by `docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md`: a coding job on the
Mac is approved once at its launch under the same Execution setting, not command by command.

A user who asks Atlas to install a tool, fix and run a script, rename a folder of files or commit
to a repository on their own computer got nothing: the box refuses every write. Grok Bot runs real
commands on the user's Mac or Windows PC under one setting per computer, and the developer chose
that on 2 Nov 2026.

Now `mac_shell` runs a command that may change the computer: zsh with the user's own environment
on a Mac, PowerShell on Windows, in the folder it names (the home folder by default), in the
foreground or as a background job Atlas checks and stops (`mac_shell_check`, `mac_shell_stop`).
Each computer has Grok Bot's Execution setting (`atlas/store/mac_execution.py`): **Ask every
time** (the default) shows the command's card, whose Always allow and Never change the setting;
**Always allow** skips that card; **Never allow** refuses. The read-only `mac_command_run` stays
for plain reads, in its box, with its card.

Always allow skips only the card that asks whether Atlas may use the computer. Auto Review checks
each command running under Always allow and can require its own card. In every mode the command
floor refuses destructive and access-changing forms it can identify in the command line
(`floor.computer_command_clear`).

## Considered options

- **Keep the read-only box alone:** safe, but the most common requests about the user's own files
  and projects can't be done.
- **The box with a write allow-list:** every tool writes somewhere different (caches, config,
  `node_modules`, `.git`), so the list would refuse ordinary work or grow until it guards nothing.
- **Grok Bot's setting without Auto Review under Always allow:** one switch would then let any
  command through; Auto Review keeps a command nobody asked for on a card.

## Consequences

- Commands run with the user's files, sign-ins and network. A program started by a command can
  make changes its command line does not show. The command floor and Auto Review inspect the
  request. They cannot enforce the program's behavior.
- [The Grok Bot research in PR #166](https://github.com/esoteria-hq/atlas-agent/pull/166) confirmed
  standing and one-time approval and Auto Review for Shell. It could not establish which sandbox
  policy Grok Bot applies to local commands.
- Background jobs keep running between turns; a desktop update waits for them, and quitting Atlas
  kills every running command, foreground or background, before it exits. A background start
  comes back at its first output (at most 10 s unless told).
- The setting lives on the server, per computer, and the Mac's Commands switch still turns
  commands off there entirely.
