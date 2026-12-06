// The meeting briefs' settings on their rows under Atlas's own: the pre-meeting brief's Change when
// (how long before, and which meetings get one) and the post-meeting brief's Change what (which
// meetings get a write-up). A pick saves at once as the briefs' settings, which the built-ins'
// words on Routines and the brief loop both read, so the row says the change once Atlas has it.
// Nothing shows while the settings are read or couldn't be: never a choice at a guessed default.
import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { ROUTINES_KEY, UPCOMING_KEY } from "../../api/routines";
import { type BriefChanges, SETTINGS_KEY, useSettings } from "../../api/settings";
import { useSources } from "../../api/sources";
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

/** A choice saved as the briefs' settings, then the settings and the routines read again. */
function useBriefChange() {
  const { configureBriefs } = useSources();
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
          queries.invalidateQueries({ queryKey: UPCOMING_KEY }),
        ]);
        toast(said);
      }),
    );
    if (!saved.ok) toast(notSaved(saved.error));
    setSaving(false);
  };
  return { settings: configureBriefs ? settings : null, busy: offline || saving, save };
}

/** A Change key and its menu, which its key names. */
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
        className={buttonVariants({ variant: "ghost", size: "sm" })}
      >
        {label}
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-[380px] max-w-[calc(100vw-32px)]">
        {children}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

const Heading = ({ children }: { children: ReactNode }) => (
  <span className="block px-2.5 pt-1.5 pb-1 text-faint font-medium text-ink-3">{children}</span>
);

/** How long before a meeting its brief comes, and which meetings get one. */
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

/** Which meetings get a write-up once their recording's transcript is ready. */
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
