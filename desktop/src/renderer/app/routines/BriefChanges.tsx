// The meeting briefs' Change when and Change what on their rows under Atlas's own, each pick saved
// at once as the briefs' settings.
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { useAccountApi } from "../../api/engine-account";
import { ROUTINES_KEY } from "../../api/routines";
import { type BriefChanges, SETTINGS_KEY, useSettings } from "../../api/settings";
import { Icon } from "../../components/icon";
import { toast } from "../../components/toast";
import { buttonVariants } from "../../components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "../../components/ui/dropdown-menu";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { notSaved } from "../settings";

export const PRE_MEETING = "brief:pre";
export const POST_MEETING = "brief:post";

const LEADS = {
  "15_minutes": "15 minutes before",
  "30_minutes": "30 minutes before",
  "60_minutes": "An hour before",
  day_before: "The day before a first outside meeting",
} as const;
const OUTSIDE = "Only meetings with someone outside your company";

const isLead = (value: string): value is keyof typeof LEADS => value in LEADS;

function useBriefChange() {
  const { configureBriefs } = useAccountApi();
  const settings = useSettings().data;
  const queries = useQueryClient();
  const offline = useOffline();
  const [saving, setSaving] = useState(false);
  const save = async (changes: BriefChanges, said: string) => {
    if (!configureBriefs) return;
    setSaving(true);
    const saved = await attempt(
      configureBriefs(changes).then(async () => {
        await Promise.all([
          queries.invalidateQueries({ queryKey: SETTINGS_KEY }),
          queries.invalidateQueries({ queryKey: ROUTINES_KEY }),
        ]);
        toast(said);
      }),
    );
    if (!saved.ok) toast(notSaved(saved.error));
    setSaving(false);
  };
  return { settings: configureBriefs ? settings : null, busy: offline || saving, save };
}

function ChangeMenu({
  label,
  busy,
  children,
}: {
  label: string;
  busy: boolean;
  children: ReactNode;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        disabled={busy}
        aria-label={label}
        title={label}
        className={buttonVariants({ variant: "faint", size: "icon-sm" })}
      >
        <Icon name="pen" size="s" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-[380px] max-w-[calc(100vw-32px)]">
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const Heading = ({ children }: { children: ReactNode }) => (
  <span className="block px-2.5 pt-1.5 pb-1 text-faint font-medium text-ink-3">{children}</span>
);

export function PreMeetingWhen() {
  const { settings, busy, save } = useBriefChange();
  if (!settings?.preLead || !settings.preMeetings) return null;
  return (
    <ChangeMenu label="Change when" busy={busy}>
      <Heading>How long before</Heading>
      <DropdownMenuRadioGroup
        value={settings.preLead}
        onValueChange={(lead) => {
          if (isLead(lead))
            void save({ pre_lead: lead }, `Pre-meeting briefs now come ${lowerLead(lead)}.`);
        }}
      >
        {Object.entries(LEADS).map(([value, words]) => (
          <DropdownMenuRadioItem key={value} value={value}>
            {words}
          </DropdownMenuRadioItem>
        ))}
      </DropdownMenuRadioGroup>
      <DropdownMenuSeparator />
      <Heading>Which meetings</Heading>
      <DropdownMenuRadioGroup
        value={settings.preMeetings}
        onValueChange={(value) => {
          const outside = value === "external";
          void save(
            { pre_meetings: outside ? "external" : "all" },
            outside
              ? "Pre-meeting briefs now come only for meetings with someone outside your company."
              : "Pre-meeting briefs now come for every meeting.",
          );
        }}
      >
        <DropdownMenuRadioItem value="all">Every meeting</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="external">{OUTSIDE}</DropdownMenuRadioItem>
      </DropdownMenuRadioGroup>
    </ChangeMenu>
  );
}

const lowerLead = (lead: keyof typeof LEADS) =>
  lead === "day_before"
    ? "the day before a first outside meeting, an hour before the rest"
    : LEADS[lead].charAt(0).toLowerCase() + LEADS[lead].slice(1) + " each meeting";

export function PostMeetingWhat() {
  const { settings, busy, save } = useBriefChange();
  if (!settings?.postMeetings) return null;
  return (
    <ChangeMenu label="Change what" busy={busy}>
      <DropdownMenuRadioGroup
        value={settings.postMeetings}
        onValueChange={(value) => {
          const outside = value === "external";
          void save(
            { post_meetings: outside ? "external" : "all" },
            outside
              ? "Atlas now writes up only meetings with someone outside your company."
              : "Atlas now writes up every recorded meeting.",
          );
        }}
      >
        <DropdownMenuRadioItem value="all">Every recorded meeting</DropdownMenuRadioItem>
        <DropdownMenuRadioItem value="external">{OUTSIDE}</DropdownMenuRadioItem>
      </DropdownMenuRadioGroup>
    </ChangeMenu>
  );
}
