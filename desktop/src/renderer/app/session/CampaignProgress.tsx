// Read-only campaign intentions and evidence counts inside the existing Task view.
import type { CampaignView } from "../../../contract/generated";

const MODES = { research: "Research only", draft: "Draft only", send: "Requested outreach" };

export function CampaignProgress({ campaign }: { campaign: CampaignView }) {
  const { plan, progress } = campaign;
  return (
    <section
      aria-label={`Campaign: ${plan.name}`}
      className="flex flex-col gap-1 border-t border-hair pt-2"
    >
      <p className="m-0 font-medium text-ink">{plan.name}</p>
      <p className="m-0 text-faint text-ink-3">
        {MODES[plan.mode]} · revision {campaign.revision}
      </p>
      {campaign.status === "completed" && (
        <p className="m-0 font-medium text-ink">
          {plan.mode === "send"
            ? "Finished: nothing more will be sent."
            : "Finished: the requested preparation is done."}
        </p>
      )}
      <p className="m-0">
        {plan.audience} · {plan.desired_count} people
      </p>
      {plan.tone && <p className="m-0">{plan.tone}</p>}
      {plan.exclusions.length > 0 && <p className="m-0">Leave out: {plan.exclusions.join(", ")}</p>}
      {plan.sender_accounts.length > 0 && (
        <p className="m-0">Sending from {plan.sender_accounts.join(", ")}</p>
      )}
      {plan.schedule && <p className="m-0">{plan.schedule}</p>}
      {(progress.people ?? 0) > 0 && (
        <p className="m-0">
          {progress.people ?? 0} retained · {progress.unresolved ?? 0} unresolved
        </p>
      )}
      <p className="m-0">
        {progress.scheduled ?? 0} scheduled · {progress.accepted ?? 0} accepted ·{" "}
        {progress.sent ?? 0} confirmed sent · {progress.delivered ?? 0} confirmed delivered ·{" "}
        {progress.replied ?? 0} replied
      </p>
      {plan.crm_connection_id && (plan.crm_sync ?? true) && (
        <p className="m-0">
          {(progress.crm_pending ?? 0) > 0
            ? `${progress.crm_pending} CRM updates pending`
            : "CRM activity up to date"}
        </p>
      )}
      {campaign.blockers.map((blocker) => (
        <p key={blocker} className="m-0 text-ink-3">
          {blocker}
        </p>
      ))}
    </section>
  );
}
