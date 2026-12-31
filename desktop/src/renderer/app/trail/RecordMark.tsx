// What a record leads with wherever Activity shows it: the app it was done in, by its own mark,
// else its kind's icon.
import { Icon } from "../../components/icon";
import type { TrailEntry } from "../../api/trail";
import { cn } from "../../lib/utils";
import { AppLogo } from "../approvals";
import { iconOf as appIconOf, logoOf } from "../connectors";
import { appIn, iconOf } from "./trail-words";

export function RecordMark({
  record,
  small = false,
  solid = false,
  className,
}: {
  record: TrailEntry;
  small?: boolean;
  solid?: boolean;
  className?: string;
}) {
  const app = appIn(record);
  if (app && (logoOf(app) || appIconOf(app)))
    return <AppLogo id={app} className={cn(small ? "size-4" : "size-[18px]", className)} />;
  return (
    <Icon name={iconOf(record)} size={small ? "s" : "m"} solid={solid} className={className} />
  );
}
