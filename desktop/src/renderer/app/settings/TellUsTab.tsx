// Settings' Tell us: where the user writes Esoteria a few words (`feedback.send` or desktop
// `/client/feedback` with optional diagnostics).
import { cn } from "../../lib/utils";
import { FeedbackForm } from "./SendFeedbackDialog";
import { SettingsFrame } from "./SettingsFrame";
import { CARD } from "./settings-parts";

export function TellUsTab() {
  return (
    <SettingsFrame tab="tellUs">
      <div className={cn(CARD, "flex flex-col gap-3 p-5")}>
        <FeedbackForm intro="Tell us what you think. A few words is plenty." />
      </div>
    </SettingsFrame>
  );
}
