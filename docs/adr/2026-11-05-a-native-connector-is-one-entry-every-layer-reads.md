# A native connector is one entry every layer reads

Status: accepted (2026-11-05).

Each of Atlas's own connectors (Google, Slack, HubSpot, Stripe, Navan and the rest, and Custom
MCP) is one `NativeConnector` in a leaf, `atlas/native_connectors.py`, as each app of the apps
table is one `App`. The entry holds the facts that are data: its id, the name the user knows it
by, its tile (name, shelf, line, what it reads and may draft, key help, settings), how it
connects, the key file's names for Esoteria's client, its finance switch's default and whether an
admin link is offered. The store's provider names, the Connectors page's tiles and lines, the
finance switches, the providers set up from the key file and the order Settings offers the
sign-ins in (the Connectors page's: the leaf's `SHELVES`, then each shelf's entries) are derived
from it. The leaf imports nothing of Atlas but the apps table's entry types, and an
import-linter contract in `pyproject.toml` enforces that.

The behaviour stays in its layer, as card kinds keep theirs
(`docs/adr/2026-11-05-card-kinds-are-a-leaf-every-layer-reads.md`): a provider's sign-in in
`integrations/providers._DEFINITIONS`, its clients in `connections/reach._CLIENTS`, a company
admin's refusal in `api/sign_ins._ADMIN_GATES`. The store reads the entries, so the leaf can hold no
function from the layers above it, and `atlas.connections` stays its own layer
(`docs/adr/2026-10-09-connections-in-use-are-their-own-package.md`). Each layer's map is checked
against the entries as it is imported and raises naming the id, so a connector that signs in
with no sign-in, or one with no clients, fails as the engine starts.

Before this, a native connector's facts were spread over a dozen places keyed by its id.
Connecting Navan touched 28 files and Xero 38, and ten modules of `atlas/connections/` only
passed a finance app's integration to the factory that made its clients.

## Considered options

- **The entry holds its sign-in and clients too.** The deepest shape, but the store imports the
  entries for the names, and the store may import neither integrations nor connections.
- **A `Literal` of the native ids in the leaf**, so per-layer maps are typed by it. The ids would
  then be written twice in one file. They are written once; the wire's `Provider` and
  `KeyProvider` stay written out (pyright and `gen_contracts` need a static `Literal`, and their
  order is the generated TypeScript's), and a test keeps them equal to the entries and the apps
  table.
- **Replacing the connections table's provider CHECK with a check in code.** It would end the
  rebuilds that widen it (23 so far), but dropping a CHECK is a contract migration and gives up
  the store as the last line of defence. It is left to the user (`.scratch/connector-entries/spec.md`,
  Decisions for the user); the test of the CHECK reads it from a migrated database and names the
  migration a new provider needs.

## Consequences

- A new native connector is its entry, its sign-in or key definition, its clients, its id in the
  wire's literal and in a rebuild of the connections table, and on the desktop its sign-in hosts
  and hint (both `Record<Provider>`, so `typecheck` fails until they are there). Each missing piece
  fails at import, in a test or in typecheck, naming it.
- Settings and onboarding offer the sign-ins in the Connectors page's order (the user decided on
  2026-11-06, `.scratch/small-decisions/spec.md`), so no list of the sign-ins is kept by hand.
