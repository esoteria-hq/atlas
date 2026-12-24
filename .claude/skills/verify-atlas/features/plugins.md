# Plugins

Plugins is the unified hub in the left rail combining the specialist `Teammates` catalog, the `Skills` browser and creator, and the `Connectors` tab.

## Sub-features

- `plugins-header` Heading `Plugins`, `list "At a glance"` (`<N> teammate(s)`, `<N> skills`, `<N> connected apps`), `button "Custom teammate"`, and `tablist "Plugins sections"` (`tab "Teammates <N>"`, `tab "Skills <N>"`, `tab "Connectors <N>"`).
- `plugins-teammates` `region "On your team"` listing active teammates (`Open chat`, `On team`, `Inspect`) and `region "Add a specialist teammate"` with `searchbox "Search teammates"`, `tablist "Teammate categories"` (`All categories`, `Sales`, `Marketing`, `Recruiting & People`, `Operations`, `Engineering`, `Product`, `More`), and template `article "<name>"` cards with `button "Add <name> to team"`.
- `plugins-skills` `tab "Skills"` listing available and custom skills with search, filtering, and creation (`NewSkillModal`).
- `plugins-connectors` `tab "Connectors"` embedding the connected apps and `Add an app` catalog (without `Other ways in` CSV drop; standalone `Connectors` via ⌘K keeps `Other ways in`).

## How to get to it (user POV)

- Left rail `navigation "Atlas"` › `group "Records"` › `button "Plugins"`.
- ⌘K (`Search or ask`) › `Plugins`, or `$V say "open plugins"`.

## Driving it with atlas-verify

Preconditions: baseline run (or seeded productivity run with `fixture connect`).

- **Open Plugins and verify Teammates tab.** `$V click button Plugins --exact --in navigation:Atlas`: `$V title` reads `Plugins · Atlas`; `tablist "Plugins sections"` shows `Teammates`, `Skills`, and `Connectors` with counts; `region "On your team"` lists `article "Atlas"`; `region "Add a specialist teammate"` shows `searchbox "Search teammates"` and category tabs.
- **Switch to Skills tab.** `$V click tab Skills`: renders the skills search and catalog.
- **Switch to Connectors tab.** `$V click tab Connectors`: renders connected apps and `Add an app`.
- **Proof.** `$V screenshot plugins/<step>`, `$V snapshot plugins/<step>`.

## Gotchas

- `Plugins › Connectors` intentionally omits `<OtherWaysIn />` (`Drop a contacts CSV`); open standalone `Connectors` via ⌘K (`Search or ask` › `Connectors`) for CSV drop tests.
- Not driven yet: installing a specialist teammate template from the catalog, creating or editing a custom skill via `NewSkillModal`.
