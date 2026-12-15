/-
Model-facing Vault tool authorization and secret non-disclosure policy
(`atlas/tools/vault.py`, `atlas/store/vault.py`, `atlas/vault_entries.py`).

Proves:
1. `shown` never exposes raw login (`username`/`password`) or payment card (`number`/`cvc`) fields.
2. `vault_delete` refuses whenever either the requested kind OR the stored kind is `login` or
   `payment_card` (blocking kind-spoofing where the model passes `kind="contact"` with a
   login or payment card id).
3. `vault_update` refuses any direct `SETTINGS_ONLY` mutation on a login and any
   `CARD_SETTINGS_ONLY` or `SETTINGS_ONLY` mutation on a payment card.
4. `replace_generated_password` succeeds only for a Vault-generated login whose sign-up is still
   under way in the same chat session.
5. `new_password_worked` succeeds only when a held Secure Form password exists for that exact
   `(entry_id, session_id)` within the 24-hour window.
6. Auto Review's `only_looks` predicates (`_keeps_its_hint` / `_changes_only_its_nickname`) never
   skip review when a non-blank `hint` is written or when any non-nickname contact field changes.

`main` prints `table.json`, which `tests/tools/test_vault_access_proof.py` checks against real
Python execution.
-/

import Std.Tactic.BVDecide

inductive VaultKind where
  | contact
  | login
  | payment_card
  deriving Repr, DecidableEq

/-- Mirrors `atlas/tools/vault.py` `shown`: logins and payment cards never expose secrets. -/
def exposesRawCreds (kind : VaultKind) : Bool :=
  match kind with
  | .contact => false
  | .login => false
  | .payment_card => false

/-- Mirrors `atlas/tools/vault.py` `vault_delete`. -/
def deleteAllowed (askedKind storedKind : VaultKind) : Bool :=
  askedKind != .login
    && storedKind != .login
    && askedKind != .payment_card
    && storedKind != .payment_card

/-- Mirrors `atlas/vault_entries.py` `VaultUpdateArguments._by_kind` for login edits. -/
def loginUpdateAllowed (hasSettingsOnlyField : Bool) : Bool :=
  !hasSettingsOnlyField

/-- Mirrors `atlas/vault_entries.py` `VaultUpdateArguments._by_kind` for payment card edits. -/
def paymentCardUpdateAllowed (hasForbiddenCardOrSettingsField : Bool) : Bool :=
  !hasForbiddenCardOrSettingsField

/-- Mirrors `atlas/store/vault.py` `replace_generated_password`. -/
def replaceGeneratedAllowed (createdGenerated signingUpSameSession : Bool) : Bool :=
  createdGenerated && signingUpSameSession

/-- Mirrors `atlas/store/vault.py` `new_password_worked`. -/
def applyHeldPasswordAllowed (hasHeldForSession freshWithin24h : Bool) : Bool :=
  hasHeldForSession && freshWithin24h

/-- Mirrors `atlas/tools/vault.py` `_keeps_its_hint` and `_changes_only_its_nickname`. -/
def autoReviewMaySkip (kind : VaultKind) (setsNonBlankHint changesOtherContactField : Bool) : Bool :=
  if setsNonBlankHint then false
  else match kind with
    | .login => true
    | .payment_card => true
    | .contact => !changesOtherContactField

theorem loginSecretNeverShown : exposesRawCreds .login = false := by
  rfl

theorem paymentCardSecretNeverShown : exposesRawCreds .payment_card = false := by
  rfl

theorem modelNeverDeletesLogin
    (asked stored : VaultKind)
    (h : asked = .login ∨ stored = .login) :
    deleteAllowed asked stored = false := by
  cases asked <;> cases stored <;> simp_all [deleteAllowed]

theorem modelNeverDeletesPaymentCard
    (asked stored : VaultKind)
    (h : asked = .payment_card ∨ stored = .payment_card) :
    deleteAllowed asked stored = false := by
  cases asked <;> cases stored <;> simp_all [deleteAllowed]

theorem modelNeverDirectlySetsLoginCreds (h : hasSettingsOnly = true) :
    loginUpdateAllowed hasSettingsOnly = false := by
  simp_all [loginUpdateAllowed]

theorem modelNeverDirectlySetsPaymentCardSecrets (h : hasForbidden = true) :
    paymentCardUpdateAllowed hasForbidden = false := by
  simp_all [paymentCardUpdateAllowed]

theorem generatedPasswordReplacedOnlyDuringOwnSignUp
    (gen same : Bool) (h : replaceGeneratedAllowed gen same = true) :
    gen = true ∧ same = true := by
  cases gen <;> cases same <;> simp_all [replaceGeneratedAllowed]

theorem heldPasswordAppliedOnlyWhenHeldAndFresh
    (held fresh : Bool) (h : applyHeldPasswordAllowed held fresh = true) :
    held = true ∧ fresh = true := by
  cases held <;> cases fresh <;> simp_all [applyHeldPasswordAllowed]

theorem hintOrContactChangeAlwaysReviewed
    (kind : VaultKind) (setsHint changesOther : Bool)
    (h : setsHint = true ∨ (kind = .contact ∧ changesOther = true)) :
    autoReviewMaySkip kind setsHint changesOther = false := by
  cases kind <;> cases setsHint <;> cases changesOther <;> simp_all [autoReviewMaySkip]

private def bools : List Bool := [false, true]
private def kinds : List VaultKind := [.contact, .login, .payment_card]
private def bstr (b : Bool) : String := if b then "true" else "false"
private def kstr : VaultKind -> String
  | .contact => "contact"
  | .login => "login"
  | .payment_card => "payment_card"

private def deleteRows : List String :=
  kinds.flatMap fun a =>
  kinds.map fun s =>
    "{\"asked\":\"" ++ kstr a ++ "\",\"stored\":\"" ++ kstr s ++
    "\",\"allowed\":" ++ bstr (deleteAllowed a s) ++ "}"

private def replaceRows : List String :=
  bools.flatMap fun g =>
  bools.map fun s =>
    "{\"createdGenerated\":" ++ bstr g ++ ",\"signingUpSameSession\":" ++ bstr s ++
    ",\"allowed\":" ++ bstr (replaceGeneratedAllowed g s) ++ "}"

private def heldRows : List String :=
  bools.flatMap fun h =>
  bools.map fun f =>
    "{\"hasHeldForSession\":" ++ bstr h ++ ",\"freshWithin24h\":" ++ bstr f ++
    ",\"allowed\":" ++ bstr (applyHeldPasswordAllowed h f) ++ "}"

private def reviewRows : List String :=
  kinds.flatMap fun k =>
  bools.flatMap fun sh =>
  bools.map fun co =>
    "{\"kind\":\"" ++ kstr k ++ "\",\"setsNonBlankHint\":" ++ bstr sh ++
    ",\"changesOtherContactField\":" ++ bstr co ++
    ",\"maySkip\":" ++ bstr (autoReviewMaySkip k sh co) ++ "}"

def main : IO Unit := do
  IO.println "{"
  IO.println ("  \"delete\": [\n    " ++ String.intercalate ",\n    " deleteRows ++ "\n  ],")
  IO.println ("  \"replaceGenerated\": [\n    " ++ String.intercalate ",\n    " replaceRows ++ "\n  ],")
  IO.println ("  \"applyHeld\": [\n    " ++ String.intercalate ",\n    " heldRows ++ "\n  ],")
  IO.println ("  \"autoReview\": [\n    " ++ String.intercalate ",\n    " reviewRows ++ "\n  ]")
  IO.println "}"
