import { ben, claire } from "./drafts";
import { useStore } from "@nanostores/react";
import { useContext, useState } from "react";
import { type IconName } from "../../src/renderer/components/icon";
import { type Content, I, actions, btn, pill, worth } from "./parts";
import { Layout, Pair, type Placement, Source } from "./capsule";
import { NotNow } from "./decision-controls";
type Item = {
  status: string;
  icon: IconName;
  source: string;
  title: string;
  note: string;
  end?: Content;
  action: string;
  target: string;
};
const items: Item[] = [
  {
    status: "Stopping Atlas",
    icon: "slack",
    source: "Slack · #deals",
    title: "Post the Bennett renewal update",
    note: "Slack needs you to reconnect. Nothing was posted.",
    end: pill("Didn’t send", "alert", true),
    action: "Connect Slack",
    target: "slack",
  },
  {
    status: "Draft ready",
    icon: "mail",
    source: "Gmail · Claire Bennett",
    title: "Pricing for today’s review",
    note: "Can we use the first ten minutes today to confirm the seat count?",
    action: "Review email",
    target: "review",
  },
  {
    status: "One question",
    icon: "chat",
    source: "Q4 territory research",
    title: "Which region should I use?",
    note: "Your plan covers the Northeast. The account list also includes the Midwest.",
    action: "Answer",
    target: "question",
  },
  {
    status: "Invitation ready",
    icon: "cal",
    source: "Google Calendar",
    title: "Invite Claire to the follow-up",
    note: "Tomorrow, 9:00 to 9:30 am · Google Meet",
    action: "Review invite",
    target: "invite",
  },
  {
    status: "Deal update",
    icon: "crm",
    source: "HubSpot",
    title: "Change the Bennett renewal",
    note: "Claire confirmed 40 seats. The annual amount would change from $42,000 to $48,000.",
    end: worth("$6,000"),
    action: "Compare",
    target: "crm-update",
  },
  {
    status: "Draft ready",
    icon: "mail",
    source: "Gmail · Ben Alvarez",
    title: "Alvarez pilot dates",
    note: "Would either Tuesday or Thursday work for a pilot kickoff?",
    action: "Review email",
    target: "second",
  },
];
export function Queue({
  single = false,
  start = 0,
  placement,
  folded = false,
}: {
  single?: boolean;
  start?: number;
  placement?: Placement;
  folded?: boolean;
}) {
  const fallback = useContext(Layout);
  const [index, show] = useState(start);
  const first = useStore(claire);
  const second = useStore(ben);
  const draft = index === 1 ? first : index === 5 ? second : null;
  const item = items[index];
  if (!item) return null;
  const cycle = (step: number) => show((index + step + items.length) % items.length);
  const arrows = (
    <div className="stepper">
      <button aria-label="Previous card" onClick={() => cycle(-1)}>
        <I n="chevl" />
      </button>
      <span aria-live="polite">
        {index + 1} / {items.length}
      </span>
      <button aria-label="Next card" onClick={() => cycle(1)}>
        <I n="chev" />
      </button>
    </div>
  );
  return (
    <Pair
      status={item.status}
      controls={!single && arrows}
      folded={folded}
      placement={placement ?? fallback}
    >
      <div key={item.target} aria-live="polite">
        <Source
          icon={item.icon}
          name={draft ? "Gmail · " + draft.to : item.source}
          end={item.end}
        />
        <h3>{draft?.subject ?? item.title}</h3>
        <small className={(draft?.mail ?? item.note).includes("$") ? "amount" : ""}>
          {draft ? draft.mail.slice(0, 84) + (draft.mail.length > 84 ? "…" : "") : item.note}
        </small>
        {actions(
          <NotNow title={draft?.subject ?? item.title} returnTo={item.target} />,
          btn(item.action, item.target, true),
        )}
      </div>
    </Pair>
  );
}
