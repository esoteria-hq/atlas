// A meeting's Write-up tab (old Atlas apps/desktop/src/renderer/views/atlas/MeetingDocs.tsx `WriteDoc`;
// old Atlas ADR-1011, ADR-1932, ADR-1939): the holes in the recording, when it was recorded, its
// summary and what was decided, then the next steps: the risks (raised in the call, with its
// words, or Atlas's reading), each of the rep's commitments with any condition it was said with
// and what Atlas can do about it (Ask Atlas to do it, or Tell Atlas what it needs), those no one
// is confirmed to owe, and what the other side owes. What the check took out folds under it, and
// the rep can say how it was.
import { type FormEvent, useState } from "react";
import type { Commitment, MeetingRecord } from "../../api/meeting";
import { type AtlasSources, useSources } from "../../api/sources";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { ProposalCard } from "../../components/proposal-card";
import { press } from "../../store/voice";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { weekdayDateOf } from "../../lib/time";
import { attempt } from "../../lib/attempt";
import { askInBackground, useBackground } from "../session";
import { captureCaveats, commitmentState, unbackedFold } from "./record-words";
import { timeOfDay } from "../calendar";
import { firstNameOf } from "../rolodex";
import { FocusForPress } from "../shell/keep-place";

const LABEL = "label m-0 mt-2";
const BOX =
  "flex flex-col gap-1.5 rounded-paper px-3.5 py-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)]";
/** The answer a promise that needs nothing is filed with (the engine's `NOTHING_NEEDED`). */
const NOTHING_NEEDED = "Go ahead.";

export function WriteUpTab({
  record,
  meeting,
  onChanged,
  onVerdict,
}: {
  record: MeetingRecord;
  /** The meeting's name, which a promise asked of Atlas names it by. */
  meeting: string;
  /** The record changed (a commitment filed, a rewrite put back): read it again. */
  onChanged: () => void;
  /** The verdict: down asks what was off, in the page's own box. */
  onVerdict: (verdict: "up" | "down" | null) => void;
}) {
  const unbacked = unbackedFold(record);
  const nextSteps = record.yours.length + record.risks.length + record.theirs.length > 0;
  return (
    <>
      {captureCaveats(record).map((caveat) => (
        <p key={caveat} className="m-0 text-ink-3">
          {caveat}
        </p>
      ))}
      <p className="m-0 text-ink-3">
        Recorded from {timeOfDay(record.startedAt)} to {timeOfDay(record.endedAt)}.
      </p>
      {record.rewritten && <PutBack recordId={record.id} onChanged={onChanged} />}
      <h2 className={LABEL}>Summary</h2>
      <Markdown text={record.summary} />
      {record.decisions.length > 0 && (
        <>
          <h2 className={LABEL}>Decisions</h2>
          {record.decisions.map((decision) => (
            <Markdown key={decision} text={decision} />
          ))}
        </>
      )}
      {nextSteps && <h2 className={LABEL}>Next steps</h2>}
      {record.risks.map((risk) => (
        <div key={risk.text} className="flex flex-col gap-0.5">
          <Markdown text={risk.text} />
          <span className="text-meta text-ink-3">
            {risk.basis === "said" && risk.quote
              ? `“${risk.quote}”`
              : "Atlas's reading of the call"}
          </span>
        </div>
      ))}
      <Commitments record={record} meeting={meeting} onChanged={onChanged} />
      {record.unconfirmed.map((c) => (
        <div key={c.task} className={BOX}>
          <p className="m-0 text-row leading-[1.55]">{c.task}</p>
          {c.quote && <span className="text-ink-3">“{c.quote}”</span>}
          {c.condition && <span className="text-ink-3">{conditionSaid(c.condition)}</span>}
          {c.due && <span className="text-ink-3">{dueSaid(c.due)}</span>}
          <span className="text-ink-3">Atlas couldn't confirm who owes this.</span>
        </div>
      ))}
      {record.theirs.map((c) => (
        <div key={`${c.who}:${c.task}`} className={BOX}>
          <p className="m-0 text-row leading-[1.55]">
            <b>{firstNameOf(c.who)}:</b> {c.task}
          </p>
          {c.condition && <span className="text-ink-3">{conditionSaid(c.condition)}</span>}
          {c.due && <span className="text-ink-3">{dueSaid(c.due)}</span>}
        </div>
      ))}
      {unbacked && (
        <>
          <h2 className={LABEL}>Atlas couldn't confirm these</h2>
          <details className="text-meta">
            <summary className="cursor-pointer text-ink-2">{unbacked.label}</summary>
            <ol className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0">
              {unbacked.rows.map((row, i) => (
                <li key={`${i}:${row.line}`} className="flex flex-col">
                  <span className="text-faint text-ink-3">{row.section}</span>
                  {row.line}
                </li>
              ))}
            </ol>
          </details>
        </>
      )}
      {/* Keyed by the kept verdict, so a read of the record that brings the engine's shows it. */}
      <Verdict key={record.verdict ?? "none"} record={record} onVerdict={onVerdict} />
    </>
  );
}

