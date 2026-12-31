// A meeting's Write-up tab: the summary, what was decided, and the next steps.
import { useStore } from "@nanostores/react";
import { useQuery } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, use, useState } from "react";
import { useEngine } from "../../api/engine-context";
import { useExecutionCards } from "../../api/executions";
import type { Commitment, MeetingRecord, WriteUpVisual } from "../../api/meeting";
import { useMeetingsApi } from "../../api/live-meetings";
import type { MeetingsApi } from "../../api/meetings";
import { Face } from "../../components/face";
import { Icon } from "../../components/icon";
import { Markdown } from "../../components/markdown";
import { toast } from "../../components/toast";
import { ProposalCard } from "../../components/proposal-card";
import { ApprovalsContext, waitingParts } from "../../store/approvals";
import { useNavigator } from "../../store/nav";
import { press } from "../../store/voice";
import { Button } from "../../components/ui/button";
import { Chip } from "../../components/ui/chip";
import { Segmented } from "../../components/ui/segmented";
import { weekdayDateOf } from "../../lib/time";
import { attempt } from "../../lib/attempt";
import { askInBackground, useBackground } from "../session";
import {
  captureCaveats,
  cardsFromMeeting,
  cardVerb,
  commitmentState,
  unbackedFold,
} from "./record-words";
import { firstNameOf, initials } from "../rolodex";
import { FocusForPress } from "../shell/keep-place";
import { actsOnReturn } from "../../components/fresh-press-guard";
import { turnOf } from "./quoted";
import { MeetingVisualCard, type VisualDensity } from "./MeetingVisualCard";
import { MeetingVisualModal } from "./MeetingVisualModal";
import { parseSummaryBlocks, type SummaryBlock } from "./meeting-visuals";

const LABEL = "m-0 mt-3 -mb-1 text-meta font-medium text-ink-3 first:mt-0";
const BOX =
  "flex flex-col gap-2 rounded-[14px] bg-paper-2 px-4 py-3.5 text-meta shadow-(--shadow-card)";
/** The engine's `NOTHING_NEEDED` (atlas/api/write_up_handlers.py), word for word. */
const NOTHING_NEEDED = "Go ahead.";

