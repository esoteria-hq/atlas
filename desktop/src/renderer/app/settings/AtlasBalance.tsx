// Settings → Billing's Atlas balance: what is available for the work Atlas supplies itself, big,
// with what open holds set aside, then its History, every entry the newest first ("Testing grant",
// when, "+$1,000.00"). Hidden where this Atlas keeps no balance; a read that fails says so rather
// than show none.
import type { BalanceEntry, BalanceEntryKind } from "../../../contract/generated";
import { useAtlasBalance } from "../../api/atlas-balance";
import { Skeleton } from "../../components/page";
import { dollars } from "../../lib/dollars";
import { whenOf } from "../../lib/time";
import { Button } from "../../components/ui/button";
import { Group, NOTE, Row, ROWS, VALUE } from "./settings-parts";

/** What each entry is, in the rep's words. */
const ENTRY_WORDS: Readonly<Record<BalanceEntryKind, string>> = {
  grant: "Testing grant",
  hold: "Set aside for a quote",
  charge: "Charged",
  release: "Returned",
};

/** How each entry moves what is available: a grant and a return add, a hold takes away, and a
 * charge is paid from its quote's hold, so moves nothing by itself. */
const SIGNS: Readonly<Record<BalanceEntryKind, string>> = {
  grant: "+",
  release: "+",
  hold: "−",
  charge: "",
};

export function AtlasBalanceSection() {
  const read = useAtlasBalance();
  const balance = read.data;
  if (balance === null) return null;
  // eslint-disable-next-line react/purity -- a clock read in render, until ESO-308 moves it to useNow
  const now = new Date();
  return (
    <>
      <Group title="Atlas balance" anchor="atlas-balance">
        {read.isPending ? (
          <Skeleton />
        ) : !balance ? (
          <div className="flex flex-col items-start gap-2">
            <p className={NOTE}>Atlas can't read your Atlas balance right now, so it shows none.</p>
            <Button size="sm" disabled={read.isFetching} onClick={() => void read.refetch()}>
              Try again
            </Button>
          </div>
        ) : (
          <ul className={ROWS}>
            <Row
              title="Available"
              sub={
                balance.held_micro_usd > 0
                  ? `${dollars(balance.held_micro_usd)} is set aside for work under way.`
                  : "Pays for the people, emails and mailboxes Atlas finds for you."
              }
            >
              <b className="font-display text-[1.75rem] leading-none text-ink tabular-nums">
                {dollars(balance.available_micro_usd)}
              </b>
            </Row>
          </ul>
        )}
      </Group>
      {balance && balance.entries.length > 0 && (
        <Group title="History">
          <ul aria-label="Atlas balance entries" className={ROWS}>
            {balance.entries.map((entry) => (
              <EntryLine key={entry.id} entry={entry} now={now} />
            ))}
          </ul>
        </Group>
      )}
    </>
  );
}

function EntryLine({ entry, now }: { entry: BalanceEntry; now: Date }) {
  const at = entry.at * 1000;
  return (
    <Row
      title={ENTRY_WORDS[entry.kind]}
      sub={<time dateTime={new Date(at).toISOString()}>{whenOf(at, now)}</time>}
    >
      <span className={`${VALUE} tabular-nums`}>
        {`${SIGNS[entry.kind]}${dollars(entry.amount_micro_usd)}`}
      </span>
    </Row>
  );
}
