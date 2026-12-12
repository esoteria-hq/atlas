// The permission checklist: one row each, its own key asking for it, ticked once allowed.
import { type Dispatch, type SetStateAction, useEffect, useState } from "react";
import { GRANT_KEYS, type GrantKey, type GrantStates } from "../../../preload/bridge";
import { isCoachGrantKey } from "../../../preload/permission-coach";
import { Icon } from "../../components/icon";
import { Mark } from "../../components/mark";
import { Chip } from "../../components/ui/chip";
import { asksOnlyTheMic } from "../../lib/platform";
import { Button } from "../../components/ui/button";
import { askWord, type GrantRow, rowKeys, rowState, stuckSwitch } from "./grant-rows";
import { every } from "../../lib/timers";
import { attempt } from "../../lib/attempt";

const READ_EVERY_MS = 3_000;
/** macOS takes seconds to read the browsers' Automation, so calls in the browser are read apart. */
const READS: readonly (readonly GrantKey[])[] = [
  GRANT_KEYS.filter((key) => key !== "browser_calls"),
  ["browser_calls"],
];

const only = (states: GrantStates, keys: readonly GrantKey[]): Partial<GrantStates> =>
  Object.fromEntries(keys.map((key) => [key, states[key]]));

function readInto(
  setStates: Dispatch<SetStateAction<GrantStates | null>>,
  setAnswered: Dispatch<SetStateAction<ReadonlySet<GrantKey>>>,
) {
  for (const keys of READS)
    window.atlas.grants.read(keys).then(
      (got) => {
        setStates((was) => {
          const patch = only(got, keys);
          if (was && keys.every((key) => was[key] === patch[key])) return was;
          return { ...(was ?? got), ...patch };
        });
        setAnswered((was) =>
          keys.every((key) => was.has(key)) ? was : new Set([...was, ...keys]),
        );
      },
      () => undefined,
    );
}

export function useGrantChecklist() {
  const [states, setStates] = useState<GrantStates | null>(null);
  const [asking, setAsking] = useState<GrantKey | null>(null);
  const [asked, setAsked] = useState<ReadonlySet<GrantKey>>(new Set());
  const [answered, setAnswered] = useState<ReadonlySet<GrantKey>>(new Set());
  useEffect(() => {
    const refresh = () => readInto(setStates, setAnswered);
    refresh();
    const stop = every(READ_EVERY_MS, () => {
      if (document.visibilityState === "visible") refresh();
    });
    window.addEventListener("focus", refresh);
    return () => {
      stop();
      window.removeEventListener("focus", refresh);
    };
  }, []);
  const askEach = async (keys: readonly GrantKey[]) => {
    const [row] = keys;
    if (!row) return;
    setAsking(row);
    for (const key of keys) {
      if (states?.[key] === "granted") continue;
      const said = await attempt(window.atlas.grants.ask(key));
      if (said.ok) {
        const now = said.value;
        setStates((was) => was && { ...was, [key]: now });
      }
    }
    setAsking(null);
    setAsked((was) => new Set(was).add(row));
    readInto(setStates, setAnswered);
  };
  return {
    states,
    asking,
    asked,
    answered,
    ask: (key: GrantKey) => askEach([key]),
    askRow: (row: GrantRow) => {
      const keys = rowKeys(row);
      const readable = keys.filter((key) => states?.[key] !== "unknown");
      return askEach(readable.length ? readable : keys);
    },
    guideAll: async (keys: readonly GrantKey[]) => {
      const pending = keys.filter((key) => states?.[key] !== "granted");
      if (pending.length === 0) return;
      const prompts = pending.filter((key) => !isCoachGrantKey(key));
      const switches = pending.filter(isCoachGrantKey);
      if (prompts.length > 0) await askEach(prompts);
      if (switches.length > 0) {
        setAsking(switches[0] ?? null);
        if (window.atlas.grants.guide) {
          await attempt(window.atlas.grants.guide(switches));
        } else {
          await askEach(switches);
        }
        setAsking(null);
        setAsked((was) => new Set([...was, ...switches]));
        readInto(setStates, setAnswered);
      }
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
  label?: string;
}) {
  const windows = asksOnlyTheMic();
  return (
    <ul
      aria-label={label}
      className="m-0 flex list-none flex-col overflow-hidden rounded-[14px] bg-paper-2 p-0 shadow-(--shadow-card)"
    >
      {rows.map((row) => {
        // A row of two waits for both reads: macOS takes seconds to answer for the browsers'
        // Automation.
        const waiting = !rowKeys(row).every((key) => checklist.answered.has(key));
        const allowed = !waiting && rowState(row, checklist.states) === "granted";
        const stuck =
          !allowed && checklist.asked.has(row.key) && !windows ? stuckSwitch(row) : null;
        return (
          <li
            key={row.key}
            className="grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-3.5 gap-y-2 px-4 py-3.5 [&+&]:border-t [&+&]:border-hair-2"
          >
            <Mark icon={row.icon} />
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
