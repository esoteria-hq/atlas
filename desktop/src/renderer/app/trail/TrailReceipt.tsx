// A record's receipt, opened beside the list: what Atlas did in the user's name, as it went.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { TrailUndo } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import type { TrailEntry } from "../../api/trail";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { useRepZone } from "../../api/settings";
import { clockIn, dateIn } from "../../lib/time";
import { useLinks } from "../shell/links";
import { byAtlasItself, byWords } from "./trail-words";
import { FinancialLine, WorthLine } from "../approvals";
import { RecordMark } from "./RecordMark";

function kindOf(record: TrailEntry): string {
  if (record.value?.worth === "answer" && !record.flags?.out) return "Answer";
  if (!record.flags?.out) return "Done for you";
  if (record.display?.from?.startsWith("calendar")) return "Booked in your name";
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

export function TrailReceipt({ record, onClose }: { record: TrailEntry; onClose: () => void }) {
  const links = useLinks();
  const byValue = record.attribution?.by;
  const by = byWords(byValue);
  const link = record.display?.link;
  const sent = record.receipt?.sent;
  const opens = record.receipt?.opens;
  const changed = record.receipt?.changed;
  const worth = record.value?.worth;
  const financial = record.value?.financial;
  const undo = record.attribution?.undo;
  const zone = useRepZone();
  const when = record.at
    ? `${dateIn(new Date(record.at), zone, {
        weekday: "short",
        month: "short",
        day: "numeric",
      }).replace(",", "")}, ${clockIn(new Date(record.at), zone)}`
    : null;
  return (
    <article aria-label={record.text} className="flex flex-col gap-4 p-5 text-body">
      <header className="flex items-center gap-2 text-meta text-ink-3">
        <RecordMark record={record} className="text-ink-2" />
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
      <h2 className="m-0 text-title font-medium text-ink [text-wrap:balance]">{record.text}</h2>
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
            <dt>Authorized by</dt>
            <dd className={byAtlasItself(byValue) ? "font-medium" : undefined}>{by}</dd>
          </>
        )}
        {sent?.to && sent.to.length > 0 && (
          <>
            <dt>To</dt>
            <dd>{sent.to.join(", ")}</dd>
          </>
        )}
        {changed && changed.length > 0 && (
          <>
            <dt>Also changed</dt>
            <dd>{changed.join(", ")}</dd>
          </>
        )}
        {record.display?.detail && (
          <>
            <dt>About</dt>
            <dd>{record.display.detail}</dd>
          </>
        )}
      </dl>
      {financial ? (
        <FinancialLine value={financial} />
      ) : (
        typeof worth === "object" && <WorthLine worth={worth} />
      )}
      {worth === "answer" && (
        <p className="m-0 rounded-[10px] bg-paper px-3 py-2 text-meta text-ink-3">
          An answer: it counts in the month's answers, with no dollar.
        </p>
      )}
      {sent && (
        <div className="flex flex-col gap-1.5 rounded-[10px] bg-paper px-4 py-3">
          {sent.subject && <b className="font-medium text-ink">{sent.subject}</b>}
          {record.flags?.out ? (
            <SentWords body={sent.body} />
          ) : (
            <div className="text-ink-2">
              <Markdown text={sent.body} />
            </div>
          )}
        </div>
      )}
      {opens && (
        <a
          href={opens.url}
          target="_blank"
          rel="noreferrer"
          className="w-fit text-meta text-ink underline underline-offset-[3px]"
        >
          Open in {opens.app}
        </a>
      )}
      {link && links.leads(link) && (
        <div>
          <Button variant="quiet" size="sm" onClick={() => links.follow(link)}>
            {LEADS[link.to] ?? "Open it"}
          </Button>
        </div>
      )}
      {undo && <UndoKey id={record.id} undo={undo} />}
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
