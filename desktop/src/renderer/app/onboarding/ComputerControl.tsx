// Computer control on this Mac, using the same per-device switches as Connectors.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { MacConnectorState } from "../../../preload/bridge";
import { MAC_APPS_KEY } from "../../api/local-connectors";
import { attempt } from "../../lib/attempt";
import { onMac } from "../../lib/platform";

const QUIET = [...MAC_APPS_KEY, "quietly"] as const;
const LEVELS = [
  { name: "Answers only", apps: false, screen: false },
  { name: "Apps", apps: true, screen: false },
  { name: "Apps and full screen", apps: true, screen: true },
] as const;
type Level = (typeof LEVELS)[number];

function levelOf(states: MacConnectorState[]) {
  const apps = states.find((one) => one.connector === "mac_apps");
  const screen = states.find((one) => one.connector === "mac_screen_control");
  if (!apps || !screen) return null;
  const selected = LEVELS.find((level) => level.apps === apps.on && level.screen === screen.on);
  return { selected, apps, screen };
}

async function apply(level: Level) {
  const mac = window.atlas.mac;
  let states = await mac.readQuietly();
  // Revoke the foreground first on a downgrade and enable it last on an upgrade.
  const order = level.screen
    ? (["mac_apps", "mac_screen_control"] as const)
    : (["mac_screen_control", "mac_apps"] as const);
  for (const key of order) {
    const requested = key === "mac_apps" ? level.apps : level.screen;
    const current = states.find((one) => one.connector === key);
    if (!current) throw new Error("Computer control unavailable");
    if (current.on === requested) continue;
    states = await (requested ? mac.switchOn(key) : mac.switchOff(key));
    if (states.find((one) => one.connector === key)?.on !== requested)
      throw new Error("Computer control unchanged");
  }
  return states;
}

export function useComputerControl() {
  const queries = useQueryClient();
  const read = useQuery({
    queryKey: QUIET,
    queryFn: () => window.atlas.mac.readQuietly(),
    enabled: onMac(),
  });
  const [picked, pick] = useState<Level | null>(null);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const current = !read.isError && read.data && levelOf(read.data);
  const change = current && picked !== current.selected ? picked : null;
  async function save(done: () => void) {
    if (!change) return done();
    if (saving) return;
    setSaving(true);
    setFailed(false);
    const result = await attempt(apply(change));
    if (result.ok) queries.setQueryData(QUIET, result.value);
    else {
      setFailed(true);
      await read.refetch();
    }
    void queries.invalidateQueries({ queryKey: MAC_APPS_KEY, exact: true });
    pick(null);
    setSaving(false);
    if (result.ok) done();
  }
  return {
    current,
    change,
    saving,
    save,
    failed,
    unreadable: read.isError,
    choose: (level: Level) => {
      pick(level);
      setFailed(false);
    },
  };
}

export function ComputerControl({
  control,
  ready,
}: {
  control: ReturnType<typeof useComputerControl>;
  ready: boolean;
}) {
  if (control.unreadable)
    return (
      <p role="alert" className="m-0 text-meta text-ink-2">
        Atlas couldn't read computer control. Check Apps and Full-screen control in Connectors.
      </p>
    );
  if (!control.current) return null;
  const choice = control.change ?? control.current.selected;
  const needsAccess = choice?.apps && !ready;
  return (
    <fieldset
      disabled={control.saving}
      className="m-0 min-w-0 border-0 p-0"
      aria-labelledby="control-label"
    >
      <legend className="w-full px-1">
        <span className="flex flex-wrap items-baseline justify-between gap-1">
          <span id="control-label" className="text-meta font-medium text-ink-2">
            Computer control
          </span>
          <span className="text-faint text-ink-3">Change later in Connectors</span>
        </span>
      </legend>
      <div className="mt-2 grid grid-cols-1 gap-2 min-[620px]:grid-cols-3">
        {LEVELS.map((level) => (
          <label
            key={level.name}
            className="flex cursor-pointer items-center gap-2 rounded-paper border border-hair px-3 py-2.5 text-meta has-checked:border-ink has-checked:bg-paper-2"
          >
            <input
              type="radio"
              name="control"
              className="m-0 accent-ink"
              checked={level === choice}
              onChange={() => control.choose(level)}
            />
            {level.name}
          </label>
        ))}
      </div>
      <p aria-live="polite" className="mt-2 mb-0 px-1 text-meta text-ink-2">
        {!choice
          ? "Full-screen control is on and Apps is off. Click to approve each full-screen task. Press ⌘⇧Esc to stop."
          : choice.screen
            ? "Atlas can see your full display and use your cursor across apps. Click to approve each full-screen task. Press ⌘⇧Esc to stop."
            : choice.apps
              ? "Approve each app before Atlas can click and type in it. You keep your cursor."
              : "Atlas can answer and draft in the pill. You decide what to insert."}
      </p>
      {needsAccess && (
        <p className="m-0 px-1 text-meta text-ink-2">
          App control needs Accessibility and Screen Recording. Saving your choice alone won’t grant
          access.
        </p>
      )}
      {control.failed && (
        <p role="alert" className="mt-2 mb-0 px-1 text-meta text-ink">
          Atlas couldn't save the whole choice. Check what's on and try again.
        </p>
      )}
    </fieldset>
  );
}
