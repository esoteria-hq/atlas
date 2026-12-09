// A Quote card's body: a Sales quote, Atlas's work for no more than its "up to", then its receipt.
import type {
  QuoteLine,
  QuoteMailboxesReady,
  QuoteReceipt,
  QuoteSending,
  QuoteStep,
  SalesQuote,
} from "../../../contract/generated";
import { useQuoteMonths } from "../../api/quote-months";
import { dollars } from "../../lib/dollars";
import { fullDateOf } from "../../lib/time";
import { Lines } from "./card-parts";

const CELL = "py-1 pr-3 text-left align-baseline last:pr-0 last:text-right";
const MONTHS = [1, 3, 12] as const;
const BOUGHT: ReadonlySet<QuoteStep> = new Set(["mailboxes", "domains"]);

/** `waiting`: the quote can still be paid, so its months can still change. */
export function QuoteShown({
  quote,
  cardId,
  waiting,
  contentRevision = 1,
}: {
  quote: SalesQuote;
  cardId: string;
  waiting: boolean;
  contentRevision?: number;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <p className="m-0 text-meta text-ink-3">
        {quote.renewing && !quote.receipt
          ? `Your ${countWords(quote.mailboxes?.count ?? 0)} end on ${fullDateOf(quote.renewing.ends_at * 1000)}.`
          : `For ${quote.who}`}
      </p>
      {quote.receipt ? (
        <Receipt receipt={quote.receipt} renewed={quote.renewing !== null} />
      ) : (
        <Offer quote={quote} cardId={cardId} waiting={waiting} contentRevision={contentRevision} />
      )}
    </div>
  );
}

