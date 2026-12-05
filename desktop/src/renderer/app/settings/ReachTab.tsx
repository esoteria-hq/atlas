// Settings › Auto-review: what
// Atlas can do without asking the user. Their rules first (`AutoReview.tsx`), then what always
// asks them whatever a rule says (the floor, `atlas/tools/floor.py`, said as tags), texts
// (`TextSends.tsx`), the apps on their Mac they always allow (`MacAppGrants.tsx`), and where each
// app's own actions are set.
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { AutoReviewSection } from "./AutoReview";
import { MacAppGrantsSection } from "./MacAppGrants";
import { SettingsFrame } from "./SettingsPage";
import { TextSendsSection } from "./TextSends";
import { Group, NOTE } from "./settings-parts";

/** What keeps its card or refusal whatever a rule says: the floor, in code. */
const ALWAYS_ASKS = [
  "Payments and purchases",
  "Deleting for good",
  "Access changes",
  "Campaigns",
  "Sends to more than 10 people",
  "Attachments and private links",
] as const;

export function ReachTab() {
  const navigator = useNavigator();
  return (
    <SettingsFrame tab="reach">
      <AutoReviewSection />
      <Group title="Always asks you" anchor="always-asks">
        <ul aria-label="Always asks you" className="m-0 flex list-none flex-wrap gap-1.5 p-0">
          {ALWAYS_ASKS.map((what) => (
            <li
              key={what}
              className="rounded-full bg-paper px-2.5 py-0.5 text-meta text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]"
            >
              {what}
            </li>
          ))}
        </ul>
      </Group>
      <TextSendsSection />
      <MacAppGrantsSection />
      <p className={NOTE}>
        Each app's own actions are in{" "}
        <Button variant="link" onClick={() => navigator.go("connectors")}>
          Connectors
        </Button>{" "}
        → the app → Manage. An action set to Always allow there goes without your rules, except a
        send in a routine, a Wake-up or a chat where Atlas has read what others wrote, such as an
        email, a web page or a Slack message.
      </p>
    </SettingsFrame>
  );
}
