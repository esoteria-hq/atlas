import type { PlanView } from "../../../desktop/src/contract/generated";
export function day(seconds: number) {
  return new Date(seconds * 1000).toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

export function planStatus(p: PlanView) {
  if (p.plan === "locked")
    return p.kept_until
      ? "Plan ended. Your data is kept until " + day(p.kept_until) + "."
      : "Plan ended.";
  if (p.plan === "full") return "You’re on the waiting list.";
  if (p.plan === "no-plan") return "No active plan.";
  if (p.payment_failed)
    return (
      "Your last payment failed. Update your card" +
      (p.works_until ? " by " + day(p.works_until) : "") +
      " to keep using Atlas."
    );
  if (p.kind === "free")
    return p.until ? "Free until " + day(p.until) : "Free plan";
  if (p.kind !== "paid") return "Atlas Cloud";
  if (!p.until) return p.renews ? "Renews monthly" : "Renewal off";
  return (p.renews ? "Renews on " : "Ends on ") + day(p.until);
}
