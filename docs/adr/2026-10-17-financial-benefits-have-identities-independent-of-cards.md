# Financial benefits have identities independent of cards

Status: accepted; implemented with canonical financial records and append-only recognition.

Store a financial outcome and its distinct benefits independently of the cards, tasks and Open items that support it, with immutable valuation revisions and evidence-backed realization entries. Card identity would count the same result repeatedly, while an Open item's identity alone cannot distinguish recurring benefit periods and operational task completion from financial success; a separate benefit identity lets several cards share one result and preserves financial history after an operational item closes.

Keep deterministic calculations, revisions and financial state in `atlas/store/financial_*.py`, model-facing proposals in `atlas/tools/`, and orchestration/serialization in `atlas/api/`, using existing injected-control boundaries and scheduling. This fits the current import contracts; a model can propose a valuation or cite evidence, but cannot make a message-send receipt establish a financial result. No import boundary moves are required by this design.

The initial accounting key is the actual account, an evidenced financial resource and its finite period. Free-text scope explains the benefit but cannot create another copy of money under the same reference. Independent financial references/line items remain separate; uncertain disjoint claims on one reference are conservatively combined. A card id is only the local anchor for nonfinancial informational findings.
