// The morning brief's switch and time on Routines, saved as the brief's settings.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { clockWords } from "../../../shared/clock-words";
import { useAccountApi } from "../../api/engine-account";
import { ROUTINES_KEY } from "../../api/routines";
import { type SettingsRead, SETTINGS_KEY, useSettings } from "../../api/settings";
import { ReadFailed } from "../../components/page";
import { toast, toastWithUndo } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { Select } from "../../components/ui/select";
import { Switch } from "../../components/ui/switch";
import { attempt } from "../../lib/attempt";
import { useOffline } from "../../store/reach";
import { notSaved } from "../settings";
import { focusOn } from "./focus-on";
import { RoutineCard } from "./RoutineCard";
import { saidRhythm } from "./rhythm";

export const MORNING_BRIEF = "brief:morning";

const SETTINGS = "the morning brief's settings";

const zonePlace = (name: string): string => (name.split("/").pop() ?? name).replace(/_/g, " ");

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
      disabled={offline || flip !== null}
      onFlip={() => void set(!on)}
    />
  );
}

/** The time it comes, to pick; `words` in its place while it can't be picked here. */
export function MorningBriefTime({ words }: { words?: string }) {
  const { settings } = useBriefSettings();
  if (!settings?.morningTime) return words ?? null;
  return (
    <>
      {words && <span className="sr-only">{words}</span>}
      <MorningTime settings={settings} time={settings.morningTime} />
    </>
  );
}

/** Whether the brief has settings to show while no routine of the list is it. */
export function useBriefAlone(missing: boolean): boolean {
  const { settings, failed } = useBriefSettings();
  return missing && (!!settings || failed);
}

/** The brief with no routine of its own in the list: its switch and time all the same. */
export function MorningBriefCard({ now, zone }: { now: Date; zone?: string | null | undefined }) {
  const { settings, failed, retry, retrying } = useBriefSettings();
  const line = useMorningBriefLine();
  if (failed)
    return (
      <li className="w-[248px] flex-none list-none">
        <ReadFailed what={SETTINGS} onRetry={retry} busy={retrying} />
      </li>
    );
  const time = settings?.morningTime;
  return (
    <RoutineCard
      id={MORNING_BRIEF}
      data-ui-anchor="morning-brief"
      looks={{ icon: "sun", light: "dawn" }}
      dim={!settings?.morningBrief}
      rhythm={time ? saidRhythm(`every day at ${timeSaid(time)}`) : null}
      now={now}
      zone={zone}
      corner={<MorningBriefSwitch />}
      foot={time && <MorningBriefTime />}
    >
      <span className="text-row leading-[1.3] font-medium">Morning brief</span>
      <span className="text-meta text-ink-3">{line ?? "What needs you, each morning."}</span>
    </RoutineCard>
  );
}

/** Pulling the brief's run along the strip sets its time; null while that can't be saved. */
export function useMorningTimeSet(): ((time: string) => Promise<boolean>) | null {
  const { settings } = useBriefSettings();
  const { setMorningTime } = useAccountApi();
  const queries = useQueryClient();
  const offline = useOffline();
  const was = settings?.morningTime;
  if (!setMorningTime || !was || !settings.morningBrief || offline) return null;
  const put = async (time: string) => {
    const saved = await attempt(
      setMorningTime(time).then(async () => {
        await queries.invalidateQueries({ queryKey: SETTINGS_KEY });
        await queries.invalidateQueries({ queryKey: ROUTINES_KEY });
      }),
    );
    if (!saved.ok) toast(notSaved(saved.error));
    return saved.ok;
  };
  return async (time) => {
    const done = await put(time);
    if (done)
      toastWithUndo(`The morning brief now comes at ${timeSaid(time)}.`, {
        label: "Move the morning brief",
        run: () => {
          focusOn(MORNING_BRIEF);
          void put(was).then(() => focusOn(MORNING_BRIEF));
        },
      });
    return done;
  };
}

function useMorningBrief() {
  const account = useAccountApi();
  const queries = useQueryClient();
  const [flip, setFlip] = useState<boolean | null>(null);
  const set = async (on: boolean) => {
    setFlip(on);
    const saved = await attempt(
      account.setMorningBrief(on).then(() => {
        queries.setQueryData<SettingsRead | null>(SETTINGS_KEY, (was) =>
          was ? { ...was, morningBrief: on } : was,
        );
        void queries.invalidateQueries({ queryKey: ROUTINES_KEY });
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

const QUARTER_HOURS = Array.from({ length: 96 }, (_, i) =>
  [Math.floor(i / 4), (i % 4) * 15].map((n) => String(n).padStart(2, "0")).join(":"),
);

const timeSaid = (time: string) => {
  const [hour = 0, minute = 0] = time.split(":").map(Number);
  return clockWords(hour, minute);
};

function MorningTime({ settings, time }: { settings: SettingsRead; time: string }) {
  const { setMorningTime } = useAccountApi();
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
      <Select
        className="w-[7.5rem]"
        size="sm"
        aria-label="Morning brief time"
        value={value}
        disabled={offline || saving}
        title={settings.timezone ? `${zonePlace(settings.timezone)} time` : undefined}
        onChange={(event) => setDraft(event.target.value)}
      >
        {[...new Set([...QUARTER_HOURS, time, value])].sort().map((each) => (
          <option key={each} value={each}>
            {timeSaid(each)}
          </option>
        ))}
      </Select>
    </span>
  );
}
