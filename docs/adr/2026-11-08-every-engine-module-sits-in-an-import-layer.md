# Every engine module sits in an import layer

Status: accepted (2026-11-08).

Every top-level module of the engine (`atlas/`) sits in one layer of a single import-linter
`layers` contract, the first in `pyproject.toml`. The layers run from the CLI down to a base of
small modules that import nothing of Atlas outside it, and a module imports only the layers below
it. The contract is `exhaustive`, so `lint-imports` fails a module in no layer as well as an
import that points up. Its guidance is one text for every break, saying how to fix either kind;
`tests/scripts/test_import_layers.py` fails the same missing module and names the lowest layer it
may sit in, given the Atlas modules it imports.

Before this, 24 `forbidden` contracts named about a dozen of the engine's modules. A new module
was covered by none of them, so an agent could import anything from anywhere and the error, when
one came, named only the contract.

The layers were read off the import graph as it stood, so the contract passed on the day it
landed. The upper layers join siblings by `|`, so they import none of each other, where they must
stay apart: the commands, the programs, the gateway and the machine broker, what the API offers
besides the chat, approvals and mail evidence, the store and the provider clients. The commands'
shared helpers and the lower layers join siblings by `:`, so they may import each other: a new
import between two of them moves nothing. Two cycles stood in the way. `atlas.canvas_sources` and
the tools imported each other; it reads the tool registry to say which tool may be a Canvas's
live source, so it moved into the tools as `atlas.tools.canvas_sources`. `atlas.rerun_state` read
the harness's Task authority, and the harness's run record read it back to capture a Rerun's
state; it belongs to the harness, so it moved there as `atlas.harness.rerun_state`. The contract
ignores no import.

## Considered options

- **More `forbidden` contracts, one per new module.** That is what was there, and it covers only
  what someone remembered to add.
- **A layer for each module's depth in the graph.** Mechanical, but a layer named "depth 7" tells
  an agent nothing. The layers are named for what they hold: the CLI's commands, the programs,
  the harness, the tools, approvals, the store and integrations, the configuration and the apps
  table, the rules and tables those read, and the base.
- **`|` between the siblings of every layer.** It held on the day it landed, but then one new
  import between two lower siblings moves the importer, and everything that imports it, up a
  layer. Nothing needs those siblings kept apart, so the lower layers use `:`.

## Consequences

- A new module, or a new import between modules, may mean moving a module up a layer: when it
  imports a layer above its own, or a `|` sibling. The test's message says where it goes.
- A cycle between `:` siblings fails a second contract, "No cycle between top-level engine
  modules" (`acyclic_siblings` over `atlas`, depth 0), which forbids a cycle between any two
  top-level modules.
- The older `forbidden` contracts stay: they say more than the layers do (the gateway and the
  brokers reach nothing of the engine, the harness reaches the tools only through the registry,
  some leaves import not even `paths`).
