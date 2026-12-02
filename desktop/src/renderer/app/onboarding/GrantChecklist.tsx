// The permission checklist (old Atlas apps/desktop/src/renderer/components/atlas/GrantChecklist.tsx):
// one row each, its own key asking for it, ticked once allowed. Read when it opens, when the
// window comes back into focus (the rep was in System Settings), every few seconds while shown,
// and after each ask. A row has one key and nothing else: pressed again, it asks again (main opens
// System Settings for a switch, or for a prompt macOS won't show twice), and the row turns to
// Allowed by itself. Only Full Disk Access says more, since it takes hold when Atlas reopens.
// A row may hold two permissions (a call's), asked one after the other and read as one.
import { useEffect, useState } from "react";
import { GRANT_KEYS, type GrantKey, type GrantStates } from "../../../preload/bridge";
import { Icon } from "../../components/icon";
import { Mark } from "../../components/mark";
import { Chip } from "../../components/ui/chip";
import { asksOnlyTheMic } from "../../lib/platform";
import { Button } from "../../components/ui/button";
import { askWord, type GrantRow, rowKeys, rowState, stuckSwitch } from "./grant-rows";
import { every } from "../../lib/timers";
import { attempt } from "../../lib/attempt";

const READ_EVERY_MS = 3_000;
/** Calls in the browser read the browsers' Automation, which takes macOS seconds (live
 * 2026-11-07), so they are read apart and no other row waits on them. */
const READS: readonly (readonly GrantKey[])[] = [
  GRANT_KEYS.filter((key) => key !== "browser_calls"),
  ["browser_calls"],
];

const only = (states: GrantStates, keys: readonly GrantKey[]): Partial<GrantStates> =>
  Object.fromEntries(keys.map((key) => [key, states[key]]));

export function useGrantChecklist() {
  const [states, setStates] = useState<GrantStates | null>(null);
  const [asking, setAsking] = useState<GrantKey | null>(null);
  const [asked, setAsked] = useState<ReadonlySet<GrantKey>>(new Set());
  /** The permissions a read has answered for: a row waits for all of its own. */
  const [answered, setAnswered] = useState<ReadonlySet<GrantKey>>(new Set());
  const read = () => {
    for (const keys of READS)
      window.atlas.grants.read(keys).then(
        (read) => {
          setStates((was) => ({ ...(was ?? read), ...only(read, keys) }));
          setAnswered((was) =>
            keys.every((key) => was.has(key)) ? was : new Set([...was, ...keys]),
          );
        },
        () => undefined,
      );
  };
  useEffect(() => {
    read();
    const stop = every(READ_EVERY_MS, () => {
      if (document.visibilityState === "visible") read();
    });
    window.addEventListener("focus", read);
    return () => {
      stop();
      window.removeEventListener("focus", read);
    };
  }, [read]);
  /** Asks for each of `keys` not allowed yet, one after the other. `asking` names the first,
   * which is its row's. */
  const askEach = async (keys: readonly GrantKey[]) => {
    const [row] = keys;
    if (!row) return;
    setAsking(row);
    for (const key of keys) {
      if (states?.[key] === "granted") continue;
      const said = await attempt(window.atlas.grants.ask(key));
      // Refused, the last read stands.
      if (said.ok) {
        const now = said.value;
        setStates((was) => was && { ...was, [key]: now });
      }
    }
    setAsking(null);
    setAsked((was) => new Set(was).add(row));
    read();
  };
  return {
    states,
    asking,
    asked,
    answered,
    ask: (key: GrantKey) => askEach([key]),
    // A row of two asks only for those this computer can read, when it can read any.
    askRow: (row: GrantRow) => {
      const keys = rowKeys(row);
      const readable = keys.filter((key) => states?.[key] !== "unknown");
      return askEach(readable.length ? readable : keys);
    },
  };
}

export type GrantChecklist = ReturnType<typeof useGrantChecklist>;

export function GrantRows({
  rows,
  checklist,
  label = "Permissions",
}: {
  rows: readonly GrantRow[];
  checklist: GrantChecklist;
  /** The list's name: onboarding shows two, the needed ones and those for later. */
  label?: string;
}) {
  const windows = asksOnlyTheMic();
  return (
    <ul
      aria-label={label}
      className="m-0 flex list-none flex-col overflow-hidden rounded-paper-2 bg-paper-2 p-0 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      {rows.map((row) => {
        // A row of two waits for both reads: the browsers' Automation takes macOS seconds.
        const waiting = !rowKeys(row).every((key) => checklist.answered.has(key));
        const allowed = !waiting && rowState(row, checklist.states) === "granted";
        const stuck =
          !allowed && checklist.asked.has(row.key) && !windows ? stuckSwitch(row) : null;
        return (
          <li
            key={row.key}
            className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3.5 gap-y-2 px-4 py-3.5 [&+&]:border-t [&+&]:border-hair-2"
          >
            <Mark icon={allowed ? "check" : row.icon} done={allowed} />
            <span className="flex min-w-0 flex-col gap-0.5">
              <b className="truncate text-body">{row.title}</b>
              <span className="text-faint text-ink-3">{row.body}</span>
            </span>
            <span className="flex items-center gap-2 text-meta whitespace-nowrap text-ink-3">
              {allowed ? (
                <Chip tone="ok">
                  <Icon name="check" size="xs" />
                  Allowed
                </Chip>
              ) : (
                <Button
                  variant="quiet"
                  size="sm"
                  aria-label={`${askWord(row)}: ${row.title}`}
                  disabled={checklist.asking !== null || waiting}
                  onClick={() => void checklist.askRow(row)}
                >
                  {askWord(row)}
                </Button>
              )}
            </span>
            {stuck && (
              <span className="col-span-2 col-start-2 flex flex-wrap items-center gap-x-3 gap-y-1.5">
                <span className="min-w-0 flex-1 basis-[280px] text-faint text-ink-3">
                  {stuck.says}
                </span>
                <Button
                  variant="quiet"
                  size="sm"
                  aria-label={`Reopen Atlas for ${row.title}`}
                  onClick={() => void window.atlas.grants.reopen()}
                >
                  Reopen Atlas
                </Button>
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
