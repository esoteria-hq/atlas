// A meeting's invite details and Brief tab: what the invite says, then the brief Atlas wrote.
import { Fragment, useEffect, useId, useState } from "react";
import { clockAt } from "../../../shared/clock-words";
import { type SourceRecord, useDocument, useMarkRead } from "../../api/documents";
import { useModelOff } from "../../api/health";
import type { MeetingView } from "../../api/meeting";
import { TryAgain } from "./TryAgain";
import { useRecordingActionsApi } from "../../api/live-meetings";
import { Icon } from "../../components/icon";
import { SectionLabel, Skeleton } from "../../components/page";
import { toast } from "../../components/toast";
import { Button } from "../../components/ui/button";
import { cn } from "../../lib/utils";
import { shortWebUrl, splitBubbleLinks } from "../../lib/web-links";
import { useNavigator } from "../../store/nav";
import { useShownReach } from "../../store/reach";
import { trailIdOfFile } from "../shell/links";
import { andList, firstNameOf } from "../rolodex";
import { countOf, type DocRow, guestsOf, lineOf, ONE_BY_ONE, startOf, type Who } from "../calendar";
import { SectionWords, Sources } from "../documents";
import { Facts } from "../person";

function threadsWith(who: readonly Who[]): string {
  const guests = guestsOf(who);
  if (countOf(guests) > ONE_BY_ONE) {
    const { named, others } = lineOf(guests);
    return `${named.map(firstNameOf).join(", ")} and ${others} others`;
  }
  const firsts = who.filter((w) => !w.you).map((w) => firstNameOf(w.name));
  return firsts.length ? andList(firsts) : "them";
}

function InviteWords({ text }: { text: string }) {
  return (
    <>
      {splitBubbleLinks(text).map((part, index) =>
        part.kind === "link" ? (
          <a
            key={index}
            href={part.href}
            title={part.href}
            target="_blank"
            rel="noreferrer"
            className="text-ink underline decoration-hair underline-offset-[3px] hover:decoration-ink"
          >
            {shortWebUrl(part.href)}
          </a>
        ) : (
          <Fragment key={index}>{part.text}</Fragment>
        ),
      )}
    </>
  );
}

export function OnTheInvite({ view }: { view: MeetingView }) {
  const id = useId();
  if (!view.location && !view.agenda) return null;
  return (
    <section aria-labelledby={id} className="flex min-w-0 flex-col gap-2.5">
      <SectionLabel id={id}>On the invite</SectionLabel>
      {view.location && (
        <Facts facts={[{ term: "Where", value: <InviteWords text={view.location} /> }]} />
      )}
      {view.agenda && (
        <blockquote className="m-0 border-l-2 border-hair pl-3 text-meta leading-[1.55] whitespace-pre-line [overflow-wrap:anywhere] text-ink-2">
          <InviteWords text={view.agenda} />
        </blockquote>
      )}
    </section>
  );
}

export function BriefTab({
  view,
  row,
  who,
  onChanged,
}: {
  view: MeetingView;
  row: DocRow;
  who: readonly Who[];
  onChanged: () => void;
}) {
  const names = threadsWith(who);
  const id = view.meeting.brief.documentId;
  if (row.state === "ready" && id) {
    return <BriefDocument id={id} meetingId={view.meeting.id} />;
  }
  if (row.why === "briefFailed")
    return (
      <>
        <p className="m-0 text-ink-3">Atlas couldn't write this brief.</p>
        <TryBriefAgain meetingId={view.meeting.id} onChanged={onChanged} />
      </>
    );
  const said =
    row.state === "ready"
      ? "Reading the brief."
      : row.state === "drafting"
        ? `Atlas is writing it, from your threads with ${names}.`
        : row.why === "notWritten"
          ? `Atlas didn't write a brief for it before ${clockAt(startOf(view.meeting))}.`
          : `Atlas writes it before the call, from your threads with ${names}.`;
  return (
    <div className="flex flex-wrap items-center gap-x-4 gap-y-3 rounded-paper-2 px-4 py-4 shadow-(--shadow-line)">
      <span
        aria-hidden="true"
        className="grid size-9 flex-none place-items-center rounded-paper bg-paper-3 text-ink-2"
      >
        <Icon name="doc" size="m" />
      </span>
      <p
        className={cn(
          "m-0 min-w-[220px] flex-1 text-body",
          row.state === "drafting" ? "text-work" : "text-ink-2",
        )}
      >
        {said}
      </p>
      {(row.why === "beforeCall" || row.why === "notWritten") && (
        <WriteBriefNow meetingId={view.meeting.id} onChanged={onChanged} />
      )}
    </div>
  );
}

function WriteBriefNow({ meetingId, onChanged }: { meetingId: string; onChanged: () => void }) {
  const { retryBrief } = useRecordingActionsApi();
  const offline = useShownReach() === "offline";
  const modelOff = useModelOff();
  const [busy, setBusy] = useState(false);
  if (!retryBrief || offline || modelOff) return null;
  return (
    <Button
      keepWidth
      variant="quiet"
      size="sm"
      className="self-start"
      disabled={busy}
      aria-busy={busy || undefined}
      onClick={() => {
        setBusy(true);
        void retryBrief(meetingId)
          .then(onChanged, () => toast("Atlas couldn't start this brief right now."))
          .finally(() => setBusy(false));
      }}
    >
      {busy ? "Starting brief…" : "Write brief now"}
    </Button>
  );
}

function TryBriefAgain({ meetingId, onChanged }: { meetingId: string; onChanged: () => void }) {
  const { retryBrief } = useRecordingActionsApi();
  return (
    <TryAgain
      retry={retryBrief ? () => retryBrief(meetingId) : null}
      failed="Atlas couldn't start the brief again yet."
      onChanged={onChanged}
      className="self-start"
    />
  );
}

export function BriefDocument({ id, meetingId }: { id: string; meetingId: string }) {
  const read = useDocument(id);
  const navigator = useNavigator();
  const mark = useMarkRead();
  useEffect(() => {
    if (read.data && !read.data.document.readAt && !mark.isPending && !mark.isError)
      mark.mutate(id);
  }, [id, read.data, mark]);
  if (read.isPending) return <Skeleton />;
  if (!read.data) return <p className="m-0 text-ink-3">Atlas can't open this brief right now.</p>;
  const { document: doc, sections } = read.data;
  const here = (record: SourceRecord) =>
    !!record.open &&
    "link" in record.open &&
    record.open.link.to === "meeting" &&
    record.open.link.id === meetingId;
  const records = (doc.sources?.records ?? []).filter((record) => !here(record));
  return (
    <>
      <div data-content="" className="contents">
        {sections.map((section) => (
          <SectionWords
            key={section.key}
            section={section}
            onOpenFile={(file) => navigator.go("trail", { id: trailIdOfFile(file.id) })}
          />
        ))}
      </div>
      {records.length > 0 && <Sources records={records} />}
    </>
  );
}