/** A due day as the write-up said it: "Due Mon Sep 28" for a date, its own words otherwise. */
function dueSaid(due: string): string {
  const ymd = /^(\d{4})-(\d{2})-(\d{2})$/.exec(due.trim());
  if (!ymd) return due;
  return `Due ${weekdayDateOf(new Date(Number(ymd[1]), Number(ymd[2]) - 1, Number(ymd[3])))}`;
}

/** A promise's condition or hedge, in the words it was said in. */
const conditionSaid = (condition: string) => `Said with a condition: “${condition}”`;

/** The rep's own commitments, each with where it stands and what Atlas can do about it. */
function Commitments({
  record,
  meeting,
  onChanged,
}: {
  record: MeetingRecord;
  meeting: string;
  onChanged: () => void;
}) {
  const sources = useSources();
  const background = useBackground();
  const [filed, setFiled] = useState<ReadonlySet<number>>(() => new Set());
  const [busy, setBusy] = useState<number | null>(null);
  const [telling, setTelling] = useState<number | null>(null);
  // Asked to tell Atlas, its box takes focus once for that press, never when drawn anew.
  const [told] = useState(() => new FocusForPress());
  const tell = (index: number) => {
    told.press();
    setTelling(index);
  };
  const file = async (c: Commitment, answer: string) => {
    if (busy !== null) return;
    if (!sources.tellAtlas) {
      if (
        askInBackground(
          background,
          askedOf(c, meeting, answer),
          "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
        )
      ) {
        setFiled((all) => new Set(all).add(c.index));
        setTelling(null);
      }
      return;
    }
    setBusy(c.index);
    const told = await attempt(sources.tellAtlas(record.id, c.index, answer));
    if (!told.ok) toast("Atlas couldn't file it just now. Try again.");
    else if (told.value === "busy")
      toast("Atlas's task queue is full right now. Try again in a while.");
    else {
      setFiled((all) => new Set(all).add(c.index));
      setTelling(null);
      onChanged();
      // Atlas works on it in a chat of its own, which joins the rail's Chats.
      background.sessions.refresh();
    }
    setBusy(null);
  };
  // Round 6 (Akash: meeting notes as cards, the one loop everywhere): each of the rep's promises
  // is an Atlas card. Lit (the first that Atlas can act on lights as the page opens), "do it" by
  // voice, the keys the fallback; once filed, waiting on the rep or done it just says so.
  const actionable = record.yours.filter((c) => {
    const st = commitmentState(c, filed.has(c.index));
    return st === "ask" || st === "needs";
  });
  return record.yours.map((c) => {
    const state = commitmentState(c, filed.has(c.index));
    const waiting = state === "ask" || state === "needs";
    const id = `promise-${record.id}-${c.index}`;
    return (
      <ProposalCard
        key={`${c.index}:${c.task}`}
        id={id}
        // The check is for a kept promise; one still open wears the clock it is due by.
        icon={state === "done" ? "check" : "clock"}
        kind="Your promise"
        meta={c.due ? dueSaid(c.due) : "from this call"}
        why={c.quote ? `“${c.quote}”` : undefined}
        title={c.task}
        waiting={waiting}
        aimOnShow={actionable[0]?.index === c.index}
        doing="Filing it with Atlas"
        // A promise is the rep's own: it offers no Not now, so none is said either.
        putsAside={false}
        onVerb={(verb) => {
          if (verb !== "approve") return;
          if (state === "ask") void file(c, NOTHING_NEEDED);
          else tell(c.index);
        }}
        say={
          state === "ask"
            ? [{ words: "Do it", run: () => press(id, "approve", "Do it") }]
            : [
                {
                  words: "Tell Atlas",
                  run: () => tell(c.index),
                  effect: "goes" as const,
                  doing: "Opening it",
                },
              ]
        }
        keys={
          state === "ask" ? (
            <Button
              keepWidth
              size="sm"
              variant="quiet"
              disabled={busy !== null}
              aria-label={`Ask Atlas to do it: ${c.task}`}
              onClick={() => press(id, "approve", "Ask Atlas to do it")}
            >
              {busy === c.index ? "Asking…" : "Ask Atlas to do it"}
            </Button>
          ) : (
            telling !== c.index && (
              <Button
                size="sm"
                variant="quiet"
                aria-label={`Tell Atlas: ${c.needs}`}
                onClick={() => tell(c.index)}
              >
                Tell Atlas
              </Button>
            )
          )
        }
        status={
          state === "done" ? (
            <Chip>
              <Icon name="check" size="xs" />
              Done
            </Chip>
          ) : state === "filed" ? (
            <Chip tone="work">Atlas is on it</Chip>
          ) : state === "waiting" ? (
            <Chip tone="ink">Waiting on you</Chip>
          ) : undefined
        }
      >
        {c.condition && <p className="m-0 text-meta text-ink-2">{conditionSaid(c.condition)}</p>}
        {state === "needs" && <p className="m-0 text-meta text-ink-2">Atlas needs: {c.needs}</p>}
        {state === "needs" && telling === c.index && (
          <TellAtlas
            needs={c.needs ?? "What Atlas needs"}
            busy={busy !== null}
            boxRef={told.take}
            onClose={() => setTelling(null)}
            onSend={(answer) => void file(c, answer)}
          />
        )}
      </ProposalCard>
    );
  });
}

