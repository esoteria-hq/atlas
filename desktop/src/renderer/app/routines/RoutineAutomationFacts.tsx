// The saved goal and timing explain Atlas-created routines independently of their original chat.
import type { Routine } from "../../api/routines";
import { Facts } from "../person";

export function RoutineAutomationFacts({ r }: { r: Routine }) {
  const automation = r.schedule?.automation;
  if (!automation) return null;
  return (
    <section aria-label="Why Atlas scheduled this">
      <h3 className="label">Created by Atlas</h3>
      <p>{automation.reason}</p>
      <Facts
        facts={[
          { term: "Goal", value: automation.goal },
          { term: "Status", value: automation.state },
          {
            term: "Ends",
            value:
              automation.completion_condition ||
              (r.schedule?.endsAt
                ? "At its end date"
                : automation.unbounded
                  ? "When you cancel"
                  : "After this check"),
          },
          {
            term: "Timing",
            value: automation.explicit_timing
              ? "Your explicit time"
              : "Atlas chooses useful timing",
          },
        ]}
      />
      <h3 className="label">Origins</h3>
      {automation.origins?.map((origin) => (
        <p key={origin.creator_task_id}>
          {origin.request}
          {origin.active === false && " (earlier goal)"}
        </p>
      ))}
    </section>
  );
}
