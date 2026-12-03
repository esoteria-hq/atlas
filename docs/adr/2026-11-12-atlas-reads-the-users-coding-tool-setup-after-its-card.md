# Atlas reads the user's Coding tool setup after its card, under Files

When the user asks Atlas to look at how they use Claude Code or Codex, Atlas calls
`FetchConnectedActivity` (at most 40 items, `source` `claude_code` or `codex`). The read happens on the user's
Mac, after the user's Allow on the call's own card in chat, and only names and the user's own
prompts, shortened, leave the Mac: MCP connector names and transports, plugins, skill and command
names, recent prompts, never a secret, link, file path, email or the assistant's replies. The
desktop reads each tool's own setup files, honouring `CLAUDE_CONFIG_DIR` and `CODEX_HOME`.

Three choices shape it:

- **Under Files, not a switch of its own.** The setup is files on the user's Mac, so the device
  line's `coding_tools.read` belongs to Files (`mac_files`), on by default on a Mac. A new switch
  would mean a new device connector, which an older engine refuses in a newer desktop's hello and
  which needs its own tile and settings; the card already asks each time. The tool is offered only
  while a Mac with Files on is on the line.
- **Its own card, every time.** The call holds itself on its card as Shell on the Mac does
  (`context.prepare_review`), and the card reaches no one and is no ordinary edit, so no
  permission level, rule or Auto Review lets it go without the user's Allow. There is no Always
  allow: each read gets its own approval card.
- **Only in chat.** It is never called proactively: Atlas offers it to the chat toolset alone, so no routine, Wake-up, Round,
  Coordinator or Subagent can call it, whatever the model decides.
