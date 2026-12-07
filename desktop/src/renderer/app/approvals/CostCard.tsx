// A cost card's body: the credits Atlas would spend, on what and which list, and the balance.
import { useDraftFields } from "../../store/card-drafts";
import type { AppActionSpend, CountEdits, CreditSpend } from "../../../contract/generated";
import { Button } from "../../components/ui/button";
import { actionWords } from "./LaunchCard";
import { CameBack, FIELD, Lines, QUIET, RunsOn, Warnings } from "./card-parts";
import { CardMainKey } from "../../components/card-frame";

function credits(amount: number): string {
  return amount.toLocaleString("en-US", { maximumFractionDigits: 1 });
}

function creditsWord(amount: number): string {
  return `${credits(amount)} credit${amount === 1 ? "" : "s"}`;
}

function counted(count: number, unit: CreditSpend["unit"]): string {
  if (count === 1) return unit === "companies" ? "1 company" : "1 person";
  return `${count.toLocaleString("en-US")} ${unit}`;
}

const balanceInSight = (balance: number | null, estimate: number | null) =>
  balance === null || (estimate !== null && estimate > balance);

function Spending({ spend, count }: { spend: CreditSpend; count: number }) {
  const estimate = count * spend.credits_each;
  return (
    <Lines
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

function appEstimate(action: AppActionSpend): string {
  if (action.estimated_credits === null) return "unknown";
  return `${action.up_to ? "up to " : ""}${creditsWord(action.estimated_credits)}`;
}

/** `done`: the action finished, so what came back is the app's answer. */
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

/** Approve sends the count only when changed, 1 to the list's most, within a known balance. */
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
  const [typed, setTyped] = useDraftFields(String(spend.count), { names: { text: "How many" } });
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
