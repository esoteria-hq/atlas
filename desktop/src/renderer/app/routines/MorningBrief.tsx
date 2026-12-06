// The morning brief's switch and time on Routines, saved as the brief's settings, which the
// built-in Morning brief routine reads, so either place shows the other's change. They stand on
// that routine's row under Atlas's own (`MorningBriefSwitch` and `MorningBriefTime`, with
// `useMorningBriefLine` under its name), else as a small group (`MorningBriefGroup`). The switch
// shows the press at once and goes back if the save fails; the time, beside it, is saved with Save
// once changed, in the user's saved time zone. Nothing shows where this Atlas keeps no morning
// brief, or while its settings are read: never a control at a guessed default. A read that failed
// says so, with Try again.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { clockWords } from "../../../shared/clock-words";
import { ROUTINES_KEY, UPCOMING_KEY } from "../../api/routines";
import { type SettingsRead, SETTINGS_KEY, useSettings } from "../../api/settings";
import { useSources } from "../../api/sources";
import { ReadFailed, Section } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { notSaved } from "../settings";

/** The built-in Morning brief routine's id. */
export const MORNING_BRIEF = "brief:morning";

/** What the brief's settings read failed to read, in the row's line and the group's alert. */
const SETTINGS = "the morning brief's settings";

/** "America/New_York" as said: "New York". */
const zonePlace = (name: string): string => (name.split("/").pop() ?? name).replace(/_/g, " ");

/** The brief's settings as this page can use them: read (null where this Atlas keeps no morning
 * brief), failed with no copy to show, or still reading. */
function useBriefSettings() {
  const read = useSettings();
  const settings = read.data;
  return {
    settings: settings?.morningBrief == null ? null : settings,
    failed: !settings && read.isError,
    retry: () => void read.refetch(),
    retrying: read.isFetching,
  };
}

/** The line under the Morning brief's name when it has something to say: its settings couldn't be
 * read, it can't run without the user's time zone, or changing it waits for Atlas. */
export function useMorningBriefLine(): string | undefined {
  const { settings, failed } = useBriefSettings();
  const offline = useOffline();
  if (failed) return `Atlas couldn't read ${SETTINGS}.`;
  if (!settings) return undefined;
  if (offline)
    return "Atlas hasn't answered yet. Changing the morning brief waits until it's back.";
  if (settings.morningTime && !settings.timezone)
    return "Atlas needs your time zone before the morning brief can run.";
  return undefined;
}

/** The switch; Try again after a read that failed; else nothing. */
export function MorningBriefSwitch() {
  const { settings, failed, retry, retrying } = useBriefSettings();
  const offline = useOffline();
  const { flip, set } = useMorningBrief();
  if (failed)
    return (
      <Button size="sm" variant="ghost" disabled={retrying} onClick={retry}>
        Try again
      </Button>
    );
  if (settings?.morningBrief == null) return null;
  const on = flip ?? settings.morningBrief;
  return (
    <Switch
      on={on}
      label="Morning brief"
      // One save at a time: a second press while the first lands would flicker it.
      disabled={offline || flip !== null}
      onFlip={() => void set(!on)}
    />
  );
}

/** When the brief arrives, once its settings are read and keep a time; else nothing. */
export function MorningBriefTime() {
  const { settings } = useBriefSettings();
  if (!settings?.morningTime) return null;
  return <MorningTime settings={settings} time={settings.morningTime} />;
}

/** With no Morning brief row to stand beside: its keys as a small group at the page's top. */
export function MorningBriefGroup() {
  const { settings, failed, retry, retrying } = useBriefSettings();
  const line = useMorningBriefLine();
  if (!settings && !failed) return null;
  return (
    <Section label="Morning brief" anchor="morning-brief">
      {failed ? (
        <ReadFailed what={SETTINGS} onRetry={retry} busy={retrying} />
      ) : (
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            <span className="text-row text-ink">What needs you, each morning.</span>
            {line && <span className="text-meta text-ink-3">{line}</span>}
          </span>
          <MorningBriefTime />
          <MorningBriefSwitch />
        </div>
      )}
    </Section>
  );
}

/** The switch's press, shown at once and kept once it saved; the routines read it again too. */
function useMorningBrief() {
  const sources = useSources();
  const queries = useQueryClient();
  const [flip, setFlip] = useState<boolean | null>(null);
  const set = async (on: boolean) => {
    setFlip(on);
    const saved = await attempt(
      sources.setMorningBrief(on).then(() => {
        queries.setQueryData<SettingsRead | null>(SETTINGS_KEY, (was) =>
          was ? { ...was, morningBrief: on } : was,
        );
        void queries.invalidateQueries({ queryKey: ROUTINES_KEY });
        void queries.invalidateQueries({ queryKey: UPCOMING_KEY });
        toast(
          on
            ? "The morning brief is on."
            : "The morning brief is off. Atlas waits until you open it.",
        );
      }),
    );
    if (!saved.ok) toast(notSaved(saved.error));
    setFlip(null);
  };
  return { flip, set };
}

/** The times the morning brief can be set to, every quarter hour ("06:00"). The saved time joins
 * them when it falls between, and stays a choice while another is picked. */
const QUARTER_HOURS = Array.from({ length: 96 }, (_, i) =>
  [Math.floor(i / 4), (i % 4) * 15].map((n) => String(n).padStart(2, "0")).join(":"),
);

/** "06:30" as every other time on the page says it: "6:30 am". */
const timeSaid = (time: string) => {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  return clockWords(hour, minute);
};

/** When the morning brief arrives (`time`, as saved); Save shows once it changed. */
function MorningTime({ settings, time }: { settings: SettingsRead; time: string }) {
  const { setMorningTime } = useSources();
  const queries = useQueryClient();
  const offline = useOffline();
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  if (!setMorningTime) return null;
  const value = draft ?? time;
  const save = async () => {
    setSaving(true);
    const saved = await attempt(
      setMorningTime(value).then(async () => {
        await queries.invalidateQueries({ queryKey: SETTINGS_KEY });
        await queries.invalidateQueries({ queryKey: ROUTINES_KEY });
        await queries.invalidateQueries({ queryKey: UPCOMING_KEY });
        setDraft(null);
        toast("Morning brief time saved.");
      }),
    );
    if (!saved.ok) toast(notSaved(saved.error));
    setSaving(false);
  };
  return (
    <span data-ui-anchor="delivery-time" className="flex items-center gap-2">
      {draft !== null && draft !== time && (
        <Button size="sm" disabled={offline || saving || !value} onClick={() => void save()}>
          Save
        </Button>
      )}
      <select
        aria-label="Morning brief time"
        value={value}
        disabled={offline || saving}
        title={settings.timezone ? `${zonePlace(settings.timezone)} time` : undefined}
        onChange={(event) => setDraft(event.target.value)}
        className="h-8 w-[7.5rem] rounded-inset bg-paper-2 px-2.5 text-meta text-ink tabular-nums shadow-(--shadow-line) outline-none focus-visible:outline-2 focus-visible:outline-ink"
      >
        {[...new Set([...QUARTER_HOURS, time, value])].sort().map((each) => (
          <option key={each} value={each}>
            {timeSaid(each)}
          </option>
        ))}
      </select>
    </span>
  );
}
