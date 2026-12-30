// A person's, a company's, a deal's or a topic's Rolodex page
// (docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md,
// docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md).
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useRef, useState } from "react";
import { useBacks } from "../../api/backs";
import type { CalendarMeeting } from "../../api/meetings";
import { useNeeds } from "../../api/needs";
import type { PersonReminder } from "../../api/person";
import {
  type PageDeal,
  type PageOwed,
  pageRefOf,
  type RolodexPage,
  useRolodexPage,
} from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { Face } from "../../components/face";
import { Icon } from "../../components/icon";
import { AtlasLine, Page, ReadFailed, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { Walk } from "../../components/walk";
import { dayStartIn, inSentence } from "../../lib/time";
import { useNow } from "../../lib/use-now";
import { useGivenRoom } from "../../lib/use-given-room";
import { markAsked, useAsked } from "../../store/asked";
import { openBox } from "../../store/atlas-box";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { cn } from "../../lib/utils";
import { PageAsk } from "../page-ask/PageAsk";
import { rolodexPageAsk } from "../page-ask/page-asks";
import { meetingsWith, needsAbout, nextOf, themOf, useMeetingsAround } from "../calendar";
import {
  CompanyMark,
  dayOf,
  firstNameOf,
  kindWord,
  linkName,
  initials,
  useOpenPage,
} from "../rolodex";
import { askInBackground, useBackground } from "../session";
import { type Crumb, useScreenMeta } from "../shell/screen-meta";
import { areaLabel, isAreaId } from "../work";
import { linkNamesOf, type IntroRequest, Known } from "./Known";
import { Now, type NowFacts, nowSize, REPLY, waitsOf } from "./Now";
import { InlineHandles } from "./PageFacts";
import { PageHistory, SourceNote } from "./PageModals";
import { pageLine } from "./page-line";
import { placeOfLink, withAccountsAsWords, withPageLinks } from "./page-links";
import { ReminderSheet, useReminder } from "./Reminder";
import { isReminderAsk } from "./reminder-words";
import { isDrawn, plainWords } from "./touches";
import { Timeline } from "./Timeline";
import { marksOf } from "./line-of-days";
import "./person.css";

/** The page of the work area they were opened from, which Back returns to; null from anywhere
 * else. */
function openedFrom(before: { section: string } | undefined): Crumb | null {
  const from = before?.section;
  return isAreaId(from) ? [areaLabel(from), [from]] : null;
}

export function PersonPage() {
  const nav = useStore(useNavigator().$nav);
  const id = (nav.id ?? "").trim();
  const ref = id ? pageRefOf(id) : null;
  const read = useRolodexPage(ref);
  const missing = !id || read.data === null;
  useScreenMeta({
    crumbs: [
      openedFrom(nav.history.at(-1)) ?? ["People", ["rolodex"]],
      [missing ? "Not found" : (read.data?.entry.name ?? "")],
    ],
  });
  if (missing) return <Missing named={!!id} />;
  return <OnePage key={id} read={read} />;
}

function Missing({ named }: { named: boolean }) {
  const navigator = useNavigator();
  const text = named
    ? "Atlas has no page for them in People yet."
    : "No one was named, so there is no page to show.";
  return (
    <Page
      title="Not in People"
      measure="wide"
      line={
        <AtlasLine
          text={text}
          acts={[
            {
              label: "Back to People",
              run: () => navigator.go("rolodex"),
              primary: true,
              effect: "goes",
              doing: "Going back to People",
            },
          ]}
        />
      }
    />
  );
}

type Beside = { source: string } | "history" | { remind: string | null } | "carry" | null;

const shortName = (page: RolodexPage) =>
  page.entry.kind === "person" ? firstNameOf(page.entry.name) : page.entry.name;

const addressOf = (page: RolodexPage | null) =>
  page?.handles.find((handle) => handle.includes("@")) ?? null;

function OnePage({ read }: { read: ReturnType<typeof useRolodexPage> }) {
  const page = read.data ?? null;
  const background = useBackground();
  const zone = useRepZone();
  const offline = useStore(useReach().$reach) === "offline";
  const open = useOpenPage();
  const backs = useBacks();
  const askField = useRef<HTMLTextAreaElement>(null);
  const [beside, setBeside] = useState<Beside>(null);
  const now = useNow(60_000);
  // The user's own day: a touch from today must not read as tomorrow's west of Greenwich.
  const dayStart = dayStartIn(now, zone);
  const short = page ? shortName(page) : "";
  const email = addressOf(page);
  const reminds = backs.proactivity && !!email;
  const remind = useReminder(reminds ? email : null, short, offline);
  const follow = (href: string) => {
    const place = placeOfLink(href);
    if (!place) return null;
    return "page" in place ? () => open(place.page) : () => setBeside({ source: place.source });
  };
  const fix = (part?: string) => {
    openBox();
    const field = askField.current;
    if (!field) return;
    field.focus();
    // Typed as the user would, so the box keeps it with the rest of their words.
    if (part && !field.value) document.execCommand?.("insertText", false, `Fix ${part}: `);
  };
  const asked = useAsked();
  const doIt = (what: string) => {
    if (!page) return;
    const went = askInBackground(
      background,
      `${what} (${page.entry.name}, People page ${page.entry.path})`,
      "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
    );
    if (went) markAsked(page.entry.path, what);
  };
  const resolved = page ? pageLine({ page, short, now, zone }, { doIt }) : null;
  const topLine =
    read.isError && !page && offline ? (
      <ReadFailed what="this page" busy={read.isFetching} onRetry={() => void read.refetch()} />
    ) : read.isError && !page ? (
      <AtlasLine
        text="Atlas can't reach this page right now. Nothing on it changed."
        acts={[
          {
            label: "Try again",
            run: () => void read.refetch(),
            primary: true,
            effect: "goes",
            doing: "Trying again",
          },
        ]}
      />
    ) : !page ? (
      <AtlasLine text="Atlas is opening this page." />
    ) : resolved?.text ? (
      <AtlasLine
        text={resolved.text}
        acts={resolved.acts}
        ask={{ cue: `Fix ${short}'s page`, seen: "ask for a fix", run: () => fix() }}
      />
    ) : undefined;
  const askIntro = ({ through, target, contextOnly }: IntroRequest) => {
    const viaName = linkName(through);
    const targetName = linkName(target);
    const pages = `${target.path} and ${through.path}`;
    const prompt = contextOnly
      ? `Draft a short note to ${viaName} asking for context on ${targetName} and the best warm path in. Write to ${viaName} only; nothing to ${targetName}. Their People pages: ${pages}.`
      : `Ask ${viaName} to introduce me to ${targetName}. Draft the note to ${viaName} only, with a forwardable paragraph; nothing to ${targetName} directly. Their People pages: ${pages}.`;
    askInBackground(
      background,
      prompt,
      "Atlas is drafting the note. It waits in Needs you unless one of your rules lets it go.",
    );
  };
  return (
    <Page
      measure="walk"
      className={cn("person-page", page && isUnwritten(page) && "person-little")}
      head={
        <PageHead page={page} onOpen={open}>
          <HeadKeys
            ready={!!page}
            updated={page ? dayOf(page.entry.updated, dayStart, zone) : null}
            onRemind={reminds ? () => setBeside({ remind: null }) : null}
            reminded={remind.reminder ? `A reminder is already set for ${short}` : null}
            onHistory={() => setBeside("history")}
          />
        </PageHead>
      }
      line={topLine}
    >
      {!page ? (
        read.isError ? null : (
          <Skeleton />
        )
      ) : (
        <Body
          page={page}
          short={short}
          now={now}
          dayStart={dayStart}
          reminder={remind.reminder}
          onCancelReminder={remind.cancelSet}
          onRemind={reminds && !remind.reminder ? (day) => setBeside({ remind: day }) : null}
          onMoveReminder={remind.move}
          onChangeReminder={() => setBeside("carry")}
          onDo={doIt}
          underWay={(what) => asked(page.entry.path, what)}
          onFix={fix}
          follow={follow}
          onOpen={open}
          onIntro={askIntro}
        />
      )}
      {page && (
        <PageAsk
          key={page.entry.path}
          field={askField}
          actions={resolved?.action ? [resolved.action] : []}
          chatFallback
          take={(words) =>
            reminds && email && isReminderAsk(words) ? remind.set({ email, text: words }) : null
          }
          spec={rolodexPageAsk({
            path: page.entry.path,
            name: page.entry.name,
            short,
            role: [page.entry.title, page.entry.company_name].filter(Boolean).join(", ") || null,
            body: page.body.split("\n"),
          })}
          kept={`rolodex-page:${page.entry.path}`}
          keep={`person:${page.entry.path}`}
        />
      )}
      {beside !== null && typeof beside === "object" && "source" in beside && (
        <SourceNote path={beside.source} onClose={() => setBeside(null)} />
      )}
      {beside === "history" && page && (
        <PageHistory path={page.entry.path} offline={offline} onClose={() => setBeside(null)} />
      )}
      {email &&
        (beside === "carry" || (typeof beside === "object" && beside && "remind" in beside)) && (
          <ReminderSheet
            email={email}
            first={short}
            offline={offline}
            on={beside === "carry" ? null : beside.remind}
            carried={beside === "carry" ? remind.reminder : null}
            onSet={remind.set}
            onMove={remind.move}
            onClose={() => setBeside(null)}
          />
        )}
    </Page>
  );
}

function HeadKeys({
  ready,
  updated,
  onRemind,
  reminded,
  onHistory,
}: {
  ready: boolean;
  /** When the page was last written: "Today". */
  updated: string | null;
  onRemind: (() => void) | null;
  reminded: string | null;
  onHistory: () => void;
}) {
  return (
    <>
      {onRemind && (
        <Button
          variant="quiet"
          size="sm"
          onClick={onRemind}
          disabled={!!reminded}
          title={reminded ?? undefined}
        >
          <Icon name="clock" size="xs" />
          Remind me
        </Button>
      )}
      <Button
        variant="quiet"
        size="sm"
        onClick={onHistory}
        disabled={!ready}
        title={updated ? `Page updated ${inSentence(updated)}` : undefined}
      >
        <Icon name="history" size="xs" />
        Page history
      </Button>
    </>
  );
}

function PageHead({
  page,
  onOpen,
  children,
}: {
  page: RolodexPage | null;
  onOpen: (path: string) => void;
  children: ReactNode;
}) {
  const entry = page?.entry;
  const kind = entry ? kindWord(entry) : null;
  return (
    <div className="flex flex-wrap items-start gap-x-5 gap-y-3">
      {entry?.kind === "company" ? (
        <CompanyMark name={entry.name} size="xl" />
      ) : entry?.kind === "deal" || entry?.kind === "topic" ? null : (
        <Face name={entry?.name ?? ""} initials={initials(entry?.name ?? "")} size="xl" />
      )}
      <div className="flex min-w-[220px] flex-1 flex-col gap-0.5 self-center">
        <h1
          tabIndex={-1}
          data-content=""
          className="m-0 font-display text-page [overflow-wrap:anywhere] outline-none max-[760px]:text-page-narrow"
        >
          {entry?.name ?? ""}
        </h1>
        <div
          data-page-line=""
          className="flex w-fit flex-wrap items-center gap-x-1.5 gap-y-1 text-meta text-ink-2"
        >
          {(entry?.title || entry?.company) && (
            <span data-content="">
              {entry.title}
              {entry.title && entry.company ? ", " : ""}
              {entry.company && (
                <button
                  type="button"
                  onClick={() => entry.company && onOpen(entry.company)}
                  className="rounded-[6px] underline decoration-hair underline-offset-[3px] hover:text-ink"
                >
                  {entry.company_name ?? entry.company}
                </button>
              )}
            </span>
          )}
          {[kind, ...(entry?.labels ?? [])].filter(Boolean).map((word, i) => (
            <Fragment key={word}>
              {(i > 0 || entry?.title || entry?.company) && <span aria-hidden="true">·</span>}
              <span data-content="">{word}</span>
            </Fragment>
          ))}
          {page && <InlineHandles page={page} />}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

/** "VP Operations at Acme." and nothing else, which the head has just said. */
function saysOnlyTheHead(page: RolodexPage, markdown: string): boolean {
  const { title, company_name: company } = page.entry;
  if (!title || !company) return false;
  const plain = plainWords(markdown.replace(/\[\[companies\/[^\]|]+\]\]/g, company));
  return plain.replace(/\.$/, "").toLowerCase() === `${title} at ${company}`.toLowerCase();
}

/** What the overview has said in fewer words. */
const OVERVIEW_COVERED = new Set(["about them", "where it stands"]);

/** The deals open here: a company's own, the deal a deal's page is, a person's largest. */
function dealsOf(page: RolodexPage): PageDeal[] {
  const { entry } = page;
  if (entry.kind === "deal") return entry.deal ? [entry.deal] : [];
  if (entry.kind !== "person" || !entry.open_deal) return page.deals;
  const deal = entry.open_deal;
  const own = [...page.links_to, ...page.linked_from].find(
    (link) => link.path.startsWith("deals/") && link.name === deal.name,
  );
  return [{ ...deal, crm_stage: null, people: [], page: own?.path ?? null }];
}

/** The people and addresses a page is about, as calendars and drafts name them. */
const whoOn = (page: RolodexPage) =>
  page.entry.kind === "person"
    ? themOf({ names: [page.entry.name], handles: page.handles })
    : themOf({
        names: page.people.map((person) => person.name),
        handles: page.people.flatMap((person) => person.handle ?? []),
        domains: page.domains,
      });

/** A page Atlas keeps and hasn't written anything on yet. */
const isUnwritten = (page: RolodexPage) => !page.overview && page.sections.length === 0;

/** A big window's body: with little known of someone there is room for where they work. */
const ROOMY_PX = 800;
/** Under this the timeline and what is known don't both stand whole, and share one lane. */
const BOTH_PX = 520;
/** What the page's body is given at a laptop's window, until it is measured. */
/** Round a lane: room for a shadow, and its rule. */
const ROUND_LANE_PX = 46;
const ONE_LANE_MOST = 344;
/** The days under what waits at now, and the room over it. */
const NOW_ROUND_PX = 60;
/** What is known has at least this much under the ground, its gap and its rule with it. */
const KNOWN_LEAST_PX = 380;
const BEFORE = { width: 1200, height: 668 };

function Body({
  page,
  short,
  now,
  dayStart,
  reminder,
  onCancelReminder,
  onRemind,
  onMoveReminder,
  onChangeReminder,
  onDo,
  underWay,
  onFix,
  follow,
  onOpen,
  onIntro,
}: {
  page: RolodexPage;
  short: string;
  now: number;
  dayStart: number;
  reminder: PersonReminder | null;
  onCancelReminder: () => void;
  onRemind: ((day: string) => void) | null;
  onMoveReminder: (day: string) => Promise<boolean>;
  onChangeReminder: () => void;
  onDo: (what: string) => void;
  underWay: (what: string) => boolean;
  onFix: (part: string) => void;
  follow: (href: string) => (() => void) | null;
  onOpen: (path: string) => void;
  onIntro: (req: IntroRequest) => void;
}) {
  const zone = useRepZone();
  const navigator = useNavigator();
  const [source, setSource] = useState<string | null>(null);
  const [owed, setOwed] = useState<PageOwed | null>(null);
  const them = whoOn(page);
  const meetings = meetingsWith(useMeetingsAround(now), them);
  const drafts = needsAbout(useNeeds().items, them);
  const deals = dealsOf(page);
  const openMeeting = (m: CalendarMeeting) => navigator.go("meeting", { id: m.id });
  const marks = marksOf({
    sections: page.sections,
    meetings,
    deals,
    reminder,
    now,
    zone,
  });
  const sections = page.sections.filter(
    (section) =>
      !isDrawn(section) &&
      !saysOnlyTheHead(page, section.markdown) &&
      !(page.overview && OVERVIEW_COVERED.has(section.heading.trim().toLowerCase())),
  );
  const names = linkNamesOf(page);
  const facts: NowFacts = {
    page,
    drafts,
    meeting: nextOf(meetings, now, zone),
    reminder,
    now,
    dayStart,
    zone,
    underWay,
  };
  const waits = waitsOf(facts);
  const body = useRef<HTMLDivElement>(null);
  const room = useGivenRoom(body, BEFORE);
  const { company: workplace } = page.entry;
  const beside = useRolodexPage(
    room.height >= ROOMY_PX && isUnwritten(page) && workplace ? pageRefOf(workplace) : null,
  );
  const ground = waits.length > 0 || marks.length > 0 || !!onRemind;
  const oneLane = ground && room.height < BOTH_PX;
  const doOwed = (one: PageOwed) => onDo(one.what);
  const laneTall = oneLane ? Math.min(ONE_LANE_MOST, room.height - ROUND_LANE_PX) : null;
  const size = nowSize(waits.length, laneTall === null ? 0 : laneTall - NOW_ROUND_PX);
  const timeline = ground && (
    <Timeline
      marks={marks}
      now={now}
      zone={zone}
      short={short}
      source={source}
      owedLit={owed}
      size={size}
      tall={laneTall}
      most={room.height - KNOWN_LEAST_PX}
      text={(markdown) => withPageLinks(withAccountsAsWords(markdown), names)}
      follow={follow}
      moves={{
        openMeeting,
        openPage: onOpen,
        remind: onRemind,
        moveReminder: onMoveReminder,
        changeReminder: onChangeReminder,
        cancelReminder: onCancelReminder,
      }}
    >
      {waits.length > 0 ? (
        <Now
          facts={facts}
          waits={waits}
          tile={size.tile}
          moves={{
            review: (need) => navigator.go("approvals", { tab: need.part.card.id }),
            openMeeting,
            cancelReminder: onCancelReminder,
            doIt: doOwed,
            reply: () => onDo(REPLY),
            light: setOwed,
          }}
        />
      ) : null}
    </Timeline>
  );
  const known = (
    <Known
      page={page}
      short={short}
      sections={sections}
      deals={deals}
      owes={page.owes.some((one) => one.who === "user" && !one.lapsed)}
      dayStart={dayStart}
      zone={zone}
      follow={follow}
      onOpen={onOpen}
      onIntro={onIntro}
      onFix={onFix}
      onSource={setSource}
      bare={oneLane}
      company={beside.data ?? null}
    />
  );
  return (
    <div ref={body} data-walk="" className="person-body">
      {oneLane ? (
        <Walk label={`${short}, day by day`} flat>
          {timeline}
          {known}
        </Walk>
      ) : (
        <>
          {timeline}
          {known}
        </>
      )}
    </div>
  );
}
