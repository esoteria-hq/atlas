// A cost card's body: the app whose credits Atlas would spend, what for, on which list, how many,
// the estimate and the rep's balance (or that it is unknown), how many people the rep left out were
// dropped from the list first, what to know before approving, and once done what came back; the
// editor changes how many only, never past the list or the balance. A cost card that runs an app's
// action instead shows the action, what it runs on, its estimate and the balance, and once done
// what the app answered; it has no editor.
import { useDraftFields } from "../../store/card-drafts";
import type { AppActionSpend, CountEdits, CreditSpend } from "../../../contract/generated";
import { Button } from "../../components/ui/button";
import { actionWords } from "./LaunchCard";
import { CameBack, FIELD, Lines, QUIET, RunsOn, Warnings } from "./card-parts";
import { CardMainKey } from "../../components/card-frame";

/** Credits as the rep reads them: 25, 1,250, 2.5. */
function credits(amount: number): string {
  return amount.toLocaleString("en-US", { maximumFractionDigits: 1 });
}

/** A number of credits with its word: 1 credit, 0.5 credits. */
function creditsWord(amount: number): string {
  return `${credits(amount)} credit${amount === 1 ? "" : "s"}`;
}

/** A count of people or companies as it reads: "1 person", "1,200 people". */
function counted(count: number, unit: CreditSpend["unit"]): string {
  if (count === 1) return unit === "companies" ? "1 company" : "1 person";
  return `${count.toLocaleString("en-US")} ${unit}`;
}

/** R198: the balance stays in sight when it is unknown or the estimate is over it; else it may
 * fold. A fold hides detail, never what the yes pays for. */
const balanceInSight = (balance: number | null, estimate: number | null) =>
  balance === null || (estimate !== null && estimate > balance);

function Spending({ spend, count }: { spend: CreditSpend; count: number }) {
  const estimate = count * spend.credits_each;
  return (
    <Lines
      // R198: what the yes pays for stays in sight: the action, the list, how many and how much.
      atFold={[
        "Action",
        "List",
        "How many",
        "Estimate",
        ...(balanceInSight(spend.balance, estimate) ? ["Balance"] : []),
      ]}
      lines={[
        ["Action", spend.action],
        ["List", spend.prospect_list],
        ["How many", counted(count, spend.unit)],
        ["Estimate", `about ${credits(count * spend.credits_each)} credits`],
        ["Balance", spend.balance === null ? "unknown" : `${credits(spend.balance)} credits`],
      ]}
    />
  );
}

/** How many on the list the rep left out were dropped from it before anything is spent. */
function LeftOut({ count }: { count: number }) {
  if (count === 0) return null;
  const who = count === 1 ? "1 person" : `${count.toLocaleString("en-US")} people`;
  return (
    <p className={QUIET}>
      {who} you left out {count === 1 ? "was" : "were"} dropped from the list first.
    </p>
  );
}

/** `done`: the spend finished, so what came back is its outcome's words; a spend that stopped
 * says so in the card's problem instead. */
export function CostShown({ spend, done }: { spend: CreditSpend; done: boolean }) {
  const outcome = spend.outcome;
  // One line, as Grok Bot's spend card: the heading says what and how many (the user, 2026-11-06).
  const estimate = `about ${creditsWord(spend.count * spend.credits_each)}`;
  const of = spend.balance === null ? "" : ` of your ${credits(spend.balance)}`;
  return (
    <div className="flex flex-col gap-1">
      <p className="m-0 text-meta text-ink-2">
        {spend.prospect_list} · {estimate}
        {of}
      </p>
      <LeftOut count={spend.left_out} />
      {done && outcome && <p className="mt-2">{outcome.said}</p>}
      {outcome && outcome.balance !== null && (
        <p className={QUIET}>Balance now {credits(outcome.balance)} credits</p>
      )}
      <Warnings warnings={spend.warnings} />
    </div>
  );
}

/** An app action's estimate: "up to" when the app charges only when it finds something. */
function appEstimate(action: AppActionSpend): string {
  if (action.estimated_credits === null) return "unknown";
  return `${action.up_to ? "up to " : ""}${creditsWord(action.estimated_credits)}`;
}

/** A cost card that runs an app's action. `done`: it finished, so what came back is the app's
 * answer; one that stopped says why in the card's problem instead. */
export function AppActionShown({ action, done }: { action: AppActionSpend; done: boolean }) {
  const outcome = action.outcome;
  return (
    <div className="flex flex-col gap-1">
      <Lines lines={[["Action", actionWords(action.action)]]} />
      <RunsOn runsOn={action.runs_on} />
      <Lines
        atFold={[
          "Estimate",
          ...(balanceInSight(action.balance, action.estimated_credits) ? ["Balance"] : []),
        ]}
        lines={[
          ["Estimate", appEstimate(action)],
          ["Balance", action.balance === null ? "unknown" : `${credits(action.balance)} credits`],
        ]}
      />
      {done && outcome && <p className="mt-2">{outcome.said}</p>}
      {done && outcome?.answer && <CameBack answer={outcome.answer} />}
      {outcome && outcome.balance !== null && (
        <p className={QUIET}>Balance now {credits(outcome.balance)} credits</p>
      )}
      <Warnings warnings={action.warnings} />
    </div>
  );
}

/** How many, as the rep edits it; Approve sends the count only when changed, and only while it
 * is 1 to the most the list holds and its estimate within a known balance. */
export function CostEditor({
  spend,
  disabled,
  yes,
  onYes,
  onCancel,
}: {
  spend: CreditSpend;
  disabled: boolean;
  yes: string;
  onYes: (edits: CountEdits) => void;
  onCancel: () => void;
}) {
  const [typed, setTyped] = useDraftFields(String(spend.count));
  const count = Number(typed);
  const whole = Number.isInteger(count) && count >= 1 && count <= spend.most;
  const over = spend.balance !== null && count * spend.credits_each > spend.balance;
  return (
    <div className="flex flex-col gap-2">
      <label className="grid grid-cols-[4rem_1fr] items-center gap-2">
        <span className="text-meta text-ink-3">How many</span>
        <input
          aria-label="How many"
          type="number"
          min={1}
          max={spend.most}
          className={FIELD}
          value={typed}
          onChange={(event) => setTyped(event.target.value)}
        />
      </label>
      <Spending spend={spend} count={whole ? count : 0} />
      <p className={QUIET}>
        Up to {spend.most.toLocaleString("en-US")} {spend.unit} on the list.
      </p>
      {whole && over && spend.balance !== null && (
        <p className="m-0 text-meta text-warn">
          More than the {credits(spend.balance)} credits you have left.
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button size="sm" variant="ghost" onClick={onCancel}>
          Cancel
        </Button>
        <CardMainKey
          disabled={disabled || !whole || over}
          onClick={() => onYes(count === spend.count ? {} : { count })}
        >
          {yes}
        </CardMainKey>
      </div>
    </div>
  );
}
