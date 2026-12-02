// A Quote card's body: a Sales quote, Atlas's own work for no more than its "up to". While it waits:
// who it's for, each step with how many at most, the price each ("Free" for research and writing)
// and the most it can cost (Atlas mailboxes a month each, their domains a year each), the total, for
// a campaign Atlas runs the mailbox it sends from (the rep's own, or how many Atlas mailboxes) with
// its sequence and the footer every email ends with, for Atlas mailboxes how many months to keep
// them (the 1, 3 and 12 buttons, which the engine prices again: approval.quote_months) and, once
// paid, how many of them are ready while they are getting ready to send; and the rep's Atlas
// balance, what Pay and start sets aside and what it leaves (while Pay is held back too, which
// card-bars.tsx says why). Once its work is done: the receipt, each step's found (mailboxes:
// bought) of quoted with what it charged, how many weren't found (free), the total charged, what
// went back, the balance now and when the Atlas mailboxes end; no status line says how it went
// (.scratch/card-system/spec.md decision 5), and once settled it leaves Home. A renewal quote, which Atlas posts a week before the rep's Atlas mailboxes end, says when they
// end, offers the months to renew them for and until when that keeps them, and its receipt says
// they were renewed. It has no editor: Change asks Atlas in words, and the engine sends back a new
// revision it priced afresh.
import type {
  QuoteLine,
  QuoteMailboxesReady,
  QuoteReceipt,
  QuoteSending,
  QuoteStep,
  SalesQuote,
} from "../../../contract/generated";
import { useQuoteMonths } from "../../api/quote-months";
import { Button } from "../../components/ui/button";
import { dollars } from "../../lib/dollars";
import { fullDateOf } from "../../lib/time";
import { Lines } from "./card-parts";

const CELL = "py-1 pr-3 text-left align-baseline last:pr-0 last:text-right";
// The months the card offers to keep Atlas mailboxes for; any other number is said in words.
const MONTHS = [1, 3, 12] as const;
// The steps whose lines are bought, not found.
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

/** Whether the Atlas mailboxes a paid quote bought can send yet: "… getting ready: 2 of 6 are
 * ready, …" until every one is. */
function readyWords({ ready, of }: QuoteMailboxesReady): string {
  if (ready === of) return "Your Atlas mailboxes are ready to send.";
  return `Your Atlas mailboxes are getting ready: ${ready.toLocaleString("en-US")} of ${of.toLocaleString("en-US")} are ready, and nothing is sent from them until every one is.`;
}

/** A line's price each: "$0.001 each", "$10.00 a month", or "Free". */
function eachWords(line: QuoteLine): string {
  if (!line.price_each_micro_usd) return "Free";
  return `${dollars(line.price_each_micro_usd)} ${line.per ? `a ${line.per}` : "each"}`;
}

/** "1 month", "3 months". */
function monthsWords(months: number): string {
  return months === 1 ? "1 month" : `${months.toLocaleString("en-US")} months`;
}

/** "1 Atlas mailbox", "6 Atlas mailboxes". */
function countWords(count: number): string {
  return count === 1 ? "1 Atlas mailbox" : `${count.toLocaleString("en-US")} Atlas mailboxes`;
}

/** How long to keep the Atlas mailboxes (or, renewing them, how much longer): 1, 3 or 12 months a
 * click away, the engine pricing them again; months said in words show as chosen, no button
 * pressed. */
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
  const { choose, problem } = useQuoteMonths(cardId, contentRevision);
  const offered = (MONTHS as readonly number[]).includes(months);
  return (
    <div className="flex flex-col gap-1.5">
      <div
        role="group"
        aria-label={label}
        className="flex flex-wrap items-center gap-2 text-meta text-ink-2"
      >
        <span className="text-ink-3">{label}</span>
        {MONTHS.map((each) => (
          <Button
            key={each}
            size="sm"
            variant={each === months ? "primary" : "quiet"}
            aria-pressed={each === months}
            disabled={!choose}
            onClick={() => each !== months && choose?.(each)}
          >
            {monthsWords(each)}
          </Button>
        ))}
        {!offered && <span>{monthsWords(months)}</span>}
      </div>
      {problem && (
        <p role="alert" className="m-0 text-meta font-medium text-ink">
          {problem}
        </p>
      )}
    </div>
  );
}

/** What a campaign Atlas runs sends, in the engine's words: "From dana@acme.com: 3 emails to each
 * person over 14 days", "From 6 Atlas mailboxes: …" when the Atlas mailboxes the quote buys send
 * it, or "From your 4 Atlas mailboxes: …" when the ones the rep already has do. */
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

/** The lines every email of the campaign ends with, as recipients will read them. */
function FooterPreview({ footer }: { footer: string }) {
  return (
    <div
      role="group"
      aria-label="Every email ends with"
      className="flex flex-col gap-0.5 rounded-[6px] bg-paper-3 px-3 py-2 text-faint text-ink-3"
    >
      <span className="text-ink-2">Every email ends with</span>
      {footer.split("\n").map((line) => (
        <span key={line}>{line}</span>
      ))}
    </div>
  );
}

/** `renewed`: the receipt of a renewal quote, whose mailbox lines were renewed, not bought. */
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
