// An inbox read's result, opened in its row: what it found, when it last ran and how it went.
import { useRepZone } from "../../api/settings";
import { pastWhenOf } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import type { TrailEntry } from "../../api/trail";
import { Icon } from "../../components/icon";
import { Button } from "../../components/ui/button";

const STATUS = { success: "Completed", failed: "Failed", skipped: "Skipped" };

export function TrailRun({ record, onClose }: { record: TrailEntry; onClose: () => void }) {
  const now = new Date(useNow(60_000));
  const zone = useRepZone();
  const result = record.attribution?.inboxRun;
  return (
    <section
      id={resultId(record)}
      aria-label="Inbox read result"
      className="mx-4 mt-1 mb-3 flex flex-col gap-2 rounded-paper bg-paper px-4 py-3 text-meta shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
    >
      <header className="flex items-center justify-between">
        <b>Inbox read</b>
        <Button
          variant="plain"
          size="icon-sm"
          title="Close result"
          aria-label="Close inbox read result"
          onClick={onClose}
        >
          <Icon name="x" size="s" />
        </Button>
      </header>
      <p className="m-0">{record.text}</p>
      <dl className="m-0 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-ink-2 [&_dd]:m-0 [&_dt]:text-ink-3">
        {record.at && (
          <>
            <dt>Last run</dt>
            <dd>
              <time dateTime={record.at}>{pastWhenOf(Date.parse(record.at), now, zone)}</time>
            </dd>
          </>
        )}
        {result && (
          <>
            <dt>Status</dt>
            <dd>{STATUS[result.status]}</dd>
            <dt>Runs with this result</dt>
            <dd>{result.count}</dd>
          </>
        )}
      </dl>
    </section>
  );
}

export const resultId = (record: TrailEntry) => `result-${record.id.replace(/[^\w-]/g, "-")}`;
