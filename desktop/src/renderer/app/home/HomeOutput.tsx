// Home's Today: everything Atlas finished for the user today that needs nothing from them.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useState } from "react";
import { type DocSummary, useDocuments } from "../../api/documents";
import { useDocumentsApi } from "../../api/engine-documents";
import { isUrgentAlert, resultsOf, useExecutionCards } from "../../api/executions";
import { useHomeResults, useResultsShown, useTodayRecords } from "../../api/home-results";
import { needCounts, useNeeds } from "../../api/needs";
import { useTeammates } from "../../api/teammates";
import type { TrailEntry } from "../../api/trail";
import { useNavigator } from "../../store/nav";
import { $target, dropRow, pickRow } from "../../store/voice";
import { findingRead, foundToday, readFinding } from "../../store/found-today";
import { useSyncState } from "../../store/sync-state";
import type { SyncState } from "../../api/sync";
import type {
  ExecutionCard,
  PrimaryDeliveryLink,
  SeenCard,
  TeammateView,
} from "../../../contract/generated";
import { useDiscoveryVisibility } from "../../api/first-discovery";
import { aboutWords } from "../../components/card-frame";
import type { IconName } from "../../components/icon";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, Skeleton } from "../../components/page";
import { clockIn, daysFrom } from "../../lib/time";
import { useRepZone, useTimeZone } from "../../api/settings";
import { useNow } from "../../lib/use-now";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { $comingBackTo } from "../shell/keep-place";
import { useShorterThan } from "../../lib/use-window-height";
import { ResultCard } from "../cards/ResultCard";
import { ReasonPlace } from "../cards/DismissReasons";
import { $whyDismissed, leavingFinding } from "../../store/dismiss-reasons";
import { HomeMore, HomeRow, HomeRows, HomeSection, newName, ROW_TIME } from "./home-parts";
import { HomeResult, ownWordsMarked } from "./HomeResult";
import { homeByWords } from "./result-words";
import { docIcon, headingOf, kindName, titleLook, topLine, unreadName } from "../documents";
import { CategoryTag, WorkCategoryTag } from "../approvals";
import { TeammateAvatar } from "../teammates/TeammateAvatar";
import { iconOf, isNoCardResult } from "../trail";

type OutputLine =
  | { kind: "wrote"; at: number; doc: DocSummary }
  | { kind: "found"; at: number; work: ExecutionCard }
  | { kind: "did"; at: number; record: TrailEntry };

const keyOf = (line: OutputLine) =>
  line.kind === "wrote"
    ? `wrote:${line.doc.id}`
    : line.kind === "found"
      ? `found:${line.work.id}`
      : `did:${line.record.id}`;

const NONE: readonly string[] = [];

function isPrimaryDeliveryRead(
  delivery: PrimaryDeliveryLink | null | undefined,
  sync: SyncState,
  fallbackAtSec?: number,
): boolean {
  if (!delivery) return false;
  const cursor = sync.seen_cursors[delivery.session_id];
  if (cursor === undefined) return false;
  const deliveredAt = delivery.delivered_at ?? fallbackAtSec;
  return deliveredAt !== undefined && Number.isFinite(deliveredAt) && cursor >= deliveredAt;
}

function isDocRead(doc: DocSummary, sync: SyncState): boolean {
  if (doc.readAt !== null) return true;
  return isPrimaryDeliveryRead(doc.attachment?.primaryDelivery, sync, Date.parse(doc.at) / 1000);
}

/** How Today's output stands; "empty" only once every read has answered with nothing today. */
export const $homeOutput = atom<"reading" | "failed" | "empty" | "some">("reading");
const SINCE_LAST = 5;

