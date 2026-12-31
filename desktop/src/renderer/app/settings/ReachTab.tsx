// Settings › Auto-review: rules for what Atlas can do without asking.
import { MANY_PEOPLE } from "../../../contract/generated";
import { Icon, type IconName } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { AutoReviewSection } from "./AutoReview";
import { FilesReachSection } from "./FilesReachSection";
import { MacAppGrantsSection } from "./MacAppGrants";
import { SettingsFrame } from "./SettingsFrame";
import { TextSendsSection } from "./TextSends";
import { Group, NOTE } from "./settings-parts";

const ALWAYS_ASKS: readonly (readonly [icon: IconName, what: string])[] = [
  ["card", "Payments and purchases"],
  ["trash", "Deleting for good"],
  ["key", "Access changes"],
  ["people", "Campaigns"],
  ["mail", `Sends to more than ${MANY_PEOPLE} people`],
  ["clip", "Attachments and private links"],
];

export function ReachTab() {
  const navigator = useNavigator();
  return (
    <SettingsFrame tab="reach">
      <AutoReviewSection />
      <TextSendsSection />
      <MacAppGrantsSection />
      <FilesReachSection />
      <Group title="Always asks before" anchor="always-asks">
        <ul
          aria-label="Always asks you"
          className="m-0 grid list-none grid-cols-2 gap-x-8 gap-y-3 px-1 py-1 max-[960px]:grid-cols-1"
        >
          {ALWAYS_ASKS.map(([icon, what]) => (
            <li key={what} className="flex items-center gap-3 text-meta text-ink">
              <Icon name={icon} className="flex-none text-ink-2" />
              {what}
            </li>
          ))}
        </ul>
      </Group>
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
