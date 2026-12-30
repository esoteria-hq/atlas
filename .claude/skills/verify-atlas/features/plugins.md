# Plugins

Plugins is one page of three tabs, each a lane walked sideways: `Teammates`, `Skills` and `Connectors`. Connectors opened by its own name (⌘K, the account menu, a link) is this page with that tab in front.

## Sub-features

- `plugins-head` Heading `Plugins`; one row with `tablist "Plugins sections"` (`tab "Teammates <N>"`: who is on the team; `tab "Skills <N>"`; `tab "Connectors <N>"`: apps that work now, with `, <N> needs you` in its name while one waits), a search box at the right end, and `button "Go to: <group>"` beside it when the lane has more than four groups. A tab has no number until Atlas has answered. The head's own key is `New teammate`, `New skill` or `Add a connector`.
- `plugins-teammates` `region "On your team"` (Atlas first), then a region for each line of work with the specialists to add. Each person is an `article` that opens their window; a specialist's `button "Add <name> to team"` moves their card to the team, the tab's count follows, and the toast offers `Open chat`.
- `plugins-skills` A region for each line of work (`Your skills`, `Sales`, `Marketing`, `Finance`, `Operations`, `Research`, `Documents`, ...), each skill an `article` tile. Its `switch "<skill>"` is drawn under the pointer or the keyboard, and always on a skill that is off (`data-off`). Return opens the skill, Space flips it. A switch held and drawn over others sets them all, with one Undo.
- `plugins-connectors` `region "Needs you"` (apps that stopped, or with something left to set up; gone when none does), `region "Connected"`, `region "Add an app"` holding a region for each kind of app, and `region "Other ways in"` (`Drop a contacts CSV`, `Drop your LinkedIn connections`).

## How to get to it (user POV)

- Left rail `navigation "Atlas"` › `group "Atlas"` › `button "Plugins"`.
- ⌘K (`Search or ask`) › `Plugins`, or `$V say "open plugins"`.

## Driving it with atlas-verify

Preconditions: baseline run (or seeded productivity run with `fixture connect`).

- **Open Plugins and see the team.** `$V click button Plugins --exact --in navigation:Atlas`: `$V title` reads `Plugins · Atlas`; `region "On your team"` lists `article "Atlas"`.
- **Add a specialist.** `$V click button "Add <name> to team"`: one `article "<name>"`, now in `On your team`; the `Teammates` tab counts one more.
- **Skills.** `$V click tab Skills`: a region for each line of work. Type in `searchbox "Search skills"`: tiles narrow as you type; Return opens the only one found. Focus a tile and press Space: `switch` flips at once.
- **Connectors.** `$V click tab Connectors`: what waits, what is connected, then what can be added. `button "Connect <app>"` opens its window.
- **Proof.** `$V screenshot plugins/<step>`, `$V snapshot plugins/<step>`.

## Gotchas

- `Find` narrows a lane and never hides the menu's groups: a group with none left reads `0`, and picking it clears Find.
- Groups are side by side: one off to the right is in the page but out of view. `$V click` scrolls to it; a screenshot doesn't.
- `Drag to set several` is said once on a computer (`atlas.taught.switch-sweep`).
- With Atlas out of reach there is one line, `Atlas couldn't read your <...>. Nothing was changed.`, and no counts.
