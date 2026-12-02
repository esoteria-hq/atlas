# The desktop checks the gateway's account answers, and trusts the engine's frames

The desktop and the website read four gateway answers (AccountView, PlanView, BillingView,
AccountSignOutResult) through guards that `scripts/gen_contracts.py` generates from their Pydantic
models, so an answer in another shape is refused instead of being used under a false type; a
refused read is no answer (`readAccount`, `readPlan` and `readBilling` give null, and Settings
leaves its account and plan sections out, as with no gateway; access itself follows the engine,
not these reads), and a refused sign-out fails as one that couldn't be read. The engine's
socket frames stay trusted (`desktop/src/shared/engine-client.ts`): one guard that wrongly
refused a frame would stop chat, cards and every page, where a refused account read costs only
those sections.

## Consequences

A guard refuses a field missing or a word it doesn't know, while extra fields still pass. So for
these four answers: deploy the server before releasing a desktop that reads a new required field;
and a new word in one of their lists (a plan state, a sign-in provider) leaves released desktops
without those sections until they update, so raise the server's minimum client version
(`/client/compatibility`) in the same change when the sections matter for it.
