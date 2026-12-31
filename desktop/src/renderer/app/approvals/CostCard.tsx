// A cost card's body: the credits Atlas would spend, on what and which list, and the balance.
import { useState } from "react";
import { usePutBack } from "../../lib/use-put-back";
import { useDraftFields } from "../../store/card-drafts";
import type { AppActionSpend, CountEdits, CreditSpend } from "../../../contract/generated";
import { DotBar } from "../../components/dot-bar";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";
import { actionWords } from "./LaunchCard";
import { SpendMeter } from "./card-meters";
import { CameBack, Lines, QUIET, runsOnLines, Warnings } from "./card-parts";
import { type InPlaceProps, sendsOnModEnter, useReport } from "./in-place";

function credits(amount: number): string {
  return amount.toLocaleString("en-US", { maximumFractionDigits: 1 });
}

function creditsWord(amount: number): string {
  return `${credits(amount)} credit${amount === 1 ? "" : "s"}`;
}

const balanceInSight = (balance: number | null, estimate: number | null) =>
  balance === null || (estimate !== null && estimate > balance);

function LeftOut({ count }: { count: number }) {
  if (count === 0) return null;
  const who = count === 1 ? "1 person" : `${count.toLocaleString("en-US")} people`;
  return (
    <p className={QUIET}>
      {who} you left out {count === 1 ? "was" : "were"} dropped from the list first.
    </p>
  );
}

/** `done`: the spend finished, so what came back is its outcome's words. */
export function CostShown({ spend, done }: { spend: CreditSpend; done: boolean }) {
  const outcome = spend.outcome;
  const estimate = `about ${creditsWord(spend.count * spend.credits_each)}`;
  const of = spend.balance === null ? "" : ` of your ${credits(spend.balance)}`;
  return (
    <div className="flex flex-col gap-1.5">
      <p className="m-0 text-meta text-ink-2">
        {spend.prospect_list} · {estimate}
        {of}
      </p>
      {!done && <SpendMeter spends={spend.count * spend.credits_each} left={spend.balance} />}
      <LeftOut count={spend.left_out} />
      {done && outcome && <p className="m-0 mt-1">{outcome.said}</p>}
      {outcome && outcome.balance !== null && (
        <p className={QUIET}>Balance now {credits(outcome.balance)} credits</p>
      )}
      <Warnings warnings={spend.warnings} />
    </div>
  );
}

/** Inline count stepper while waiting so over-balance or oversized runs adjust directly. */
export function CostInPlace({ spend, report, onSend }: InPlaceProps & { spend: CreditSpend }) {
  const [typed, setTyped] = useDraftFields(String(spend.count), { names: { text: "Count" } });
  const count = Number(typed);
  const whole = Number.isInteger(count) && count >= 1 && count <= spend.most;
  const over = spend.balance !== null && count * spend.credits_each > spend.balance;
  const edits: CountEdits = whole && count !== spend.count ? { count } : {};
  useReport({ edits, ready: whole && !over }, report);
  const step = (delta: number) => {
    const base = whole ? count : spend.count;
    const next = Math.min(spend.most, Math.max(1, base + delta));
    setTyped(String(next));
  };
  const shownEstimate = whole ? count * spend.credits_each : 0;
  return (
    <div className="flex flex-col gap-2" onKeyDown={sendsOnModEnter(onSend)}>
      <Lines
        lines={[
          ["List", <span className="font-medium text-ink">{spend.prospect_list}</span>],
          [
            "How many",
            spend.most > 1 ? (
              <span className="my-1 inline-flex items-baseline gap-1.5">
                <span className="inline-flex h-7 items-center rounded-[6px] px-0.5 shadow-[inset_0_0_0_1px_var(--color-hair)]">
                  <Button
                    type="button"
                    size="icon-xs"
                    variant="ghost"
                    aria-label="Decrease count"
                    disabled={!whole || count <= 1}
                    onClick={() => step(-1)}
                  >
                    <Icon name="minus" size="xs" />
                  </Button>
                  <input
                    aria-label="How many"
                    type="number"
                    min={1}
                    max={spend.most}
                    value={typed}
                    onChange={(event) => setTyped(event.target.value)}
                    className="h-7 w-12 self-baseline bg-transparent text-center text-meta font-medium text-ink outline-none"
                  />
                  <Button
                    type="button"
                    size="icon-xs"
                    variant="ghost"
                    aria-label="Increase count"
                    disabled={!whole || count >= spend.most}
                    onClick={() => step(1)}
                  >
                    <Icon name="plus" size="xs" />
                  </Button>
                </span>
                <span className="text-ink-3">
                  of {spend.most.toLocaleString("en-US")} {spend.unit}
                </span>
              </span>
            ) : (
              `${spend.count.toLocaleString("en-US")} ${spend.unit}`
            ),
          ],
        ]}
      />
      {spend.most > 1 && (
        <HowMany
          count={whole ? count : spend.count}
          most={spend.most}
          affords={
            spend.balance === null ? null : Math.floor(spend.balance / (spend.credits_each || 1))
          }
          unit={spend.unit}
          onSlide={(next) => setTyped(String(next))}
        />
      )}
      <Lines
        lines={[
          [
            "Estimate",
            `about ${creditsWord(shownEstimate)}${spend.balance === null ? "" : ` of your ${credits(spend.balance)}`}`,
          ],
        ]}
      />
      <LeftOut count={spend.left_out} />
      {whole && over && spend.balance !== null && (
        <p className="m-0 text-meta text-warn">
          More than the {credits(spend.balance)} credits you have left.
        </p>
      )}
      <Warnings warnings={spend.warnings} />
    </div>
  );
}