export function WriteUpTab({
  record,
  meeting,
  meetingId = "",
  writeUpId = null,
  retainedChat = false,
  onChanged,
  onVerdict,
  onQuote,
}: {
  record: MeetingRecord;
  meeting: string;
  meetingId?: string;
  writeUpId?: string | null;
  retainedChat?: boolean;
  onChanged: () => void;
  onVerdict: (verdict: "up" | "down" | null) => void;
  /** What was said for the part pointed at, while the transcript stands beside this. */
  onQuote?: ((quote: string | null) => void) | undefined;
}) {
  // Beside its transcript a promise's own words are there to see, and light as it is touched.
  const heard = onQuote && ((quote: string) => turnOf(record.turns, quote) !== null);
  const unbacked = unbackedFold(record);
  const nextSteps = record.yours.length + record.unconfirmed.length + record.theirs.length > 0;
  const visuals = record.visuals ?? [];
  const parsed = parseSummaryBlocks(record.summary, visuals);
  const [density, setDensity] = useState<VisualDensity>("inline");
  const [openVisual, setOpenVisual] = useState<number | null>(null);
  const openFor = (visual: WriteUpVisual) => {
    const idx = visuals.findIndex((item) => item.tag === visual.tag);
    setOpenVisual(Math.max(idx, 0));
  };
  return (
    <>
      {captureCaveats(record).map((caveat) => (
        <p key={caveat} className="m-0 text-ink-3">
          {caveat}
        </p>
      ))}
      {record.review?.rewritten && <PutBack recordId={record.id} onChanged={onChanged} />}
      {visuals.length > 0 ? (
        <>
          <div className="mt-3 -mb-1 flex flex-wrap items-center justify-between gap-2 first:mt-0">
            <h2 className="m-0 text-meta font-medium text-ink-3">Summary</h2>
            <div className="flex flex-wrap items-center gap-2">
              <Segmented<VisualDensity>
                label="Visual display"
                size="sm"
                value={density}
                options={[
                  { value: "inline", label: "Inline" },
                  { value: "compact", label: "Compact" },
                ]}
                onChange={setDensity}
              />
              <Button variant="quiet" size="sm" onClick={() => setOpenVisual(0)}>
                <Icon name="camera" size="xs" />
                Visuals · {visuals.length}
              </Button>
            </div>
          </div>
          <SummaryWithVisuals
            recordingId={record.id}
            blocks={parsed.blocks}
            density={density}
            onOpen={openFor}
          />
          {parsed.unreferenced.length > 0 && (
            <section aria-label="Visuals" className="flex flex-col gap-2">
              <h2 className={LABEL}>Visuals · {parsed.unreferenced.length}</h2>
              <div
                className={density === "compact" ? "flex flex-wrap gap-2" : "flex flex-col gap-3"}
              >
                {parsed.unreferenced.map((visual) => (
                  <MeetingVisualCard
                    key={visual.tag}
                    recordingId={record.id}
                    visual={visual}
                    density={density}
                    onOpen={() => openFor(visual)}
                  />
                ))}
              </div>
            </section>
          )}
        </>
      ) : (
        <>
          <h2 className={LABEL}>Summary</h2>
          <Markdown
            text={
              parsed.hasVisualTags
                ? parsed.blocks.map((block) => block.text).join("\n\n")
                : record.summary
            }
          />
        </>
      )}
      {record.decisions.length > 0 && (
        <>
          <h2 className={LABEL}>Decisions</h2>
          {record.decisions.map((decision) => (
            <Markdown key={decision} text={decision} />
          ))}
        </>
      )}
      {record.risks.length > 0 && <h2 className={LABEL}>Risks</h2>}
      {record.risks.map((risk) => (
        <SaidAs
          key={risk.text}
          quote={risk.quote}
          onQuote={onQuote}
          className="flex flex-col gap-0.5"
        >
          <Markdown text={risk.text} />
          <span className="text-meta text-ink-3">
            {risk.basis === "said" && risk.quote
              ? `“${risk.quote}”`
              : "Atlas's reading of the call"}
          </span>
        </SaidAs>
      ))}
      {nextSteps && <h2 className={LABEL}>Next steps</h2>}
      <Commitments
        record={record}
        meeting={meeting}
        onChanged={onChanged}
        onQuote={onQuote}
        heard={heard}
      />
      {record.unconfirmed.map((c) => (
        <SaidAs key={c.task} quote={c.quote} onQuote={onQuote} className={BOX}>
          <p className="m-0 text-row leading-[1.55]">{c.task}</p>
          {c.quote && <span className="text-ink-3">“{c.quote}”</span>}
          {c.condition && <span className="text-ink-3">{conditionSaid(c.condition)}</span>}
          {c.due && <span className="text-ink-3">{dueSaid(c.due)}</span>}
          <span className="text-ink-3">Atlas couldn't confirm who owes this.</span>
        </SaidAs>
      ))}
      {record.theirs.map((c) => (
        <SaidAs key={`${c.who}:${c.task}`} quote={c.quote} onQuote={onQuote} className={BOX}>
          <p className="m-0 flex items-center gap-2 text-faint text-ink-3">
            <Face name={c.who} initials={initials(c.who)} size="s" />
            <span>
              <span className="font-medium text-ink-2">{firstNameOf(c.who)}'s promise</span>
              {c.due && <> · {dueSaid(c.due)}</>}
            </span>
          </p>
          {c.quote && (
            <p data-content="" className="m-0 text-faint text-ink-2">
              “{c.quote}”
            </p>
          )}
          <p className="m-0 text-row leading-[1.45] font-medium">{c.task}</p>
          {c.condition && <span className="text-ink-2">{conditionSaid(c.condition)}</span>}
        </SaidAs>
      ))}
      <ReadyFromCall
        meetingId={meetingId}
        title={meeting}
        recordId={record.id}
        writeUpId={writeUpId}
        retainedChat={retainedChat}
      />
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
      <Verdict key={record.review?.verdict ?? "none"} record={record} onVerdict={onVerdict} />
      {openVisual !== null && visuals.length > 0 && (
        <MeetingVisualModal
          recordingId={record.id}
          visuals={visuals}
          index={openVisual}
          turns={record.turns}
          onIndexChange={setOpenVisual}
          onClose={() => setOpenVisual(null)}
        />
      )}
    </>
  );
}

/** A part of the write-up with the words behind it: pointed at, or reached by the keyboard, it
 * shows them in the transcript. */
