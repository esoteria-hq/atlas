// The user's flow for a continual-harness rule: Atlas proposes a rule, safety/CAS gates block
// bad ones or save clean ones on trial, closed-loop evaluation promotes, archives, or rolls back
// regressions, and Forget everything wipes all learned state cleanly.

type Vars = { [name: string]: any };

export const title = "How Atlas learns, evaluates, rolls back, and forgets a harness rule";

export const state = (v: Vars): string => {
  if (v.forgetPhase === "holding" || v.forgetPhase === "files_purged") {
    return "Forgetting everything";
  }
  if (v.forgetPhase === "purged") {
    return "Everything forgotten";
  }
  const e = v.entry.k1;
  const p = v.plan.r1;
  const l = v.ledger.r1;
  if (!e.present) {
    if (p.active) return "Checking a proposed rule";
    if (l.status === "rejected") return "Rule blocked";
    if (l.status === "rolled_back") return "Rolled back";
    return "No rule learned";
  }
  if (e.scope === "candidate") return "Candidate rule on trial";
  if (e.scope === "global") return "Confirmed rule active";
  return "Unused rule archived";
};

export const group = (v: Vars): string => {
  const s = state(v);
  if (s === "No rule learned" || s === "Unused rule archived") return "idle";
  if (s === "Checking a proposed rule") return "proposing";
  if (s === "Candidate rule on trial") return "trial";
  if (s === "Confirmed rule active") return "active";
  if (s === "Rule blocked") return "blocked";
  if (s === "Rolled back") return "rolled back";
  return "forgetting";
};

export const colors = {
  idle: "tan",
  proposing: "yellow",
  trial: "blue",
  active: "teal",
  blocked: "orange",
  "rolled back": "purple",
  forgetting: "pink",
};

export const step = (action: string, _from: Vars, to: Vars): string | null => {
  switch (action) {
    case "PlanRefinement":
      return "Atlas proposes a rule";
    case "AbortOnForgetHold":
      return null;
    case "CommitRefinement":
      return to.ledger.r1.status === "rejected"
        ? "safety or conflict check blocks it"
        : "saved on trial";
    case "EvaluatePromote":
      return "metrics improve, promoted to active";
    case "EvaluatePrune":
      return "unused past TTL, archived";
    case "EvaluateCleared":
      return "marked settled";
    case "EvaluateRollback":
      return "metrics regress, auto-rolled back";
    case "ManualRollback":
      return "rolled back to prior state";
    case "ForgetStart":
      return "you press Forget everything";
    case "ForgetPurgeFiles":
      return null;
    case "ForgetPurgeLedger":
      return "learned file and ledger wiped";
    case "ForgetFinish":
      return "Forget finishes";
    default:
      return action;
  }
};
