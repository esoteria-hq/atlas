/-
Memory forgetting fail-closed hold and atomic purge policy (`atlas/memory/forget.py`).

Proves:
1. Blank text is never matched by `Forgetting.holds`, and unknown prefixes are preserved by
   `_without_its_label`.
2. Unreadable memory files (`raw = None`) and unreadable backup copies (`OSError`) always report
   as still holding the forgotten words (fail-closed).
3. `_purge_file` never rewrites a file that is unreadable, has outside/unplaced text, or fails
   archive reconciliation (protecting unparsed user content from clobbering).
4. If a file still holds forgotten text and `_purge_file` refuses to rewrite it (e.g. outside
   text or failed reconcile), `still_holding` never reports the forget clean.
5. Any held memory store (USER.md, MEMORY.md, backup copies, archive, daily, log, lessons, NOW.md)
   prevents `still_holding` from returning clean.
6. `forget_all` refuses to empty either USER.md or MEMORY.md unless both files are readable.

`main` prints `table.json`, which `tests/memory/test_forget_hold_proof.py` checks against real
Python execution.
-/

import Std.Tactic.BVDecide

/-- Mirrors `Forgetting.holds`. -/
def forgettingHolds (nonBlank wordedMatch topicMatch : Bool) : Bool :=
  nonBlank && (wordedMatch || topicMatch)

/-- Mirrors `_without_its_label`: only strips known field labels. -/
def stripsLabel (isKnownFieldLabel : Bool) : Bool :=
  isKnownFieldLabel

/-- Mirrors `_file_holds`: an unreadable file (`readable = false`) fails closed as held. -/
def fileHolds (readable textMatches : Bool) : Bool :=
  !readable || textMatches

/-- Mirrors `_copies_hold`: an unreadable backup copy fails closed as held. -/
def copiesHold (allReadable anyCopyMatches : Bool) : Bool :=
  !allReadable || anyCopyMatches

/-- Mirrors `_purge_file`: rewrites only when readable, no outside text, reconcile ok, and matched. -/
def purgeFileRewrites (readable hasOutside reconcileOk anyLineHeld : Bool) : Bool :=
  readable && !hasOutside && reconcileOk && anyLineHeld

/-- Mirrors `still_holding == []`: clean only when no store or backup copy holds or is unreadable. -/
def stillHoldingClean
    (userHolds userCopiesHold memHolds memCopiesHold archiveHolds dailyHolds logHolds lessonsHolds
      nowHolds : Bool) :
    Bool :=
  !(userHolds || userCopiesHold || memHolds || memCopiesHold ||
    archiveHolds || dailyHolds || logHolds || lessonsHolds || nowHolds)

/-- Mirrors `forget_all`: empties USER.md and MEMORY.md only when both are readable. -/
def forgetAllEmpties (userReadable memReadable : Bool) : Bool :=
  userReadable && memReadable

theorem blankNeverHeldAndUnknownLabelPreserved (worded topic : Bool) :
    forgettingHolds false worded topic = false ∧ stripsLabel false = false := by
  exact ⟨rfl, rfl⟩

theorem unreadableFileOrCopyAlwaysHeld (m : Bool) :
    fileHolds false m = true ∧ copiesHold false m = true := by
  exact ⟨rfl, rfl⟩

theorem outsideTextOrFailedReconcileNeverClobbered
    (readable hasOutside reconcileOk anyHeld : Bool)
    (h : readable = false ∨ hasOutside = true ∨ reconcileOk = false) :
    purgeFileRewrites readable hasOutside reconcileOk anyHeld = false := by
  cases readable <;> cases hasOutside <;> cases reconcileOk <;> cases anyHeld <;>
    simp_all [purgeFileRewrites]

theorem unpurgedHoldingFileNeverReportedClean
    (readable hasOutside reconcileOk uc mh mc ar da lg ls nw : Bool)
    (hNotPurged : purgeFileRewrites readable hasOutside reconcileOk true = false) :
    stillHoldingClean (fileHolds readable true) uc mh mc ar da lg ls nw = false := by
  cases readable <;> cases hasOutside <;> cases reconcileOk <;>
    simp_all [purgeFileRewrites, fileHolds, stillHoldingClean]

theorem anyHeldStorePreventsCleanForget
    (u uc m mc ar da lg ls nw : Bool)
    (h : u = true ∨ uc = true ∨ m = true ∨ mc = true ∨
         ar = true ∨ da = true ∨ lg = true ∨ ls = true ∨ nw = true) :
    stillHoldingClean u uc m mc ar da lg ls nw = false := by
  cases u <;> cases uc <;> cases m <;> cases mc <;>
    cases ar <;> cases da <;> cases lg <;> cases ls <;> cases nw <;>
    simp_all [stillHoldingClean]

theorem forgetAllNeverPartiallyEmpties
    (u m : Bool) (h : u = false ∨ m = false) :
    forgetAllEmpties u m = false := by
  cases u <;> cases m <;> simp_all [forgetAllEmpties]

private def bools : List Bool := [false, true]
private def bstr (b : Bool) : String := if b then "true" else "false"

private def holdsRows : List String :=
  bools.flatMap fun nb =>
  bools.flatMap fun wm =>
  bools.map fun tm =>
    "{\"nonBlank\":" ++ bstr nb ++ ",\"wordedMatch\":" ++ bstr wm ++
    ",\"topicMatch\":" ++ bstr tm ++ ",\"holds\":" ++ bstr (forgettingHolds nb wm tm) ++ "}"

private def fileRows : List String :=
  bools.flatMap fun r =>
  bools.map fun m =>
    "{\"readable\":" ++ bstr r ++ ",\"textMatches\":" ++ bstr m ++
    ",\"fileHolds\":" ++ bstr (fileHolds r m) ++
    ",\"copiesHold\":" ++ bstr (copiesHold r m) ++ "}"

private def purgeRows : List String :=
  bools.flatMap fun r =>
  bools.flatMap fun o =>
  bools.flatMap fun rec =>
  bools.map fun h =>
    "{\"readable\":" ++ bstr r ++ ",\"hasOutside\":" ++ bstr o ++
    ",\"reconcileOk\":" ++ bstr rec ++ ",\"anyLineHeld\":" ++ bstr h ++
    ",\"rewrites\":" ++ bstr (purgeFileRewrites r o rec h) ++ "}"

private def forgetAllRows : List String :=
  bools.flatMap fun u =>
  bools.map fun m =>
    "{\"userReadable\":" ++ bstr u ++ ",\"memReadable\":" ++ bstr m ++
    ",\"empties\":" ++ bstr (forgetAllEmpties u m) ++ "}"

def main : IO Unit := do
  IO.println "{"
  IO.println ("  \"holds\": [\n    " ++ String.intercalate ",\n    " holdsRows ++ "\n  ],")
  IO.println ("  \"fileHolds\": [\n    " ++ String.intercalate ",\n    " fileRows ++ "\n  ],")
  IO.println ("  \"purgeFile\": [\n    " ++ String.intercalate ",\n    " purgeRows ++ "\n  ],")
  IO.println ("  \"forgetAll\": [\n    " ++ String.intercalate ",\n    " forgetAllRows ++ "\n  ]")
  IO.println "}"