function SaidAs({
  quote,
  onQuote,
  className,
  children,
}: {
  quote: string | null | undefined;
  onQuote: ((quote: string | null) => void) | undefined;
  className?: string;
  children: ReactNode;
}) {
  const hears = onQuote && quote;
  return (
    <div
      className={className}
      {...(hears
        ? {
            onPointerEnter: () => onQuote(quote),
            onPointerLeave: () => onQuote(null),
            onFocus: () => onQuote(quote),
            onBlur: () => onQuote(null),
          }
        : {})}
    >
      {children}
    </div>
  );
}

function SummaryWithVisuals({
  recordingId,
  blocks,
  density,
  onOpen,
}: {
  recordingId: string;
  blocks: readonly SummaryBlock[];
  density: VisualDensity;
  onOpen: (visual: WriteUpVisual) => void;
}) {
  return (
    <div className="flex flex-col gap-3">
      {blocks.map((block, index) => (
        <div key={index} className="flex flex-col gap-2">
          {block.text && <Markdown text={block.text} />}
          {block.visuals.length > 0 && (
            <div
              className={density === "compact" ? "flex flex-wrap gap-2" : "flex flex-col gap-2.5"}
            >
              {block.visuals.map((visual) => (
                <MeetingVisualCard
                  key={visual.tag}
                  recordingId={recordingId}
                  visual={visual}
                  density={density}
                  onOpen={() => onOpen(visual)}
                />
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function dueSaid(due: string): string {
  const ymd = /^(\d{4})-(\d{2})-(\d{2})$/.exec(due.trim());
  if (!ymd) return due;
  return `Due ${weekdayDateOf(new Date(Number(ymd[1]), Number(ymd[2]) - 1, Number(ymd[3])))}`;
}

const conditionSaid = (condition: string) => `Said with a condition: “${condition}”`;

function Commitments({
  record,
  meeting,
  onChanged,
  onQuote,
  heard,
}: {
  record: MeetingRecord;
  meeting: string;
  onChanged: () => void;
  onQuote: ((quote: string | null) => void) | undefined;
  heard: ((quote: string) => boolean) | undefined;
}) {
  const meetingsApi = useMeetingsApi();
  const background = useBackground();
  const [filed, setFiled] = useState<ReadonlySet<number>>(() => new Set());
  const [busy, setBusy] = useState<number | null>(null);
  const [telling, setTelling] = useState<number | null>(null);
  const [told] = useState(() => new FocusForPress());
  const tell = (index: number) => {
    told.press();
    setTelling(index);
  };
  const file = async (c: Commitment, answer: string) => {
    if (busy !== null) return;
    if (!meetingsApi.tellAtlas) {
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
    const told = await attempt(meetingsApi.tellAtlas(record.id, c.index, answer));
    if (!told.ok) toast("Atlas couldn't file it just now. Try again.");
    else if (told.value === "busy")
      toast("Atlas's task queue is full right now. Try again in a while.");
    else {
      setFiled((all) => new Set(all).add(c.index));
      setTelling(null);
      onChanged();
      background.sessions.refresh();
    }
    setBusy(null);
  };
  const actionable = record.yours.filter((c) => {
    const st = commitmentState(c, filed.has(c.index));
    return st === "ask" || st === "needs";
  });
  return record.yours.map((c) => {
    const state = commitmentState(c, filed.has(c.index));
    const waiting = state === "ask" || state === "needs";
    const id = `promise-${record.id}-${c.index}`;
    const meta = [
      c.who ? `To ${firstNameOf(c.who)}` : null,
      c.due ? dueSaid(c.due) : "from this call",
    ]
      .filter(Boolean)
      .join(" · ");
    return (
      <SaidAs key={`${c.index}:${c.task}`} quote={c.quote} onQuote={onQuote}>
        <ProposalCard
          id={id}
          icon={state === "done" ? "check" : "clock"}
          kind="Your promise"
          meta={meta}
          why={c.quote && !heard?.(c.quote) ? `“${c.quote}”` : undefined}
          title={c.task}
          waiting={waiting}
          aimOnShow={actionable[0]?.index === c.index}
          doing="Filing it with Atlas"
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
      </SaidAs>
    );
  });
}

/** Worded as the engine's `asked` words it (atlas/api/write_up_handlers.py). */
function askedOf(c: Commitment, meeting: string, answer: string): string {
  const ask = `Handle this promise from ${meeting} for me: ${c.task}.`;
  if (c.needs) return `${ask} You asked: "${c.needs}" My answer: ${answer}`;
  return answer.trim() === NOTHING_NEEDED ? ask : `${ask} ${answer}`;
}

function TellAtlas({
  needs,
  busy,
  boxRef,
  onClose,
  onSend,
}: {
  needs: string;
  busy: boolean;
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
        {...actsOnReturn}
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

export const putBackWriteUp = (
  meetingsApi: Pick<MeetingsApi, "undoRewrite">,
  recordId: string,
  onChanged: () => void,
  failed: string,
) =>
  meetingsApi.undoRewrite(recordId).then(
    () => {
      toast("The earlier write-up is back.");
      onChanged();
    },
    () => toast(failed),
  );

function PutBack({ recordId, onChanged }: { recordId: string; onChanged: () => void }) {
  const meetingsApi = useMeetingsApi();
  const [busy, setBusy] = useState(false);
  const putBack = () => {
    setBusy(true);
    void putBackWriteUp(
      meetingsApi,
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

function ReadyFromCall({
  meetingId,
  title,
  recordId,
  writeUpId,
  retainedChat,
}: {
  meetingId: string;
  title: string;
  recordId: string;
  writeUpId: string | null;
  retainedChat: boolean;
}) {
  const approvals = use(ApprovalsContext);
  if (!approvals) return null;
  return (
    <ReadyFromCallList
      approvals={approvals}
      meetingId={meetingId}
      title={title}
      recordId={recordId}
      writeUpId={writeUpId}
      retainedChat={retainedChat}
    />
  );
}

function ReadyFromCallList({
  approvals,
  meetingId,
  title,
  recordId,
  writeUpId,
  retainedChat,
}: {
  approvals: NonNullable<React.ContextType<typeof ApprovalsContext>>;
  meetingId: string;
  title: string;
  recordId: string;
  writeUpId: string | null;
  retainedChat: boolean;
}) {
  const navigator = useNavigator();
  const engine = useEngine();
  const state = useStore(approvals.$approvals);
  const works = useExecutionCards().data?.cards ?? [];
  const history = useQuery({
    queryKey: ["meeting-task", meetingId],
    queryFn: () => engine.request("meeting.history", { meeting_id: meetingId }),
    enabled: retainedChat && Boolean(meetingId),
  });
  const linked = cardsFromMeeting(waitingParts(state), works, {
    id: meetingId,
    title,
    recordId,
    writeUpId,
    sessionId: history.data?.session_id ?? null,
  });
  if (linked.length === 0) return null;
  const first = linked[0];
  return (
    <section aria-label="Ready from this call" className="flex flex-col gap-2">
      <h2 className={LABEL}>Ready from this call</h2>
      <ul className="m-0 flex list-none flex-col divide-y divide-hair-2 rounded-paper-2 bg-paper-2 p-0 shadow-(--shadow-card)">
        {linked.map(({ card }) => {
          const outcome = card.row_title || card.heading || card.summary;
          const verb = cardVerb(card, outcome);
          return (
            <li
              key={card.id}
              className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-2.5"
            >
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <p className="m-0 text-row leading-[1.45]">
                  <span className="text-ink-3">{verb} </span>
                  <span data-content="" className="font-medium text-ink">
                    {outcome}
                  </span>
                </p>
                {card.row_detail && (
                  <span data-content="" className="text-faint text-ink-3">
                    {card.row_detail}
                  </span>
                )}
              </div>
              {linked.length === 1 ? (
                <Button
                  variant="quiet"
                  size="sm"
                  className="flex-none"
                  onClick={() => navigator.go("approvals", { tab: card.id })}
                >
                  Review in Needs you
                </Button>
              ) : (
                <Button
                  variant="ghost"
                  size="sm"
                  className="flex-none"
                  aria-label={`Review ${outcome} in Needs you`}
                  onClick={() => navigator.go("approvals", { tab: card.id })}
                >
                  Review
                </Button>
              )}
            </li>
          );
        })}
      </ul>
      {linked.length > 1 && first && (
        <div className="flex">
          <Button
            variant="quiet"
            size="sm"
            onClick={() => navigator.go("approvals", { tab: first.card.id })}
          >
            Review all in Needs you
          </Button>
        </div>
      )}
    </section>
  );
}

function Verdict({
  record,
  onVerdict,
}: {
  record: MeetingRecord;
  onVerdict: (v: "up" | "down" | null) => void;
}) {
  const meetingsApi = useMeetingsApi();
  const [shown, setShown] = useState(record.review?.verdict ?? null);
  const rate = (verdict: "up" | "down") => {
    const was = shown;
    const next = was === verdict ? null : verdict;
    setShown(next);
    onVerdict(next);
    meetingsApi.rateWriteUp(record.id, next).catch(() => {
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