function Offer({
  quote,
  cardId,
  waiting,
  contentRevision = 1,
}: {
  quote: SalesQuote;
  cardId: string;
  waiting: boolean;
  contentRevision?: number;
}) {
  return (
    <>
      <table aria-label="What it costs" className="w-full border-collapse text-meta text-ink-2">
        <thead className="text-ink-3">
          <tr>
            {["Step", "How many", "Each", "Most"].map((label) => (
              <th key={label} scope="col" className={`${CELL} font-normal`}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {quote.lines.map((line) => (
            <tr key={line.step} className="border-t border-hair-2">
              <td className={CELL}>{line.what}</td>
              <td className={CELL}>
                {line.per ? "" : "Up to "}
                {line.most.toLocaleString("en-US")}
              </td>
              <td className={CELL}>{eachWords(line)}</td>
              <td className={`${CELL} tabular-nums`}>{dollars(line.most_cost_micro_usd)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot className="font-medium text-ink">
          <tr className="border-t border-hair-2">
            <td colSpan={3} className={CELL}>
              Up to
            </td>
            <td className={`${CELL} tabular-nums`}>{dollars(quote.maximum_micro_usd)}</td>
          </tr>
        </tfoot>
      </table>
      {quote.mailboxes &&
        (waiting ? (
          <MonthsChoice
            contentRevision={contentRevision}
            cardId={cardId}
            months={quote.mailboxes.months}
            label={quote.renewing ? "Renew them for" : "Keep the mailboxes for"}
          />
        ) : (
          <p className="m-0 text-meta text-ink-2">
            Atlas mailboxes for {monthsWords(quote.mailboxes.months)}
          </p>
        ))}
      {quote.renewing && !quote.receipt && (
        <p className="m-0 text-meta text-ink-2">
          Renewed, they're yours until {fullDateOf(quote.renewing.until * 1000)}.
        </p>
      )}
      {quote.mailboxes_ready && (
        <p role="status" className="m-0 text-meta text-ink-2">
          {readyWords(quote.mailboxes_ready)}
        </p>
      )}
      {quote.sending && <p className="m-0 text-meta text-ink-2">{sendingWords(quote.sending)}</p>}
      {quote.footer && <FooterPreview footer={quote.footer} />}
      <Lines
        lines={[
          ["Atlas balance", dollars(quote.balance_micro_usd)],
          ["Set aside", dollars(quote.set_aside_micro_usd)],
          ["Left after", dollars(quote.left_after_micro_usd)],
        ]}
      />
    </>
  );
}

function readyWords({ ready, of }: QuoteMailboxesReady): string {
  if (ready === of) return "Your Atlas mailboxes are ready to send.";
  return `Your Atlas mailboxes are getting ready: ${ready.toLocaleString("en-US")} of ${of.toLocaleString("en-US")} are ready, and nothing is sent from them until every one is.`;
}

function eachWords(line: QuoteLine): string {
  if (!line.price_each_micro_usd) return "Free";
  return `${dollars(line.price_each_micro_usd)} ${line.per ? `a ${line.per}` : "each"}`;
}

function monthsWords(months: number): string {
  return months === 1 ? "1 month" : `${months.toLocaleString("en-US")} months`;
}

function countWords(count: number): string {
  return count === 1 ? "1 Atlas mailbox" : `${count.toLocaleString("en-US")} Atlas mailboxes`;
}

function MonthsChoice({
  contentRevision,
  cardId,
  months,
  label,
}: {
  cardId: string;
  months: number;
  label: string;
  contentRevision: number;
}) {
  const { choose, pending, problem } = useQuoteMonths(cardId, contentRevision);
  const shown = pending ?? months;
  const offered = (MONTHS as readonly number[]).includes(shown);
  return (
    <div className="flex flex-col gap-1.5">
      <div
        role="group"
        aria-label={label}
        className="flex flex-wrap items-center gap-2 text-meta text-ink-2"
      >
        <span className="text-ink-3">{label}</span>
        <span className="inline-flex items-center gap-0.5 rounded-full bg-paper p-0.5 shadow-[inset_0_0_0_1px_var(--color-hair-2)]">
          {MONTHS.map((each) => (
            <button
              key={each}
              type="button"
              data-raw="chip"
              aria-pressed={each === shown}
              disabled={!choose || pending !== null}
              onClick={() => each !== shown && choose?.(each)}
              className={`rounded-full px-2.5 py-1 text-meta font-medium transition-colors disabled:opacity-50 ${
                each === shown
                  ? "bg-paper-2 text-ink shadow-(--shadow-card)"
                  : "text-ink-3 hover:text-ink"
              }`}
            >
              {monthsWords(each)}
            </button>
          ))}
        </span>
        {!offered && <span>{monthsWords(shown)}</span>}
      </div>
      {problem && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {problem}
        </p>
      )}
    </div>
  );
}

function sendingWords({
  mailbox,
  atlas_mailboxes,
  owned,
  emails,
  over_days,
}: QuoteSending): string {
  const count = emails === 1 ? "1 email" : `${emails.toLocaleString("en-US")} emails`;
  const over =
    over_days === 0 ? "on one day" : over_days === 1 ? "over 1 day" : `over ${over_days} days`;
  const from = mailbox ?? `${owned ? "your " : ""}${countWords(atlas_mailboxes ?? 0)}`;
  return `From ${from}: ${count} to each person ${over}`;
}

function FooterPreview({ footer }: { footer: string }) {
  return (
    <div
      role="group"
      aria-label="Every email ends with"
      className="flex flex-col gap-0.5 rounded-inset bg-paper px-3 py-2 text-faint text-ink-3"
    >
      <span className="text-ink-2">Every email ends with</span>
      {footer.split("\n").map((line, index) => (
        <span key={index}>{line}</span>
      ))}
    </div>
  );
}

function Receipt({ receipt, renewed }: { receipt: QuoteReceipt; renewed: boolean }) {
  const missed = receipt.lines.reduce((sum, line) => sum + line.not_found, 0);
  return (
    <>
      <table aria-label="What it found" className="w-full border-collapse text-meta text-ink-2">
        <thead className="text-ink-3">
          <tr>
            {["Step", "Found", "Charged"].map((label) => (
              <th key={label} scope="col" className={`${CELL} font-normal`}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {receipt.lines.map((line) => (
            <tr key={line.step} className="border-t border-hair-2">
              <td className={CELL}>{line.what}</td>
              <td className={CELL}>
                {line.found.toLocaleString("en-US")} of {line.quoted.toLocaleString("en-US")}{" "}
                {BOUGHT.has(line.step) ? (renewed ? "renewed" : "bought") : "found"}
              </td>
              <td className={`${CELL} tabular-nums`}>{dollars(line.charged_micro_usd)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {missed > 0 && (
        <p className="m-0 text-meta text-ink-3">{missed.toLocaleString("en-US")} not found, free</p>
      )}
      {receipt.mailboxes_end_at !== null && (
        <p className="m-0 text-meta text-ink-2">
          Your Atlas mailboxes are yours until {fullDateOf(receipt.mailboxes_end_at * 1000)}.
        </p>
      )}
      <Lines
        lines={[
          ["Charged", dollars(receipt.charged_micro_usd)],
          ["Returned", dollars(receipt.returned_micro_usd)],
          ["Atlas balance now", dollars(receipt.balance_micro_usd)],
        ]}
      />
    </>
  );
}
