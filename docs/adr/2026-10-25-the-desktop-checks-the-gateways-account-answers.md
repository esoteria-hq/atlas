# The desktop checks the gateway's account answers, and trusts the engine's frames

The desktop and the website read four gateway answers (AccountView, PlanView, BillingView,
AccountSignOutResult) through guards that `scripts/gen_contracts.py` generates from their Pydantic
models, so an answer in another shape is refused instead of being used under a false type; a
refused read of the Plan or Billing is no answer (`readPlan` and `readBilling` give null, and
Settings leaves its plan section out, as with no gateway; access itself follows the engine, not
these reads), and a refused sign-out fails as one that couldn't be read. The engine's
socket frames stay trusted (`desktop/src/shared/engine-client.ts`): one guard that wrongly
refused a frame would stop chat, cards and every page, where a refused account read costs only
those sections.

## Consequences

A guard refuses a field missing or a word it doesn't know, while extra fields still pass. So for
these four answers: deploy the server before releasing a desktop that reads a new required field;
and a new word in one of their lists (a plan state, a sign-in provider) leaves released desktops
without those sections until they update, so raise the server's minimum client version
(`/client/compatibility`) in the same change when the sections matter for it.

## Amendment, 2026-12-07

A refused read of the Account now fails instead of giving null, as does a gateway out of reach or
any answer but 200 or 404 (`readAccount`, `desktop/src/main/account.ts`). Null is kept for what it
says: no server set up, or the engine's own 404 where no gateway fronts it. Sign out reads it to
choose its words, and a hosted Account read as null would tell the user that signing out ends
every computer on a self-hosted Atlas.