/** The list from its first to its last, slid along to where the credits should stop; the part they
 * can't reach is faintest. */
function HowMany({
  count,
  most,
  affords,
  unit,
  onSlide,
}: {
  count: number;
  most: number;
  affords: number | null;
  unit: string;
  onSlide: (count: number) => void;
}) {
  // Put back in mid-drag, the browser's own slider goes on under the pointer: it is not heard
  // until it is taken up again.
  const [dropped, setDropped] = useState(false);
  const back = usePutBack({
    now: count,
    put: (was) => {
      setDropped(true);
      onSlide(was);
    },
  });
  const reach = affords === null ? 1 : Math.min(1, affords / most);
  return (
    <DotBar
      columns={52}
      rows={3}
      share={(count - 1) / (most - 1)}
      // As far as it is slid in ink, the rest faint, and what the credits can't reach fainter
      // still.
      inkAt={(along) => (along <= (count - 1) / (most - 1) ? 1 : along <= reach ? 0.24 : 0.09)}
      className="my-1 max-w-[520px]"
      title={reach < 1 ? "The faintest dots are past the credits you have left" : undefined}
      aria-label={`Slide how many ${unit}`}
      min={1}
      max={most}
      value={count}
      onFocus={back.onFocus}
      onPointerDown={() => {
        setDropped(false);
        back.takeUp();
      }}
      onPointerUp={() => setDropped(false)}
      onChange={(event) => {
        if (!dropped) onSlide(Number(event.target.value));
      }}
      onKeyDown={(event) => {
        if (back.onEscape(event)) return setDropped(false);
        if (event.key.startsWith("Arrow")) event.stopPropagation();
      }}
    />
  );
}

function appEstimate(action: AppActionSpend): string {
  if (action.estimated_credits === null) return "unknown";
  return `${action.up_to ? "up to " : ""}${creditsWord(action.estimated_credits)}`;
}

/** `done`: the action finished, so what came back is the app's answer. */
export function AppActionShown({
  action,
  done,
  titled = false,
}: {
  action: AppActionSpend;
  done: boolean;
  /** The card's title is the action, so its line folds. */
  titled?: boolean;
}) {
  const outcome = action.outcome;
  const runs = runsOnLines(action.runs_on);
  return (
    <div className="flex flex-col gap-1.5">
      <Lines
        atFold={[
          ...(titled ? [] : ["Action"]),
          ...runs.shown.map(([name]) => name),
          "Estimate",
          ...(balanceInSight(action.balance, action.estimated_credits) ? ["Balance"] : []),
        ]}
        alsoFolded={runs.inside}
        lines={[
          ["Action", actionWords(action.action)],
          ...runs.shown,
          ["Estimate", appEstimate(action)],
          ["Balance", action.balance === null ? "unknown" : `${credits(action.balance)} credits`],
        ]}
      />
      {done && outcome && <p className="m-0 mt-1">{outcome.said}</p>}
      {done && outcome?.answer && <CameBack answer={outcome.answer} />}
      {outcome && outcome.balance !== null && (
        <p className={QUIET}>Balance now {credits(outcome.balance)} credits</p>
      )}
      <Warnings warnings={action.warnings} />
    </div>
  );
}
