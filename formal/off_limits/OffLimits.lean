/-
The off-limits file boundary (`atlas/devices/local_folders.py` `OffLimits.__call__` and
`atlas/api/engine_file_reach.py` `resolve`).

Proves that secret filenames (`.env`, `id_rsa`, `*.pem`), secret directories (`.ssh`, `.aws`,
`.gnupg`, etc.), off-limits roots (including symlink targets), Atlas's own profile folder outside
`mounted`, and paths outside stand-in home confinement (outside `mounted`) are always blocked, and
that `resolve` can never expose an off-limits path, a symlink pointing into an off-limits path,
a path outside stand-in home confinement, or (outside whole-disk chat) an off-limits root.

`main` prints `table.json`: the truth table over all 64 `PathFacts` combinations, which
`tests/devices/test_off_limits_proof.py` checks against real Python `OffLimits.__call__`.
-/

import Std.Tactic.BVDecide

/-- The six boolean facts `OffLimits.__call__` reads for a resolved real path. -/
structure PathFacts where
  secretName : Bool      -- basename matches SECRET_NAMES (.env*, id_rsa*, *.pem, *.p12, *.pfx)
  belowSecret : Bool     -- any segment subsequence matches a secret place (.ssh, .aws, .config/gcloud)
  inRoots : Bool         -- within any off-limits root or symlink target of one
  inMounted : Bool       -- within the mounted documents folder inside atlas_home
  inAtlasHome : Bool     -- within atlas_home
  outsideConfined : Bool -- stand-in home is active and path is outside confined_to
  deriving Repr, DecidableEq

/-- Mirrors `atlas/devices/local_folders.py` `OffLimits.__call__`. -/
def offLimits (p : PathFacts) : Bool :=
  if p.secretName then true
  else if p.belowSecret || p.inRoots then true
  else if p.inMounted then false
  else if p.inAtlasHome then true
  else p.outsideConfined

/-- Mirrors `atlas/api/engine_file_reach.py` `resolve` + `EngineFiles.reach`: both the named path
before `realpath` and the resolved real path must clear `offLimits`; outside whole-disk chat, the
target must also sit inside an enabled non-off-limits root. -/
def canResolve (named real : PathFacts) (inEnabledRoot rootOffLimits wholeDiskChat : Bool) : Bool :=
  !offLimits named && !offLimits real && (wholeDiskChat || (inEnabledRoot && !rootOffLimits))

/-- A secret filename is always off-limits, even inside the mounted documents folder. -/
theorem secretNameAlwaysOffLimits (p : PathFacts) (h : p.secretName = true) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia, oc⟩ := p
  simp_all [offLimits]

/-- A path below any secret directory is always off-limits, even inside mounted. -/
theorem belowSecretAlwaysOffLimits (p : PathFacts) (h : p.belowSecret = true) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia, oc⟩ := p
  cases sn <;> simp_all [offLimits]

/-- A path within any off-limits root is always off-limits, even inside mounted. -/
theorem rootAlwaysOffLimits (p : PathFacts) (h : p.inRoots = true) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia, oc⟩ := p
  cases sn <;> cases bs <;> simp_all [offLimits]

/-- Anything inside Atlas's own profile folder outside mounted documents is always off-limits. -/
theorem atlasHomeOutsideMountedOffLimits
    (p : PathFacts) (ha : p.inAtlasHome = true) (hm : p.inMounted = false) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia, oc⟩ := p
  cases sn <;> cases bs <;> cases ir <;> simp_all [offLimits]

/-- Anything outside stand-in home confinement outside mounted documents is always off-limits. -/
theorem outsideConfinedOutsideMountedOffLimits
    (p : PathFacts) (ho : p.outsideConfined = true) (hm : p.inMounted = false) :
    offLimits p = true := by
  obtain ⟨sn, bs, ir, im, ia, oc⟩ := p
  cases sn <;> cases bs <;> cases ir <;> cases ia <;> simp_all [offLimits]

/-- `resolve` never exposes an off-limits named path or symlink target, and outside whole-disk
chat never exposes an off-limits root. -/
theorem resolveNeverExposesOffLimits
    (named real : PathFacts) (inEnabledRoot rootOffLimits wholeDiskChat : Bool)
    (h : canResolve named real inEnabledRoot rootOffLimits wholeDiskChat = true) :
    offLimits named = false ∧ offLimits real = false ∧
      (wholeDiskChat = false → rootOffLimits = false) := by
  unfold canResolve at h
  bv_decide

/-- Even with whole-disk chat on, `resolve` never exposes a path outside stand-in home confinement
(outside mounted documents). -/
theorem resolveNeverExposesOutsideConfined
    (named real : PathFacts) (inEnabledRoot rootOffLimits wholeDiskChat : Bool)
    (h : canResolve named real inEnabledRoot rootOffLimits wholeDiskChat = true)
    (hm : real.inMounted = false) :
    real.outsideConfined = false := by
  unfold canResolve at h
  obtain ⟨sn, bs, ir, im, ia, oc⟩ := real
  cases sn <;> cases bs <;> cases ir <;> cases ia <;> cases oc <;>
    simp_all [offLimits]

private def bools : List Bool := [false, true]

private def allFacts : List PathFacts :=
  bools.flatMap fun sn =>
  bools.flatMap fun bs =>
  bools.flatMap fun ir =>
  bools.flatMap fun im =>
  bools.flatMap fun ia =>
  bools.map fun oc =>
    {
      secretName := sn,
      belowSecret := bs,
      inRoots := ir,
      inMounted := im,
      inAtlasHome := ia,
      outsideConfined := oc
    }

private def bJson (b : Bool) : String := if b then "true" else "false"

private def factRow (p : PathFacts) : String :=
  "    {\"secret_name\": " ++ bJson p.secretName ++
  ", \"below_secret\": " ++ bJson p.belowSecret ++
  ", \"in_roots\": " ++ bJson p.inRoots ++
  ", \"in_mounted\": " ++ bJson p.inMounted ++
  ", \"in_atlas_home\": " ++ bJson p.inAtlasHome ++
  ", \"outside_confined\": " ++ bJson p.outsideConfined ++
  ", \"off_limits\": " ++ bJson (offLimits p) ++ "}"

def main : IO Unit := do
  let rows := String.intercalate ",\n" (allFacts.map factRow)
  IO.println "{"
  IO.println "  \"path_facts\": ["
  IO.println rows
  IO.println "  ]"
  IO.println "}"