/** The rep's promise as asked of Atlas in a chat: the promise they picked and their own answer
 * to what Atlas needs, nothing Atlas read of it from the meeting. The engine's `write_up.tell`
 * says the same (`atlas/api/write_up_handlers.py` `asked`). */
function askedOf(c: Commitment, meeting: string, answer: string): string {
  const ask = `Handle this promise from ${meeting} for me: ${c.task}.`;
  if (c.needs) return `${ask} You asked: "${c.needs}" My answer: ${answer}`;
  return answer.trim() === NOTHING_NEEDED ? ask : `${ask} ${answer}`;
}

/** What Atlas needs, answered in the row: Enter sends, Escape closes. */
function TellAtlas({
  needs,
  busy,
  boxRef,
  onClose,
  onSend,
}: {
  needs: string;
  busy: boolean;
  /** Its box, which takes focus once for the press that opened it. */
  boxRef: (box: HTMLTextAreaElement | null) => void;
  onClose: () => void;
  onSend: (answer: string) => void;
}) {
  const [text, setText] = useState("");
  const send = (event?: FormEvent) => {
    event?.preventDefault();
    if (text.trim()) onSend(text.trim());
  };
  return (
    <form
      autoComplete="off"
      onSubmit={send}
      className="flex min-h-11 items-end gap-1.5 rounded-[10px] py-1 pr-1 pl-3 shadow-[inset_0_0_0_1px_var(--color-hair-2)] field-raise"
    >
      <textarea
        ref={boxRef}
        rows={1}
        // Return sends: a held Return's repeats never send again (fresh-press-guard.ts).
        data-acts-on-return=""
        value={text}
        placeholder={needs}
        aria-label={needs}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Escape") onClose();
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing)
            send(event);
        }}
        className="min-w-0 flex-1 resize-none self-center bg-transparent py-1.5 text-body outline-none [field-sizing:content] placeholder:text-ink-3"
      />
      <Button
        type="submit"
        variant={text.trim() ? "primary" : "quiet"}
        size="icon"
        disabled={busy || !text.trim()}
        aria-label="Send it to Atlas"
        title="Send it to Atlas"
      >
        <Icon name="up" />
      </Button>
    </form>
  );
}

/** Puts the write-up Atlas wrote before its rewrite back, and reads the record again; `failed`
 * says why not. */
export const putBackWriteUp = (
  sources: AtlasSources,
  recordId: string,
  onChanged: () => void,
  failed: string,
) =>
  sources.undoRewrite(recordId).then(
    () => {
      toast("The earlier write-up is back.");
      onChanged();
    },
    () => toast(failed),
  );

/** A write-up Atlas rewrote from the corrected transcript, and the way back to the earlier one. */
function PutBack({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const sources = useSources();
  const [busy, setBusy] = useState(false);
  const putBack = () => {
    setBusy(true);
    void putBackWriteUp(
      sources,
      recordId,
      onChanged,
      "Atlas couldn't put it back just now. Try again.",
    ).finally(() => setBusy(false));
  };
  return (
    <div className={BOX}>
      <p className="m-0 text-row leading-[1.55]">
        Atlas rewrote this from the corrected transcript.
      </p>
      <div className="flex">
        <Button size="sm" disabled={busy} onClick={putBack}>
          <Icon name="undo" size="xs" />
          Put the earlier write-up back
        </Button>
      </div>
    </div>
  );
}

/** How was this write-up? Pressing the same verdict again takes it back. */
function Verdict({
  record,
  onVerdict,
}: {
  record: MeetingRecord;
  onVerdict: (v: "up" | "down" | null) => void;
}) {
  const sources = useSources();
  const [shown, setShown] = useState(record.verdict ?? null);
  const rate = (verdict: "up" | "down") => {
    const was = shown;
    const next = was === verdict ? null : verdict;
    setShown(next);
    onVerdict(next);
    sources.rateWriteUp(record.id, next).catch(() => {
      setShown(was);
      toast("Atlas couldn't keep that just now. Try again.");
    });
  };
  return (
    <div className="mt-2 flex items-center gap-1">
      <span className="mr-1 text-meta text-ink-3">How was this write-up?</span>
      {(
        [
          ["up", "thup", "Good"],
          ["down", "thdn", "Not good"],
        ] as const
      ).map(([verdict, icon, label]) => (
        <Button
          key={verdict}
          variant="faint"
          size="icon-sm"
          aria-label={label}
          title={label}
          aria-pressed={shown === verdict}
          onClick={() => rate(verdict)}
        >
          <Icon name={icon} size="s" />
        </Button>
      ))}
    </div>
  );
}