export function HomeOutput() {
  const navigator = useNavigator();
  const documents = useDocuments();
  const documentsApi = useDocumentsApi();
  const { data: teammates = [] } = useTeammates({ includeHidden: true });
  const primaryTeammate = teammates.find((member) => member.is_primary) ?? null;
  const syncState = useSyncState();
  const now = useNow(60_000);
  const timeZone = useTimeZone();
  const zone = timeZone.data?.name;
  const today = (at: number) => daysFrom(at, now, zone) === 0;
  const cards = useExecutionCards();
  const unseen = useHomeResults();
  const todays = useTodayRecords();
  const needs = useNeeds();
  const holding = !needs.bothListsRead || needCounts(needs.items).stops > 0;
  const low = useShorterThan(760);
  const lowest = useShorterThan(640);
  const leaving = leavingFinding(useStore($whyDismissed));
  const findings = (
    cards.data && !timeZone.isPending
      ? foundToday(cards.data.cards, resultsOf(cards.data.cards), zone, new Date(now), leaving)
      : []
  ).filter((work) => !work.status_card && !isUrgentAlert(work) && today(work.scheduled_at * 1000));
  const asking = findings.some((work) => work.id === leaving?.id) ? 1 : 0;
  const [opened, setOpened] = useState<string | null>(null);
  useEffect(() => (opened ? () => dropRow(opened) : undefined), [opened]);
  const [reading, setReading] = useState<TrailEntry | null>(null);
  const noCard = (unseen.data ?? []).filter(
    (record) => isNoCardResult(record) && record.display?.link?.to !== "session" && !!record.at,
  );
  const isToday = (record: TrailEntry) => !!record.at && today(Date.parse(record.at));
  const keepReading = (records: TrailEntry[]) =>
    reading && opened === `did:${reading.id}` && !records.some((r) => r.id === reading.id)
      ? [...records, reading]
      : records;
  const unseenIds = new Set(noCard.map((record) => record.id));
  const listed = [
    ...noCard.filter(isToday),
    ...(todays.data ?? []).filter(
      (record) =>
        !unseenIds.has(record.id) &&
        !!record.flags?.wentWithoutCard &&
        record.display?.link?.to !== "session" &&
        isToday(record),
    ),
  ];
  const results = keepReading(listed).filter(isToday);
  const carded = new Set(findings.map((work) => work.id));
  const [all, setAll] = useState(false);
  const wrote = (documents.data?.documents ?? []).filter(
    (doc) =>
      doc.kind !== "document" &&
      today(Date.parse(doc.at)) &&
      !(doc.origin?.taskId && carded.has(doc.origin.taskId)),
  );
  const brief = wrote.find((doc) => doc.kind === "morning" && !isDocRead(doc, syncState));
  const lines: OutputLine[] = [
    ...findings.map((work) => ({ kind: "found" as const, at: work.scheduled_at * 1000, work })),
    ...wrote
      .filter((doc) => doc !== brief)
      .map((doc) => ({ kind: "wrote" as const, at: Date.parse(doc.at), doc })),
    ...results.map((record) => ({
      kind: "did" as const,
      at: record.at ? Date.parse(record.at) : 0,
      record,
    })),
  ].sort((a, b) => b.at - a.at);
  const earlier: OutputLine[] =
    lines.length === 0 && !brief
      ? keepReading(noCard.filter((record) => !isToday(record)))
          .map((record) => ({
            kind: "did" as const,
            at: record.at ? Date.parse(record.at) : 0,
            record,
          }))
          .sort((a, b) => b.at - a.at)
      : [];
  const returning = earlier.length > 0;
  const shown = holding ? (lowest ? (brief ? 0 : 1) : brief ? 1 : low ? 2 : 3) : 6;
  const backTo = useStore($comingBackTo);
  if (!all && !returning && backTo && lines.slice(shown).some((line) => keyOf(line) === backTo))
    setAll(true);
  const rows = returning ? earlier.slice(0, SINCE_LAST) : all ? lines : lines.slice(0, shown);
  const settled =
    needs.bothListsRead &&
    [documents, cards, unseen, todays].every((read) => !read.isPending && !read.isFetching);
  useResultsShown(
    settled ? rows.flatMap((line) => (line.kind === "did" ? [line.record.id] : [])) : NONE,
  );
  const count = returning ? earlier.length : lines.length + (brief ? 1 : 0);
  const reads = [documents, cards, unseen, todays];
  const outOfDate = useOutOfDate(reads);
  const loading = count === 0 && reads.some((read) => read.isPending);
  const failed = count === 0 && !loading && reads.some((read) => read.isError);
  const stands = count > 0 ? "some" : loading ? "reading" : failed ? "failed" : "empty";
  useEffect(() => {
    $homeOutput.set(stands);
  }, [stands]);
  if (loading)
    return (
      <HomeSection label="Updates">
        <Skeleton rows={3} />
      </HomeSection>
    );
  if (failed)
    return (
      <ReadFailed
        what="today's work"
        busy={reads.some((read) => read.isFetching)}
        onRetry={() => {
          for (const read of reads) void read.refetch();
        }}
      />
    );
  if (count === 0) return null;
  const openPrimary = (delivery: PrimaryDeliveryLink) => {
    navigator.go("session", {
      id: delivery.session_id,
      message: `s${delivery.message_id}`,
    });
  };
  const openDoc = (doc: DocSummary) => {
    const delivery = doc.attachment?.primaryDelivery;
    if (delivery) {
      if (doc.readAt === null) void documentsApi.markDocumentRead(doc.id).catch(() => undefined);
      openPrimary(delivery);
      return;
    }
    navigator.go("documents", { id: doc.id });
  };
  const toggle = (key: string) => () => {
    if (opened !== key) {
      pickRow(key);
      if (key.startsWith("found:")) readFinding(key.slice("found:".length), zone);
      bringOpenedIntoView(() =>
        document.querySelector<HTMLElement>(`main [data-card="${CSS.escape(key)}"]`),
      );
    }
    setOpened(opened === key ? null : key);
  };
  return (
    <HomeSection
      label={returning ? "Since you were last here" : "Updates"}
      count={count - asking || undefined}
      links={
        (documents.data?.documents.length ?? 0) > 0
          ? [{ label: "Documents", go: () => navigator.go("documents") }]
          : []
      }
      more={{ label: "All", go: () => navigator.go("trail") }}
    >
      {(brief || rows.length > 0) && (
        <HomeRows>
          {brief && (
            <BriefRow brief={brief} primary={primaryTeammate} onRead={() => openDoc(brief)} />
          )}
          {rows.map((line) => {
            const key = keyOf(line);
            switch (line.kind) {
              case "found":
                return (
                  <Finding
                    key={key}
                    rowKey={key}
                    work={line.work}
                    primary={primaryTeammate}
                    open={opened === key}
                    onToggle={toggle(key)}
                    onJumpPrimary={openPrimary}
                  />
                );
              case "wrote":
                return (
                  <Wrote
                    key={key}
                    doc={line.doc}
                    primary={primaryTeammate}
                    onOpen={() => openDoc(line.doc)}
                  />
                );
              case "did":
                return (
                  <Did
                    key={key}
                    rowKey={key}
                    record={line.record}
                    open={opened === key}
                    onToggle={() => {
                      setReading(line.record);
                      toggle(key)();
                    }}
                  />
                );
              default: {
                const _exhaustive: never = line;
                return _exhaustive;
              }
            }
          })}
          {rows.length < lines.length && (
            <HomeMore
              words={`${lines.length - rows.length} more today`}
              onOpen={() => setAll(true)}
            />
          )}
        </HomeRows>
      )}
      {outOfDate && <OutOfDateNote />}
    </HomeSection>
  );
}

