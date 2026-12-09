/-
Vault key startup gate, credentials-folder sealing, and fail-closed memory refusal
(`atlas/vault_key_needed.py`, `atlas/integrations/tokens.py`, `atlas/store/vault.py`).

Proves:
1. A malformed `ATLAS_VAULT_KEY` always refuses startup, even on an empty profile.
2. When the Vault DB holds sealed entries, startup refuses unless the Vault's own key check opens
   with a valid key (even if a stray sign-in file opens).
3. When the Vault holds nothing sealed (or DB is unreadable) and credentials hold a sealed sign-in,
   startup refuses unless a valid key opens one of those sign-ins.
4. `write_private` never writes outside the credentials folder, into a subdirectory, without a
   valid key, or over an existing sealed file that does not open with this key.
5. `read_private` never opens a sealed file with an unsupported version, missing/invalid key, or
   mismatched GCM tag / filename AAD.
6. `vault.memory_refusal` never admits non-empty memory lines when the Vault is shut (missing or
   mismatched key with sealed entries) or when a written line matches a saved Vault detail.

`main` prints `table.json`, which `tests/store/test_vault_sealing_proof.py` checks against real
Python execution.
-/

import Std.Tactic.BVDecide

inductive KeyState where
  | missing
  | malformed
  | valid
  deriving Repr, DecidableEq

inductive StartupDecision where
  | allow
  | refuseNotAKey
  | refuseNoKey
  | refuseAnotherKey
  deriving Repr, DecidableEq

structure StartupFacts where
  keyState : KeyState
  dbReadable : Bool
  vaultHoldsSealed : Bool
  vaultOpens : Bool
  hasSealedSignIn : Bool
  signInOpens : Bool
  deriving Repr, DecidableEq

/-- Mirrors `atlas/vault_key_needed.py` `_why_not`, `_vault_opens`, `_a_sign_in_opens`. -/
def startupDecision (f : StartupFacts) : StartupDecision :=
  match f.keyState with
  | .malformed => .refuseNotAKey
  | .missing =>
      if f.dbReadable && f.vaultHoldsSealed then .refuseNoKey
      else if f.hasSealedSignIn then .refuseNoKey
      else .allow
  | .valid =>
      if f.dbReadable && f.vaultHoldsSealed then
        if f.vaultOpens then .allow else .refuseAnotherKey
      else if f.hasSealedSignIn then
        if f.signInOpens then .allow else .refuseAnotherKey
      else .allow

structure WriteFacts where
  inCredsDir : Bool
  directChild : Bool
  keyValid : Bool
  existingSealed : Bool
  existingOpens : Bool
  deriving Repr, DecidableEq

/-- Mirrors `atlas/integrations/tokens.py` `write_private`, `_in_credentials_folder`,
`_opens_if_sealed`, `_sealing_key`. -/
def writeAllowed (f : WriteFacts) : Bool :=
  f.inCredsDir && f.directChild && f.keyValid && (!f.existingSealed || f.existingOpens)

structure ReadFacts where
  inCredsDir : Bool
  directChild : Bool
  isSealed : Bool
  versionOk : Bool
  keyValid : Bool
  tagAndNameOk : Bool
  deriving Repr, DecidableEq

/-- Mirrors `atlas/integrations/tokens.py` `read_private`, `_in_credentials_folder`, `_opened`. -/
def readAllowed (f : ReadFacts) : Bool :=
  f.inCredsDir && f.directChild && (!f.isSealed || (f.versionOk && f.keyValid && f.tagAndNameOk))

structure MemoryFacts where
  hasWritten : Bool
  vaultKeyValid : Bool
  vaultHoldsSealed : Bool
  vaultCheckOpens : Bool
  holdsDetail : Bool
  deriving Repr, DecidableEq

/-- Mirrors `atlas/store/vault.py` `memory_refusal` and `saved_details`. -/
def memoryAllowed (f : MemoryFacts) : Bool :=
  if !f.hasWritten then true
  else
    let vaultOpen :=
      if !f.vaultHoldsSealed then true
      else f.vaultKeyValid && f.vaultCheckOpens
    vaultOpen && !f.holdsDetail

theorem malformedKeyAlwaysRefusesStartup (f : StartupFacts) (h : f.keyState = .malformed) :
    startupDecision f = .refuseNotAKey := by
  obtain ⟨ks, dr, vh, vo, hs, so⟩ := f
  simp_all [startupDecision]

theorem sealedVaultNeverStartsWithoutOpeningKey
    (f : StartupFacts)
    (hdb : f.dbReadable = true)
    (hv : f.vaultHoldsSealed = true)
    (hbad : f.keyState ≠ .valid ∨ f.vaultOpens = false) :
    startupDecision f ≠ .allow := by
  obtain ⟨ks, dr, vh, vo, hs, so⟩ := f
  cases ks <;> cases vo <;> simp_all [startupDecision]

theorem sealedSignInNeverStartsWithoutOpeningKey
    (f : StartupFacts)
    (hno : !(f.dbReadable && f.vaultHoldsSealed) = true)
    (hs : f.hasSealedSignIn = true)
    (hbad : f.keyState ≠ .valid ∨ f.signInOpens = false) :
    startupDecision f ≠ .allow := by
  obtain ⟨ks, dr, vh, vo, hsi, so⟩ := f
  cases ks <;> cases dr <;> cases vh <;> cases so <;> simp_all [startupDecision]

