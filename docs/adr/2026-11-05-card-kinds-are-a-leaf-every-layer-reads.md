# Card kinds are a leaf every layer reads

Status: accepted (2026-11-05).

The closed list of card kinds (`CardKind`) and each kind's facts live in one leaf,
`atlas/card_kinds.py`, with one record per kind (`KindFacts`, read through `facts(kind)`). The
facts are the ones that have one value per kind and that several layers read:

- its family;
- whether it is click-only, and whether the provider accepting it means it went;
- the Mac app it runs on, and its request provider;
- whether its body names the account, and the tool its permission level belongs to;
- its Trail origin;
- its editable and revisable fields.

The store, approvals, tools, harness and API all import the leaf. The leaf imports nothing of
Atlas, and an import-linter contract in `pyproject.toml` enforces that. The wire's `ApprovalKind`
is the same type, so the desktop's generated kinds and `HELD_ACTIONS` come from it.

Before this, the list of kinds was written twice: in the store's `CardKind` and the contract's
`ApprovalKind`. About 20 sets and dicts keyed by kind held one fact each, in whichever layer needed
it: `HELD_ACTIONS`, `CLICK_ONLY`, `PAYMENTS`, `_HANDED_ON`, `DEVICE_KINDS`, `EDITABLE`, and so on.
Adding `mac_app.use` touched 42 files.

A missing kind fails type checking. The records are built by a `match` over `CardKind` that ends
in `assert_never`, because pyright doesn't check that a dict literal covers every member of a
Literal.

## Considered options

- **One record per kind holding its behaviour too:** the wire body, the executor and the Trail
  line. This is the deepest shape, but the import rules keep the executor (approvals) apart from
  the view (API) and the Trail (store), so no one module may hold all three. Each layer keeps its
  per-kind behaviour in its own typed map keyed by `CardKind` instead
  (`.scratch/card-kinds/spec.md`, Decision 1).
- **Install each layer's behaviour into the leaf as the layer loads**, as the level gate is
  installed into the registry. This would give one record, but which entries exist would depend
  on what has been imported. That order of imports is a rule people have to remember.

## Consequences

- A new kind is one more member of `CardKind`, which the type checker forces into every record
  and every per-layer map. It still needs its rebuild of the approvals table to widen its CHECK
  (left for later in the spec).
- Where two of the old sets disagreed (the edit tables, the money sets), each fact keeps its
  reader's exact members for now. Which of them is right is decided in the spec's ticket 06.
