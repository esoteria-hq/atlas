# Tool declarations and the approval packages hold no import cycle

Status: accepted (2026-12-07).

Three import-linter contracts in `pyproject.toml` keep the tools' declarations and the
`atlas.approvals` and `atlas.connections` packages free of import cycles:

- **No cycle between the modules of approvals or of connections.** The layers contract
  (`docs/adr/2026-11-08-every-engine-module-sits-in-an-import-layer.md`) sees only top-level
  modules, so a cycle inside one of these packages passed it. Each was papered over with an import
  inside a function. Those imports are gone: what a lower module needed moved down
  (`approval_authority.waiting_card`, `card_endings.finish`), and `github.GitHubLine` is a
  Protocol standing for a `Reach`.
- **A tool's declarations are a leaf.** `atlas.tools.declarations` keeps every tool's
  `Declaration` and reaches neither the registry nor a tool module. The package imports it first,
  so a tool module it reached would load, and register its tools, out of name order.
- **The rules read a tool's declaration from declarations, never the registry.** These are
  `acts`, `tool_effects`, `run_counts`, `auto_review_calls`, `step_words` and the action
  decision's floor, edit and send policies. The registry loads most of them, directly or through
  another module, at its top, so one importing the registry back reads it half loaded. The
  contract checks indirect imports too, so a roundabout path through another module fails it as a
  direct one does.

## Considered options

- **Leave the imports inside functions.** They hid the cycles from import-linter and from a
  reader, and each broke only when a new entry order loaded the module first.
- **Allow indirect imports in the rules' contract.** One path went through `offered_toolsets`,
  which read `tools_where` from the registry. It reads it from `declarations` now, and allowing
  indirect imports would have let any new roundabout path through.
