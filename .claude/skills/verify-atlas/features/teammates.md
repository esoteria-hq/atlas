# Teammates

Persistent teammates live in the left rail's `Team` section (`Atlas` is the Primary teammate, plus any custom or marketplace teammates the user adds). Each teammate keeps its own persistent chat, standing instructions, routines, memory, and coding sessions.

## Sub-features

- `teammate-rail` Left rail `button "Team"` collapse toggle, `button "Add a teammate"`, `list "Team"` rows (`button "<name>"`, unread dot with `aria-label="<name>, unread"`, live working/coding indicators, `button "More options for <name>"`).
- `teammate-chat` Opening a teammate row shows `<name> · Team · Atlas`, top-bar `button "Toggle chat panel"`, header `button "About <name>"` (`<h1><name></h1>`), `log "Messages"` (with welcome quick replies when empty), `textbox "Message <name>"`, and `button "Talk to <name>"` (swaps to `Send` when text or files are ready).
- `teammate-about` Clicking `button "About <name>"` opens `dialog "About <name>"` (`TeammateDetailsView`): profile summary (`Primary · <N> active routines`), `Edit`, `More actions for <name>`, `Standing instructions` (`Add instructions`), `Routines · <N>` (`Ask in chat`, `list "Teammate routines"` with Run now, More options, Pause switch), `Coding sessions` (when coding sessions exist), and `Memory` (`Rule` / `Journal`, `textbox "New memory fact"`, `Add`, starter pills).
- `teammate-portrait` on `Plugins`, in the new teammate's window and in their details a teammate is drawn large: their mark in a rosette of fine lines, the same for a name everywhere.
- `teammate-new` Clicking `button "Add a teammate"` in the rail or `button "New teammate"` on `Plugins` › `Teammates` opens the creation modal (`NewTeammateDialog`) to name and configure a new teammate.
- `teammate-coding-card` In-chat `TeammateCodeCard` shows live Atlas Code session progress inside a teammate chat and links back to the Code workspace.

## How to get to it (user POV)

- Left rail `navigation "Atlas"` › `list "Team"` › click a teammate (`Atlas`, or any added teammate).
- Left rail `button "Add a teammate"`, or `Plugins` › `Teammates` › `button "New teammate"` / `Add <template> to team`.
- ⌘K (`Search or ask`) › `Team` scope or `New teammate`.

## Driving it with atlas-verify

Preconditions: baseline run (or seeded productivity run).

- **Open Primary teammate chat.** `$V click button Atlas --exact --in navigation:Atlas`: `$V title` reads `Atlas · Team · Atlas`; `button "About Atlas"` renders the `<h1>Atlas</h1>` header; `textbox "Message Atlas"` and `button "Talk to Atlas"` render at the foot.
- **Inspect About modal.** `$V click button "About Atlas"`: opens `dialog "About Atlas"` showing `Standing instructions`, `list "Teammate routines"`, and `Memory` (`Rule`/`Journal`, `textbox "New memory fact"`). `$V press Escape` closes it.
- **Open Add a teammate.** `$V click button "Add a teammate" --exact --in navigation:Atlas`: opens the new-teammate modal; `$V press Escape` closes it.
- **Confirm via engine.** `$V rpc teammate.list '{}'` lists `Atlas` (`is_primary: true`) and any added teammates.
- **Proof.** `$V screenshot teammates/<step>`, `$V snapshot teammates/<step>`, `rpc teammate.list '{}'`.

## Gotchas

- `Atlas` is the Primary teammate (`ensure_primary` creates it on mount) and cannot be deleted.
- Visiting an empty Primary teammate triggers `teammate.kickstart` on a live model; on scripted `productivity`, it leaves the welcome quick replies ready without a model reply.
- Not driven yet: creating/editing/hiding a custom teammate, `Coding sessions` list and in-chat `TeammateCodeCard` live updates (`teammate.code_sessions`).
