// A record's receipt, opened beside the list: what Atlas did in the user's name, as it went.
import { useQueryClient } from "@tanstack/react-query";
import { type Ref, useState } from "react";
import type { TrailUndo } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import type { TrailRecord } from "../../api/trail";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useRepZone } from "../../api/settings";
import { clockIn, dateIn } from "../../lib/time";
import { useLinks } from "../shell/links";
import { byAtlasItself, byWords } from "./trail-words";
import { FinancialLine, type FoldFinancialHow, WorthLine } from "../approvals";

function kindOf(record: TrailRecord): string {
  if (record.worth === "answer" && !record.out) return "Answer";
  if (!record.out) return "Done for you";
  if (record.from?.startsWith("calendar")) return "Booked in your name";
  return "Sent in your name";
}

const LEADS: Record<string, string> = {
  person: "Open their page",
  session: "Open the chat",
  routines: "Open Routines",
  meeting: "Open the meeting",
  document: "Open it",
  memory: "Open What Atlas knows",
  settings: "Open Settings",
};

export function TrailReceipt({
  record,
  onClose,
  foldHow,
}: {
  record: TrailRecord;
  onClose: () => void;
  foldHow: Ref<FoldFinancialHow>;
}) {
  const links = useLinks();
  const by = byWords(record.by);
  const zone = useRepZone();
  const when = record.at
    ? `${dateIn(new Date(record.at), zone, {
        weekday: "short",
        month: "short",
        day: "numeric",
      }).replace(",", "")}, ${clockIn(new Date(record.at), zone)}`
    : null;
  return (
    <article
      aria-label={record.text}
      className="flex flex-col gap-4 rounded-[16px] bg-paper-2 p-5 text-body shadow-[inset_0_0_0_1px_var(--color-hair)]"
    >
      <header className="flex items-center gap-2 text-meta text-ink-3">
        <span className="font-medium text-ink-2">{kindOf(record)}</span>
        <Button
          variant="plain"
          size="icon-sm"
          className="ml-auto"
          title="Close"
          aria-label="Close the receipt"
          onClick={onClose}
        >
          <Icon name="x" size="s" />
        </Button>
      </header>
      <h2 className="m-0 text-body font-medium text-ink [text-wrap:balance]">{record.text}</h2>
      <dl className="m-0 grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1.5 text-meta [&_dd]:m-0 [&_dd]:text-ink [&_dt]:text-ink-3">
        {when && (
          <>
            <dt>When</dt>
            <dd>
              <time dateTime={record.at ?? undefined}>{when}</time>
            </dd>
          </>
        )}
        {by && (
          <>
            <dt>Say-so</dt>
            <dd className={byAtlasItself(record.by) ? "font-medium" : undefined}>{by}</dd>
          </>
        )}
        {record.sent?.to && record.sent.to.length > 0 && (
          <>
            <dt>To</dt>
            <dd>{record.sent.to.join(", ")}</dd>
          </>
        )}
        {record.changed && record.changed.length > 0 && (
          <>
            <dt>Also changed</dt>
            <dd>{record.changed.join(", ")}</dd>
          </>
        )}
        {record.detail && (
          <>
            <dt>About</dt>
            <dd>{record.detail}</dd>
          </>
        )}
      </dl>
      {record.financial ? (
        <FinancialLine value={record.financial} foldHow={foldHow} />
      ) : (
        typeof record.worth === "object" && <WorthLine worth={record.worth} />
      )}
      {record.worth === "answer" && (
        <p className="m-0 rounded-[10px] bg-paper px-3 py-2 text-meta text-ink-3">
          An answer: it counts in the month's answers, with no dollar.
        </p>
      )}
      {record.sent && (
        <div className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-4 py-3">
          {record.sent.subject && <b className="font-medium text-ink">{record.sent.subject}</b>}
          {record.out ? (
            <SentWords body={record.sent.body} />
          ) : (
            <div className="text-ink-2">
              <Markdown text={record.sent.body} />
            </div>
          )}
        </div>
      )}
      {record.opens && (
        <a
          href={record.opens.url}
          target="_blank"
          rel="noreferrer"
          className="w-fit text-meta text-ink underline underline-offset-[3px]"
        >
          Open in {record.opens.app}
        </a>
      )}
      {record.link && links.leads(record.link) && (
        <div>
          <Button
            variant="quiet"
            size="sm"
            onClick={() => record.link && links.follow(record.link)}
          >
            {LEADS[record.link.to] ?? "Open it"}
          </Button>
        </div>
      )}
      {record.undo && <UndoKey id={record.id} undo={record.undo} />}
    </article>
  );
}

const NOT_UNDONE = "Atlas couldn't undo it.";

function UndoKey({ id, undo }: { id: string; undo: TrailUndo }) {
  const engine = useEngine();
  const queries = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  async function press() {
    setBusy(true);
    const done = await attempt(
      engine
        .once("trail.undo", { id })
        .then(answerOf)
        .then(async (answer) => {
          setSaid(answer.undone ? null : answer.said);
          await queries.invalidateQueries({ queryKey: ["trail"] });
        }),
    );
    if (!done.ok) setSaid(done.error instanceof Error ? done.error.message : NOT_UNDONE);
    setBusy(false);
  }
  return (
    <div className="flex flex-col gap-1.5">
      {undo === "offered" ? (
        <div>
          <Button variant="quiet" size="sm" disabled={busy} onClick={() => void press()}>
            Undo
          </Button>
        </div>
      ) : (
        <p className="m-0 text-meta font-medium text-ink-2">Undone</p>
      )}
      {said && (
        <p role="status" className="m-0 text-meta text-ink-2">
          {said}
        </p>
      )}
    </div>
  );
}

function SentWords({ body }: { body: string }) {
  const blocks = body.split(/\n\s*\n/).filter((block) => block.trim());
  return (
    <div className="flex flex-col gap-3 text-ink-2">
      {blocks.map((block, at) => (
        <p key={at} className="m-0 whitespace-pre-wrap">
          {block.replace(/^\n+|\n+$/g, "")}
        </p>
      ))}
    </div>
  );
}
