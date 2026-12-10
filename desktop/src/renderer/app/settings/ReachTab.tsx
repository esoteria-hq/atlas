// Settings › Auto-review: rules for what Atlas can do without asking.
import { MANY_PEOPLE } from "../../../contract/generated";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { AutoReviewSection } from "./AutoReview";
import { FilesReachSection } from "./FilesReachSection";
import { MacAppGrantsSection } from "./MacAppGrants";
import { SettingsFrame } from "./SettingsFrame";
import { TextSendsSection } from "./TextSends";
import { CARD, NOTE } from "./settings-parts";

const ALWAYS_ASKS = [
  "Payments and purchases",
  "Deleting for good",
  "Access changes",
  "Campaigns",
  `Sends to more than ${MANY_PEOPLE} people`,
  "Attachments and private links",
] as const;

export function ReachTab() {
  const navigator = useNavigator();
  return (
    <SettingsFrame tab="reach">
      <AutoReviewSection />
      <TextSendsSection />
      <MacAppGrantsSection />
      <FilesReachSection />
      <details className={`${CARD} overflow-hidden`}>
        <summary className="flex cursor-pointer list-none items-center justify-between bg-paper px-4 py-3 text-meta font-medium text-ink-2">
          <span>Always asks before ({ALWAYS_ASKS.length} guardrails)</span>
          <Icon name="chev" size="xs" className="text-ink-4" />
        </summary>
        <div data-ui-anchor="always-asks" className="border-t border-hair-2 px-4 py-3">
          <ul aria-label="Always asks you" className="m-0 flex list-none flex-wrap gap-1.5 p-0">
            {ALWAYS_ASKS.map((what) => (
              <li
                key={what}
                className="rounded-full bg-paper px-2.5 py-0.5 text-faint text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)]"
              >
                {what}
              </li>
            ))}
          </ul>
        </div>
      </details>
      <p className={NOTE}>
        Per-app actions live in{" "}
        <Button variant="link" onClick={() => navigator.go("connectors")}>
          Connectors
        </Button>
        .
      </p>
    </SettingsFrame>
  );
}