function RowTime({ at, shown = false }: { at: string; shown?: boolean }) {
  return <span className={shown ? "opacity-100" : ROW_TIME}>{at}</span>;
}

function briefKindLabel(doc: Pick<DocSummary, "kind" | "meeting">): string | null {
  if (doc.kind === "morning") return "Morning brief";
  if (doc.kind === "pre") return doc.meeting?.notAMeeting ? null : "Pre-meeting brief";
  if (doc.kind === "post") return "Post-meeting brief";
  return null;
}

function docEnd(doc: DocSummary, at: string, pinned = false) {
  const badge = briefKindLabel(doc);
  if (!badge) return <RowTime at={at} />;
  return (
    <span className="grid items-center justify-items-end">
      <span
        className={`col-start-1 row-start-1 rounded-full px-2 py-0.5 text-faint font-medium whitespace-nowrap text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)] transition-opacity group-hover:opacity-0 group-focus-visible:opacity-0 ${
          pinned ? "bg-paper" : "bg-paper-2"
        }`}
      >
        {badge}
      </span>
      <span className="col-start-1 row-start-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
        {at}
      </span>
    </span>
  );
}

function Wrote({
  doc,
  primary,
  onOpen,
}: {
  doc: DocSummary;
  primary: TeammateView | null;
  onOpen: () => void;
}) {
  const syncState = useSyncState();
  const read = isDocRead(doc, syncState);
  const at = clockIn(new Date(doc.at), useRepZone());
  const inPrimary = Boolean(doc.attachment?.primaryDelivery);
  return (
    <HomeRow
      {...(inPrimary
        ? {
            lead: <TeammateAvatar color={primary?.avatar_color} size="xs" />,
          }
        : { icon: docIcon(doc) })}
      title={<span className={read ? titleLook(read) : undefined}>{headingOf(doc)}</span>}
      line={doc.line || undefined}
      end={docEnd(doc, at)}
      label={unreadName(headingOf(doc), !read)}
      description={[
        inPrimary ? (primary?.name ?? "Atlas") : "Wrote",
        doc.line ? kindName(doc) : null,
        doc.line || topLine(doc),
        at,
      ]
        .filter(Boolean)
        .join(", ")}
      onOpen={onOpen}
      listKey={`wrote:${doc.id}`}
    />
  );
}

