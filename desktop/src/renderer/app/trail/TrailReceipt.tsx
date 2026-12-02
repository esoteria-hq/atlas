// A record's receipt, opened beside the list (round 7, the creative director: "a statement you
// can't open is not a statement"): what Atlas did in the rep's name, exactly as it went (who to, the
// subject, the words), when, on whose say-so, and what it put in play with the same "How?" as the
// card the user said yes to. Escape (its page's layer, Rule B) or the x closes it. A card that went opens in its own app
// ("Open in Gmail"), and where the record leads somewhere else too (the person, the chat), a key
// goes there. One done only for the user (a Rolodex delete, a skill saved) is headed Done for you,
// with the other pages it changed. A skill the weekly review saved on its own carries an Undo.
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { TrailUndo } from "../../../contract/generated";
import { answerOf } from "../../api";
import { useEngine } from "../../api/engine-context";
import type { TrailRecord } from "../../api/trail";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { Button } from "../../components/ui/button";
import { attempt } from "../../lib/attempt";
import { clockOf } from "../../lib/time";
import { useLinks } from "../shell/links";
import { byAtlasItself, byWords } from "./trail-words";
import { FinancialLine, WorthLine } from "../approvals";

/** What kind of thing it was, in a few words. */
function kindOf(record: TrailRecord): string {
  if (record.worth === "answer" && !record.out) return "Answer";
  if (!record.out) return "Done for you";
  if (record.from?.startsWith("calendar")) return "Booked in your name";
  return "Sent in your name";
}

/** Where a record's link goes, in words for its key. */
const LEADS: Record<string, string> = {
  person: "Open their page",
  session: "Open the chat",
  routines: "Open Routines",
  meeting: "Open the meeting",
  document: "Open it",
  memory: "Open What Atlas knows",
  settings: "Open Settings",
};

export function TrailReceipt({ record, onClose }: { record: TrailRecord; onClose: () => void }) {
  const links = useLinks();
  const by = byWords(record.by);
  const when = record.at
    ? `${new Date(record.at)
        .toLocaleDateString("en-US", { weekday: "short", month: "short", day: "numeric" })
        .replace(",", "")}, ${clockOf(new Date(record.at))}`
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
        <FinancialLine value={record.financial} />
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
            // An answer reads as it did where it was asked: Markdown, shown.
            <div className="text-ink-2">
              <Markdown text={record.sent.body} />
            </div>
          )}
        </div>
      )}
      {record.opens && (
        // Main opens it in the rep's browser (windows.ts), never in this window.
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

/** The record's Undo (`trail.undo`), the user's press alone: offered until it takes, then the
 * record says it was undone, its About what is true now. A press that left it as it was says why
 * under it; one that took says nothing more, as About already says it. */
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

/** What went out, as it was written: a paragraph per block and a line per line, so a list reads
 * as a list to a screen reader too, not one run-on paragraph. */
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
