// Billing's Your plan: the Plan, when it renews or ends, its next charge and who it's billed to.
import { Icon } from "../../components/icon";
import type { PlanView } from "../../../contract/generated";
import { dayOf, useAccountView, usePlan } from "../../api/plan";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { Button } from "../../components/ui/button";
import { Group, LIT, Row, ROWS } from "./settings-parts";

export function PlanSection({ onKeep }: { onKeep: () => void }) {
  const read = usePlan();
  const outOfDate = useOutOfDate([read]);
  const plan = read.data;
  const email = useAccountView().data?.email ?? null;
  if (read.isPending) return null;
  // Nothing to do about a plan there isn't: said to a link or a screen reader, never drawn.
  if (!plan && !read.isError)
    return (
      <p data-ui-anchor="your-plan" className="sr-only">
        No plan to manage. Plans and cards belong to an Atlas account; this Atlas has none.
      </p>
    );
  if (!plan)
    return (
      <ul data-ui-anchor="your-plan" className={ROWS}>
        <Row
          icon="card"
          title="Your plan"
          sub={<span role="status">Atlas couldn't read your plan. It tries again on its own.</span>}
        />
      </ul>
    );
  const paid = plan.kind === "paid";
  const cancelled = paid && !!plan.until && !plan.renews;
  return (
    <Group title="Your plan" anchor="your-plan">
      <div className={LIT}>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-5">
          <Icon name="card" className="flex-none text-ink-2" />
          <span className="flex min-w-[200px] flex-1 flex-col gap-0.5">
            <span className="text-title font-medium text-ink">{held(plan)}</span>
            {when(plan) && <span className="text-meta text-ink-2">{when(plan)}</span>}
          </span>
          {paid && <StatePill plan={plan} />}
          {cancelled && (
            <Button size="sm" variant="primary" onClick={onKeep}>
              Keep my plan
            </Button>
          )}
        </div>
        {paid && (
          <dl className="m-0 grid grid-cols-3 border-t border-hair-2 max-[560px]:grid-cols-1">
            <Fact term="Next charge">
              {cancelled ? "None" : plan.until ? dayOf(plan.until) : "None"}
            </Fact>
            <Fact term="Paid since">{plan.since ? dayOf(plan.since) : "Not yet"}</Fact>
            <Fact term="Billed to">{email ?? "Your work email"}</Fact>
          </dl>
        )}
      </div>
      {outOfDate && <OutOfDateNote />}
    </Group>
  );
}

function held(plan: PlanView): string {
  if (plan.kind === "paid") return plan.price ? `Atlas · ${plan.price}` : "Atlas, paid monthly";
  return plan.kind === "free" ? "Free from esoteria." : "No plan yet.";
}

function when(plan: PlanView): string | null {
  if (!plan.until) return null;
  if (plan.kind === "free") return `Atlas stays free until ${dayOf(plan.until)}.`;
  return plan.renews
    ? `Renews on ${dayOf(plan.until)}`
    : `Cancelled. Atlas stays on until ${dayOf(plan.until)}.`;
}

function StatePill({ plan }: { plan: PlanView }) {
  const [words, dot] = plan.payment_failed
    ? ["Payment failed", "bg-warn"]
    : plan.renews
      ? ["Active", "bg-ink"]
      : ["Cancelled", "bg-ink-4"];
  return (
    <span className="inline-flex items-center gap-1.5 rounded-[6px] px-2.5 py-0.5 text-meta text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]">
      <span aria-hidden="true" className={`size-1.5 rounded-full ${dot}`} />
      {words}
    </span>
  );
}

function Fact({ term, children }: { term: string; children: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5 px-5 py-3 [&+&]:border-l [&+&]:border-hair-2 max-[560px]:[&+&]:border-t max-[560px]:[&+&]:border-l-0">
      <dt className="text-faint text-ink-3">{term}</dt>
      <dd className="m-0 truncate font-medium text-ink">{children}</dd>
    </div>
  );
}
