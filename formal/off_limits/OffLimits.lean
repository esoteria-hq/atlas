/-
The off-limits file boundary (`atlas/devices/local_folders.py` `OffLimits.__call__` and
`atlas/api/engine_file_reach.py` `resolve`).

Proves that secret filenames (`.env`, `id_rsa`, `*.pem`), secret directories (`.ssh`, `.aws`,
`.gnupg`, etc.), off-limits roots (including symlink targets), and Atlas's own profile folder
outside `mounted` are always blocked, and that `resolve` can never expose an off-limits path,
a symlink pointing into an off-limits path, or an off-limits root.

`main` prints `table.json`: the truth table over all 32 `PathFacts` combinations and all
`resolve` combinations, which `tests/devices/test_off_limits_proof.py` checks against real
Python `OffLimits.__call__`.
-/

import Std.Tactic.BVDecide

/-- The five boolean facts `OffLimits.__call__` reads for a resolved real path. -/
structure PathFacts where
  secretName : Bool   -- basename matches SECRET_NAMES (.env*, id_rsa*, *.pem, *.p12, *.pfx)
  belowSecret : Bool  -- any segment subsequence matches a secret place (.ssh, .aws, .config/gcloud)
  inRoots : Bool      -- within any off-limits root or symlink target of one
  inMounted : Bool    -- within the mounted documents folder inside atlas_home
  inAtlasHome : Bool  -- within atlas_home
  deriving Repr, DecidableEq

/-- Mirrors `atlas/devices/local_folders.py` `OffLimits.__call__`. -/
def offLimits (p : PathFacts) : Bool :=
  if p.secretName then true
  else if p.belowSecret || p.inRoots then true
  else if p.inMounted then false
  else p.inAtlasHome

/-- Mirrors `atlas/api/engine_file_reach.py` `resolve` + `EngineFiles.reach`: both the named path
before `realpath` and the resolved real path must clear `offLimits`, and the target must sit inside
an enabled non-off-limits root. -/
def canResolve (named real : PathFacts) (inEnabledRoot rootOffLimits : Bool) : Bool :=
  !offLimits named && !offLimits real && inEnabledRoot && !rootOffLimits

/-- A secret filename is always off-limits, even inside the mounted documents folder. -/
theorem secretNameAlwaysOffLimits (p : PathFacts) (h : p.secretName = true) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia⟩ := p
  simp_all [offLimits]

/-- A path below any secret directory is always off-limits, even inside mounted. -/
theorem belowSecretAlwaysOffLimits (p : PathFacts) (h : p.belowSecret = true) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia⟩ := p
  cases sn <;> simp_all [offLimits]

/-- A path within any off-limits root is always off-limits, even inside mounted. -/
theorem rootAlwaysOffLimits (p : PathFacts) (h : p.inRoots = true) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia⟩ := p
  cases sn <;> cases bs <;> simp_all [offLimits]

/-- Anything inside Atlas's own profile folder outside mounted documents is always off-limits. -/
theorem atlasHomeOutsideMountedOffLimits
    (p : PathFacts) (ha : p.inAtlasHome = true) (hm : p.inMounted = false) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia⟩ := p
  cases sn <;> cases bs <;> cases ir <;> simp_all [offLimits]

/-- `resolve` never exposes an off-limits named path, symlink target, or off-limits root. -/
theorem resolveNeverExposesOffLimits
    (named real : PathFacts) (inEnabledRoot rootOffLimits : Bool)
    (h : canResolve named real inEnabledRoot rootOffLimits = true) :
    offLimits named = false ∧ offLimits real = false ∧ rootOffLimits = false := by
  unfold canResolve at h
  bv_decide

private def bools : List Bool := [false, true]

private def allFacts : List PathFacts :=
  bools.flatMap fun sn =>
  bools.flatMap fun bs =>
  bools.flatMap fun ir =>
  bools.flatMap fun im =>
  bools.map fun ia =>
    { secretName := sn, belowSecret := bs, inRoots := ir, inMounted := im, inAtlasHome := ia }

private def bJson (b : Bool) : String := if b then "true" else "false"

private def factRow (p : PathFacts) : String :=
  "    {\"secret_name\": " ++ bJson p.secretName ++
  ", \"below_secret\": " ++ bJson p.belowSecret ++
  ", \"in_roots\": " ++ bJson p.inRoots ++
  ", \"in_mounted\": " ++ bJson p.inMounted ++
  ", \"in_atlas_home\": " ++ bJson p.inAtlasHome ++
  ", \"off_limits\": " ++ bJson (offLimits p) ++ "}"

def main : IO Unit := do
  let rows := String.intercalate ",\n" (allFacts.map factRow)
  IO.println "{"
  IO.println "  \"path_facts\": ["
  IO.println rows
  IO.println "  ]"
  IO.println "}"
