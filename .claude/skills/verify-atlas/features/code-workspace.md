# Code workspace

The Code workspace switches the left rail's session list into repository-grouped coding threads with a worktree bar, 2-pane split cockpit, and a collapsible workspace panel (`Changes`, `PR`, `Terminal`, `Browser`).

## Sub-features

- `code-mode-toggle` Rail header segmented buttons `button "Chat"` and `button "Code"` swap the rail's `Chats` list for `region "Code"`.
- `code-home` with `Code` chosen and no thread open, the page is `CodeHome`: the repository first (`Repository: <name>`), then the box, then `list "Start with"` (what that repository needs now) and `Recent branches`. The first message starts a thread there and opens it.
- `code-rail` Inside `region "Code"`: `button "Import from Claude Code, Codex, or Antigravity"` (`CodeImportDialog`), `button "Attach a repository"` (and empty-state `button "Attach a repo to code"`), repository groups with new-thread / new-worktree-thread buttons, live status indicators, and `Open in split` toggles.
- `code-cockpit` Opening a Code thread shows `CodeWorktreeBar` (branch/worktree selector, machine selector, `Toggle workspace panel`), `CodeWorkspacePane` (`Changes` diff viewer, `PR` panel with CI status, `Terminal` PTY tabs and presets, `Browser` native preview), and optional 2-pane `CodeSplitPane`.
- `code-shortcuts` `⌘/` (`Ctrl+/`) opens `ShortcutsModal` with customizable Code & Workspace shortcuts.

## How to get to it (user POV)

- Click `button "Code"` in the rail header (`navigation "Atlas"`).
- ⌘K (`Search or ask`) › `Switch to Code`.
- From a teammate's `TeammateCodeCard` or `About <teammate>` › `Coding sessions`.

## Driving it with atlas-verify

Preconditions: baseline run (or seeded productivity run).

- **Switch to Code mode.** `$V click button Code --exact --in navigation:Atlas`: `button "Code"` shows `[pressed]`; `region "Code"` renders `button "Import from Claude Code, Codex, or Antigravity"`, `button "Attach a repository"`, and (when no repo is attached) `button "Attach a repo to code"`.
- **Switch back to Chat mode.** `$V click button Chat --exact --in navigation:Atlas`: `button "Chat"` shows `[pressed]` and `Chats` returns.
- **Proof.** `$V screenshot code/<step>`, `$V snapshot code/<step>`.

## Gotchas

- `coding-jobs.md` covers `Settings › Coding` harnesses and in-chat `CodingJobCard`/`CodingJobView`/`CodingJobDiff`; this file covers the `Code` workspace mode in the rail and cockpit.
- Attaching a repository opens the OS native folder picker (`desktop/src/main/`), so scripted runs need a repository seeded via `code_session` / workspace RPC rather than clicking through the OS dialog.
- Not driven yet: attaching a real local git repository via RPC, `CodeImportDialog`, `CodeWorkspacePane` (`Changes`, `PR`, `Terminal`, `Browser` tabs), and `CodeSplitPane`.
