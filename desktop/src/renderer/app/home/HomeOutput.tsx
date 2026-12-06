// Home's Today, once "Today's output" (.scratch/home-today-output/spec.md; first under
// the ask box): everything Atlas finished for the user today, since midnight on this computer's
// clock, that needs nothing from them, in one list, newest first; older ones are on What Atlas
// did and Documents. Nothing a chat made is here: chat is the reactive part, and its documents and
// the Results its requests let go stay in the chat, on Documents and on What Atlas did (the user,
// 2026-11-06); Home is Atlas's own work's and the user's routines'. Wrote: a document Atlas made
// today, read or unread, the unread ones in full ink, opening in Documents (the unread morning brief is the list's first
// row, raised, opening in Documents like the rest); one whose run is a Finding is that Finding
// instead. Found: a Finding, opening in place, the row growing into its body (no second card). Did: a Result, work that went with no card
// the user hasn't seen (`trail.list`'s `unseen_results`), saying what let it go and opening in
// place (`HomeResult`), where it stays while read though opening marked it seen; the Results drawn
// are told to the engine (`trail.shown`), which starts their money research, and their tags change
// when it finishes (`financial.changed` reads the Trail again, `useFinancial`). One thing is open
// at a time. Found and Did carry their Grow or Save figure, never an Answer tag (N2). A row's
// mark says its kind, so no kind word; its time shows under the pointer or the keyboard only.
// Six show (three while Home shows a holding-up card under this list, one under the unread brief), then how many more
// today. A returning user with nothing today (D-3) sees "Since you were last here" in its place:
// the Results they have not seen from earlier days, five at most, then All. Nothing to show: the
// section isn't drawn.
import { useStore } from "@nanostores/react";
import { atom } from "nanostores";
import { useEffect, useState } from "react";
import { type DocSummary, useDocuments } from "../../api/documents";
import { resultsOf, useExecutionCards } from "../../api/executions";
import { useHomeResults, useResultsShown, useTodayRecords } from "../../api/home-results";
import { needCounts, useNeeds } from "../../api/needs";
import type { TrailRecord } from "../../api/trail";
import { useNavigator } from "../../store/nav";
import { $target, dropRow, pickRow } from "../../store/voice";
import { findingRead, foundToday, readFinding } from "../../store/found-today";
import type { ExecutionCard, SeenCard } from "../../../contract/generated";
import { useDiscoveryVisibility } from "../../api/first-discovery";
import { aboutWords } from "../../components/card-frame";
import { OutOfDateNote, useOutOfDate } from "../../components/out-of-date";
import { ReadFailed, Skeleton } from "../../components/page";
import { clockOf, daysFrom, shortWhenOf } from "../../lib/time";
import { bringOpenedIntoView } from "../shell/open-in-view";
import { $comingBackTo } from "../shell/keep-place";
import { useNow } from "../../lib/use-now";
import { useShorterThan } from "../../lib/use-window-height";
import { ResultCard } from "../cards/ResultCard";
import { ReasonPlace } from "../cards/DismissReasons";
import { $whyDismissed, leavingFinding } from "../../store/dismiss-reasons";
import { HomeMore, HomeRow, HomeRows, HomeSection, newName, ROW_TIME } from "./home-parts";
import { HomeResult, ownWordsMarked } from "./HomeResult";
import { docIcon, headingOf, kindName, titleLook, topLine, unreadName } from "../documents";
import { CategoryTag, WorkCategoryTag } from "../approvals";
import { byWords, iconOf, isNoCardResult } from "../trail";

/** One line of the list: what Atlas wrote, found or did, and when (ms). */
type OutputLine =
  | { kind: "wrote"; at: number; doc: DocSummary }
  | { kind: "found"; at: number; work: ExecutionCard }
  | { kind: "did"; at: number; record: TrailRecord };

const keyOf = (line: OutputLine) =>
  line.kind === "wrote"
    ? `wrote:${line.doc.id}`
    : line.kind === "found"
      ? `found:${line.work.id}`
      : `did:${line.record.id}`;

const NONE: readonly string[] = [];