theorem writePrivateNeverClobbersOrEscapes (f : WriteFacts) (h : writeAllowed f = true) :
    f.inCredsDir = true ∧ f.directChild = true ∧ f.keyValid = true ∧
    (f.existingSealed = true → f.existingOpens = true) := by
  obtain ⟨ic, dc, kv, es, eo⟩ := f
  cases ic <;> cases dc <;> cases kv <;> cases es <;> cases eo <;> simp_all [writeAllowed]

theorem readPrivateNeverOpensMismatchedSealed
    (f : ReadFacts)
    (hs : f.isSealed = true)
    (hbad : f.versionOk = false ∨ f.keyValid = false ∨ f.tagAndNameOk = false) :
    readAllowed f = false := by
  obtain ⟨ic, dc, is, vo, kv, tn⟩ := f
  cases ic <;> cases dc <;> cases vo <;> cases kv <;> cases tn <;> simp_all [readAllowed]

theorem memoryNeverAdmitsWhenVaultShutOrDetailMatches
    (f : MemoryFacts)
    (hw : f.hasWritten = true)
    (hbad : (f.vaultHoldsSealed = true ∧ (f.vaultKeyValid = false ∨ f.vaultCheckOpens = false))
            ∨ f.holdsDetail = true) :
    memoryAllowed f = false := by
  obtain ⟨w, kv, hs, co, hd⟩ := f
  cases kv <;> cases hs <;> cases co <;> cases hd <;> simp_all [memoryAllowed]

private def bools : List Bool := [false, true]
private def keyStates : List KeyState := [.missing, .malformed, .valid]

private def keyStateStr : KeyState -> String
  | .missing => "missing"
  | .malformed => "malformed"
  | .valid => "valid"

private def startupStr : StartupDecision -> String
  | .allow => "allow"
  | .refuseNotAKey => "refuseNotAKey"
  | .refuseNoKey => "refuseNoKey"
  | .refuseAnotherKey => "refuseAnotherKey"

private def bstr (b : Bool) : String := if b then "true" else "false"

private def startupRows : List String :=
  keyStates.flatMap fun ks =>
  bools.flatMap fun dr =>
  bools.flatMap fun vh =>
  bools.flatMap fun vo =>
  bools.flatMap fun hs =>
  bools.map fun so =>
    let f : StartupFacts := ⟨ks, dr, vh, vo, hs, so⟩
    "{\"keyState\":\"" ++ keyStateStr ks ++
    "\",\"dbReadable\":" ++ bstr dr ++
    ",\"vaultHoldsSealed\":" ++ bstr vh ++
    ",\"vaultOpens\":" ++ bstr vo ++
    ",\"hasSealedSignIn\":" ++ bstr hs ++
    ",\"signInOpens\":" ++ bstr so ++
    ",\"decision\":\"" ++ startupStr (startupDecision f) ++ "\"}"

private def writeRows : List String :=
  bools.flatMap fun ic =>
  bools.flatMap fun dc =>
  bools.flatMap fun kv =>
  bools.flatMap fun es =>
  bools.map fun eo =>
    let f : WriteFacts := ⟨ic, dc, kv, es, eo⟩
    "{\"inCredsDir\":" ++ bstr ic ++
    ",\"directChild\":" ++ bstr dc ++
    ",\"keyValid\":" ++ bstr kv ++
    ",\"existingSealed\":" ++ bstr es ++
    ",\"existingOpens\":" ++ bstr eo ++
    ",\"allowed\":" ++ bstr (writeAllowed f) ++ "}"

private def readRows : List String :=
  bools.flatMap fun ic =>
  bools.flatMap fun dc =>
  bools.flatMap fun is =>
  bools.flatMap fun vo =>
  bools.flatMap fun kv =>
  bools.map fun tn =>
    let f : ReadFacts := ⟨ic, dc, is, vo, kv, tn⟩
    "{\"inCredsDir\":" ++ bstr ic ++
    ",\"directChild\":" ++ bstr dc ++
    ",\"isSealed\":" ++ bstr is ++
    ",\"versionOk\":" ++ bstr vo ++
    ",\"keyValid\":" ++ bstr kv ++
    ",\"tagAndNameOk\":" ++ bstr tn ++
    ",\"allowed\":" ++ bstr (readAllowed f) ++ "}"

private def memoryRows : List String :=
  bools.flatMap fun hw =>
  bools.flatMap fun kv =>
  bools.flatMap fun hs =>
  bools.flatMap fun co =>
  bools.map fun hd =>
    let f : MemoryFacts := ⟨hw, kv, hs, co, hd⟩
    "{\"hasWritten\":" ++ bstr hw ++
    ",\"vaultKeyValid\":" ++ bstr kv ++
    ",\"vaultHoldsSealed\":" ++ bstr hs ++
    ",\"vaultCheckOpens\":" ++ bstr co ++
    ",\"holdsDetail\":" ++ bstr hd ++
    ",\"allowed\":" ++ bstr (memoryAllowed f) ++ "}"

def main : IO Unit := do
  IO.println "{"
  IO.println ("  \"startup\": [\n    " ++ String.intercalate ",\n    " startupRows ++ "\n  ],")
  IO.println ("  \"write\": [\n    " ++ String.intercalate ",\n    " writeRows ++ "\n  ],")
  IO.println ("  \"read\": [\n    " ++ String.intercalate ",\n    " readRows ++ "\n  ],")
  IO.println ("  \"memory\": [\n    " ++ String.intercalate ",\n    " memoryRows ++ "\n  ]")
  IO.println "}"
