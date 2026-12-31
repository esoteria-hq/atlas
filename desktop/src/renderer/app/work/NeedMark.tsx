// What a row of `Needs you` leads with on the Work pages: the app its card acts in, by its own
// mark, else its kind's icon.
import type { Need } from "../../api/needs";
import { Icon } from "../../components/icon";
import { AppLogo, logoIdOf } from "../approvals";
import { needIcon } from "../needs/need-marks";

export function NeedMark({ need }: { need: Need }) {
  const app = need.from === "approval" ? logoIdOf(need.part.card) : null;
  if (app) return <AppLogo id={app} className="size-[18px] text-ink-2" />;
  return <Icon name={needIcon(need)} className="text-ink-2" />;
}