/** How Today's output stands, for the sentence under the greeting: "empty" once every read has
 * answered with nothing today, which Home says once, there (R29). */
export const $homeOutput = atom<"reading" | "failed" | "empty" | "some">("reading");
/** The most a returning user's first section shows before All. */
const SINCE_LAST = 5;

export function HomeOutput() {
  const navigator = useNavigator();
  const documents = useDocuments();
  const now = useNow(60_000);
  const today = (at: number) => daysFrom(at, now) === 0;
  const cards = useExecutionCards();
  const unseen = useHomeResults();
  // R104: today's Results seen or not, so the Today count is what Atlas produced today.
  const todays = useTodayRecords();
  // Home's holding-up card follows this list: while there is one, the list folds sooner so the
  // card stays on the first screen (three lines, or one under the open brief card); else six.
  // R21: until the needs are read, Home draws the folded count (it would rather fold and open
  // than draw six rows and then fold them away under a card), and tells the Trail nothing shown.
  const needs = useNeeds();
  const holding = !needs.loaded || needCounts(needs.items).stops > 0;
  const low = useShorterThan(760);
  // Under 640 px, one row (R85): the Stopping Atlas label and its cue reach the first screen.
  const lowest = useShorterThan(640);
  // A status card only says how Atlas's own work went ("23 Open items closed in the move", live
  // 2026-11-07): no Finding, so What Atlas did keeps it and Today's output never shows it.
  // R116: a Finding Home showed today stays for the rest of the day, read or not, counted as a read
  // document and a read Result are; the engine's read leaves it out once its working day ends.
  // The Finding just dismissed keeps its row while it asks why, counted nowhere.
  const leaving = leavingFinding(useStore($whyDismissed));
  const findings = (
    cards.data
      ? foundToday(cards.data.cards, resultsOf(cards.data.cards), new Date(now), leaving)
      : []
  ).filter((work) => !work.status_card && today(work.scheduled_at * 1000));
  const asking = findings.some((work) => work.id === leaving?.id) ? 1 : 0;
  const [opened, setOpened] = useState<string | null>(null);
  // A row closed, or Home left with it open, gives the light up, so the page rests (Rule A.5).
  useEffect(() => (opened ? () => dropRow(opened) : undefined), [opened]);
  // The Result open now, as it was drawn: opening it marks it seen, so Home's next read (a refocus,
  // another card settling) leaves it out, and it stays until the user closes it or leaves Home.
  const [reading, setReading] = useState<TrailRecord | null>(null);
  const noCard = (unseen.data ?? []).filter(
    (record) => isNoCardResult(record) && record.link?.to !== "session" && !!record.at,
  );
  const isToday = (record: TrailRecord) => !!record.at && today(Date.parse(record.at));
  const keepReading = (records: TrailRecord[]) =>
    reading && opened === `did:${reading.id}` && !records.some((r) => r.id === reading.id)
      ? [...records, reading]
      : records;
  const unseenIds = new Set(noCard.map((record) => record.id));
  const listed = [
    ...noCard.filter(isToday),
    ...(todays.data ?? []).filter(
      (record) =>
        !unseenIds.has(record.id) &&
        // Seen or not: went with no card (isNoCardResult asks for unseen too).
        !!record.wentWithoutCard &&
        record.link?.to !== "session" &&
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
      !(doc.taskId && carded.has(doc.taskId)),
  );
  const brief = wrote.find((doc) => doc.kind === "morning" && !doc.readAt);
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
  // A returning user (D-3, FIX-SPEC-R5 R32): with nothing today, what Atlas did that they have not
  // seen since they were last here leads instead, newest first, five at most, then All.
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
  // Under 760 px of window, two (R10), so the stopping row stays on the first screen; under 640,
  // one in all (R85): the unread brief if there is one, else the newest.
  const shown = holding ? (lowest ? (brief ? 0 : 1) : brief ? 1 : low ? 2 : 3) : 6;
  // Coming back to a row behind the fold (a document opened from it, then Escape): the fold opens
  // again, so the row is there to take focus back (Rule C.6).
  const backTo = useStore($comingBackTo);
  if (!all && !returning && backTo && lines.slice(shown).some((line) => keyOf(line) === backTo))
    setAll(true);
  const rows = returning ? earlier.slice(0, SINCE_LAST) : all ? lines : lines.slice(0, shown);
  // Until every list has answered afresh (not from the copy kept on this computer, which a reload
  // draws first), a Result can look like one of the rows shown that a newer document or Finding
  // then folds away; only the rows drawn once all are in are told.
  const settled =
    needs.loaded &&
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
  // R29: three rows at their height while nothing has answered; one line where the list would be
  // when a read failed; nothing here when it is empty (the sentence under the greeting says so).
  if (loading)
    return (
      <HomeSection label="Today">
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
  const open = (doc: DocSummary) => navigator.go("documents", { id: doc.id });
  // Opening a row takes the light as a card picked by a click does (R46); closing gives it up.
  const toggle = (key: string) => () => {
    if (opened !== key) {
      pickRow(key);
      if (key.startsWith("found:")) readFinding(key.slice("found:".length));
      // R20: a row opened low on the page comes into view whole; one that already fits leaves
      // the page where it is.
      // R96: after its last layout, with 12 px clear under its keys.
      bringOpenedIntoView(() =>
        document.querySelector<HTMLElement>(`main [data-card="${CSS.escape(key)}"]`),
      );
    }
    setOpened(opened === key ? null : key);
  };
  return (
    <HomeSection
      label={returning ? "Since you were last here" : "Today"}
      // Over nothing but a dismissed Finding's reasons row, no number: the row is no card.
      count={count - asking || undefined}
      links={[
        // R45: Documents keeps a door on Home whenever there is a document to open.
        ...((documents.data?.documents.length ?? 0) > 0
          ? [{ label: "Documents", go: () => navigator.go("documents") }]
          : []),
        { label: "All", go: () => navigator.go("trail") },
      ]}
    >
      {(brief || rows.length > 0) && (
        <HomeRows>
          {brief && <BriefRow brief={brief} onRead={() => open(brief)} />}
          {rows.map((line) => {
            const key = keyOf(line);
            switch (line.kind) {
              case "found":
                return (
                  <Finding
                    key={key}
                    rowKey={key}
                    work={line.work}
                    open={opened === key}
                    onToggle={toggle(key)}
                  />
                );
              case "wrote":
                return <Wrote key={key} doc={line.doc} onOpen={() => open(line.doc)} />;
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

/** A row's time, drawn only under the pointer or as the keyboard's place (REDESIGN-R5 15.16);
 * it stays in the row's accessible description. */
function RowTime({ at }: { at: string }) {
  return <span className={ROW_TIME}>{at}</span>;
}

/** A document Atlas wrote today: it opens in Documents. Its heading, unread in full ink and read
 * quieter (`titleLook`), and its one line when it has one; its mark says it was written, so no
 * kind word (REDESIGN-R5 P4), and where it came from is in its description only. */
function Wrote({ doc, onOpen }: { doc: DocSummary; onOpen: () => void }) {
  const read = doc.readAt !== null;
  return (
    <HomeRow
      icon={docIcon(doc)}
      title={<span className={read ? titleLook(read) : undefined}>{headingOf(doc)}</span>}
      line={doc.line || undefined}
      end={<RowTime at={clockOf(new Date(doc.at))} />}
      // Its printed heading, word for word, then its state (R120, R136): `, unread` while unread; a
      // read one says nothing more. What it is goes in the description.
      label={unreadName(headingOf(doc), !read)}
      description={[
        "Wrote",
        doc.line ? kindName(doc) : null,
        doc.line || topLine(doc),
        clockOf(new Date(doc.at)),
      ]
        .filter(Boolean)
        .join(", ")}
      onOpen={onOpen}
      listKey={`wrote:${doc.id}`}
    />
  );
}

/** The card a Result's row puts on screen (Seen): the approval card Atlas carried out, whose record
 * is `card:<its id>`; none for a Result of no card. */
function resultSeen(record: TrailRecord): readonly SeenCard[] {
  const id = record.id.startsWith(CARD_RECORD) ? record.id.slice(CARD_RECORD.length) : "";
  return id ? [{ card_id: id, card: "approval" }] : [];
}

const CARD_RECORD = "card:";

/** A Result: what Atlas did with no card, by what let it go, with the done mark and its tag (an
 * Answer while it carries no money); opened, it shows in place (`HomeResult`). */
function Did({
  rowKey,
  record,
  open,
  onToggle,
}: {
  rowKey: string;
  record: TrailRecord;
  open: boolean;
  onToggle: () => void;
}) {
  const lit = useStore($target) === rowKey;
  return (
    <HomeRow
      icon={iconOf(record)}
      done={record.out ? "out" : true}
      // R104: a Result the user has seen stays, told by its weight.
      title={
        record.unseen ? record.text : <span className="font-normal text-ink-2">{record.text}</span>
      }
      // What let it go is a sentence of its own, not where it came from: it stays.
      // R174: the user's rule quoted here is their content, marked as the open box's was.
      line={ownWordsMarked(byWords(record.by)) || undefined}
      end={
        // The time before the money, so every row's figure ends on the row's right edge (R26).
        <>
          {record.at && <RowTime at={clockOf(new Date(record.at))} />}
          <CategoryTag
            figureOnly={!open}
            financial={record.financial}
            worth={typeof record.worth === "object" ? record.worth : undefined}
          />
        </>
      }
      label={newName(record.text, !!record.unseen)}
      expanded={open}
      description={["Did", byWords(record.by), record.at ? clockOf(new Date(record.at)) : null]
        .filter(Boolean)
        .join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={resultSeen(record)}
      body={
        open && (
          <div className="animate-open py-2.5 pr-3 pl-12 motion-reduce:animate-none">
            <HomeResult record={record} bare />
          </div>
        )
      }
    />
  );
}

/** The unread morning brief: the list's first row, raised, its headline and its first line
 * (REDESIGN-R5 01, not a card). Opening it reads it in Documents, which marks it read. */
function BriefRow({ brief, onRead }: { brief: DocSummary; onRead: () => void }) {
  const at = clockOf(new Date(brief.at));
  return (
    <HomeRow
      icon={docIcon(brief)}
      unread
      title={headingOf(brief)}
      line={brief.line || kindName(brief)}
      end={<RowTime at={at} />}
      label={unreadName(headingOf(brief), true)}
      description={[kindName(brief), brief.line, at].filter(Boolean).join(", ")}
      onOpen={onRead}
      listKey={`wrote:${brief.id}`}
    />
  );
}

/** A Finding, a line (where it came from, and its Grow, Save or Answer at the end); opened, its body
 * shows in place under the row's title, with its keys. A first look's finding counts as seen once its line is on screen. */
function Finding({
  rowKey,
  work,
  open,
  onToggle,
}: {
  rowKey: string;
  work: ExecutionCard;
  open: boolean;
  onToggle: () => void;
}) {
  const seen = useDiscoveryVisibility<HTMLSpanElement>(work.id);
  const lit = useStore($target) === rowKey;
  // R116: one the user opened today stays, told by its weight, as a read Result is (R104).
  const read = findingRead(work.id) && !open;
  return (
    <HomeRow
      icon="eye"
      title={
        <span ref={seen} className={read ? "font-normal text-ink-2" : undefined}>
          {work.title}
        </span>
      }
      end={
        <>
          <RowTime at={shortWhenOf(work.scheduled_at * 1000)} />
          <WorkCategoryTag work={work} figureOnly={!open} />
        </>
      }
      label={newName(work.title, !read)}
      expanded={open}
      description={["Found", aboutWords(work), shortWhenOf(work.scheduled_at * 1000)]
        .filter(Boolean)
        .join(", ")}
      onOpen={onToggle}
      listKey={rowKey}
      card={rowKey}
      lit={lit}
      onClose={onToggle}
      seen={[{ card_id: work.id, card: "atlas" }]}
      body={
        open && (
          <div className="animate-open py-2.5 pr-3 pl-12 motion-reduce:animate-none">
            <ReasonPlace place={{ list: "found", work }}>
              <ResultCard work={work} bare />
            </ReasonPlace>
          </div>
        )
      }
    />
  );
}