function resultSeen(record: TrailEntry): readonly SeenCard[] {
  const id = record.id.startsWith(CARD_RECORD) ? record.id.slice(CARD_RECORD.length) : "";
  return id ? [{ card_id: id, card: "approval" }] : [];
}

const CARD_RECORD = "card:";

function Did({
  rowKey,
  record,
  open,
  onToggle,
}: {
  rowKey: string;
  record: TrailEntry;
  open: boolean;
  onToggle: () => void;
}) {
  const lit = useStore($target) === rowKey;
  const zone = useRepZone();
  const at = record.at ? clockIn(new Date(record.at), zone) : null;
  return (
    <HomeRow
      icon={iconOf(record)}
      title={
        record.flags?.unseen ? (
          record.text
        ) : (
          <span className="font-normal text-ink-2">{record.text}</span>
        )
      }
      line={ownWordsMarked(homeByWords(record.attribution?.by)) || undefined}
      end={
        <>
          {at && <RowTime at={at} shown={open} />}
          <CategoryTag
            figureOnly={!open}
            {...(record.value?.financial !== undefined
              ? { financial: record.value.financial }
              : {})}
            {...(typeof record.value?.worth === "object" ? { worth: record.value.worth } : {})}
          />
        </>
      }
      label={newName(record.text, !!record.flags?.unseen)}
      expanded={open}
      description={["Did", homeByWords(record.attribution?.by), at].filter(Boolean).join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={resultSeen(record)}
      body={
        open && (
          <div className="animate-open px-4 pt-1 pb-3.5 motion-reduce:animate-none">
            <HomeResult record={record} bare />
          </div>
        )
      }
    />
  );
}

function BriefRow({
  brief,
  primary,
  onRead,
}: {
  brief: DocSummary;
  primary: TeammateView | null;
  onRead: () => void;
}) {
  const at = clockIn(new Date(brief.at), useRepZone());
  const inPrimary = Boolean(brief.attachment?.primaryDelivery);
  return (
    <HomeRow
      {...(inPrimary
        ? {
            lead: <TeammateAvatar color={primary?.avatar_color} size="xs" />,
          }
        : { icon: docIcon(brief) })}
      unread
      title={headingOf(brief)}
      line={brief.line || undefined}
      end={docEnd(brief, at, true)}
      label={unreadName(headingOf(brief), true)}
      description={[inPrimary ? (primary?.name ?? "Atlas") : null, kindName(brief), brief.line, at]
        .filter(Boolean)
        .join(", ")}
      onOpen={onRead}
      listKey={`wrote:${brief.id}`}
    />
  );
}

function primarySummaryLine(communication: string | null | undefined): string | undefined {
  if (!communication) return undefined;
  const collapsed = communication.replace(/\s+/g, " ").trim();
  if (!collapsed) return undefined;
  return collapsed.length > 140 ? `${collapsed.slice(0, 139).trimEnd()}…` : collapsed;
}

function primaryBadgeEnd(name: string, at: string) {
  return (
    <span className="grid items-center justify-items-end">
      <span className="col-start-1 row-start-1 rounded-full bg-paper-2 px-2 py-0.5 text-faint font-medium whitespace-nowrap text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair)] transition-opacity group-hover:opacity-0 group-focus-visible:opacity-0">
        {name}
      </span>
      <span className="col-start-1 row-start-1 opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100">
        {at}
      </span>
    </span>
  );
}

function findingIcon(work: ExecutionCard): IconName {
  const source = (aboutWords(work) ?? "").toLowerCase();
  if (source.includes("mail") || source.includes("gmail") || source.includes("outlook"))
    return "mail";
  if (source.includes("slack") || source.includes("message")) return "chat";
  if (source.includes("calendar")) return "cal";
  if (work.origin.kind === "routine") return "repeat";
  return "doc";
}

function Finding({
  rowKey,
  work,
  primary,
  open,
  onToggle,
  onJumpPrimary,
}: {
  rowKey: string;
  work: ExecutionCard;
  primary: TeammateView | null;
  open: boolean;
  onToggle: () => void;
  onJumpPrimary: (delivery: PrimaryDeliveryLink) => void;
}) {
  const seen = useDiscoveryVisibility<HTMLSpanElement>(work.id);
  const lit = useStore($target) === rowKey;
  const zone = useRepZone();
  const syncState = useSyncState();
  const delivery = work.primary_delivery ?? null;
  const read =
    (findingRead(work.id, zone) || isPrimaryDeliveryRead(delivery, syncState, work.scheduled_at)) &&
    (delivery !== null || !open);
  const at = clockIn(work.scheduled_at * 1000, zone);
  const primaryName = primary?.name ?? "Atlas";
  if (delivery !== null) {
    const summary = primarySummaryLine(work.communication) ?? aboutWords(work) ?? undefined;
    return (
      <HomeRow
        lead={<TeammateAvatar color={primary?.avatar_color} size="xs" />}
        title={
          <span ref={seen} className={read ? "font-normal text-ink-2" : undefined}>
            {work.title}
          </span>
        }
        line={summary}
        end={
          <>
            {primaryBadgeEnd(primaryName, at)}
            <WorkCategoryTag work={work} figureOnly />
          </>
        }
        label={newName(work.title, !read)}
        description={[primaryName, aboutWords(work), at].filter(Boolean).join(", ")}
        onOpen={() => {
          readFinding(work.id, zone);
          onJumpPrimary(delivery);
        }}
        listKey={rowKey}
        card={rowKey}
        lit={lit}
        seen={[{ card_id: work.id, card: "atlas" }]}
      />
    );
  }
  return (
    <HomeRow
      icon={findingIcon(work)}
      title={
        <span ref={seen} className={read ? "font-normal text-ink-2" : undefined}>
          {work.title}
        </span>
      }
      end={
        <>
          <RowTime at={at} shown={open} />
          <WorkCategoryTag work={work} figureOnly={!open} />
        </>
      }
      label={newName(work.title, !read)}
      expanded={open}
      description={["Found", aboutWords(work), at].filter(Boolean).join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={[{ card_id: work.id, card: "atlas" }]}
      body={
        open && (
          <div className="animate-open px-4 pt-1 pb-3.5 motion-reduce:animate-none">
            <ReasonPlace place={{ list: "found", work }}>
              <ResultCard work={work} bare />
            </ReasonPlace>
          </div>
        )
      }
    />
  );
}
