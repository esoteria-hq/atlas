// A person's, a company's, a deal's or a topic's Rolodex page
// (docs/adr/2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md,
// docs/adr/2026-11-26-deals-and-topics-get-rolodex-pages.md).
import { useStore } from "@nanostores/react";
import { Fragment, type ReactNode, useRef, useState } from "react";
import { useBacks } from "../../api/backs";
import { useMeetings } from "../../api/meetings";
import { pageRefOf, type RolodexPage, useRolodexPage } from "../../api/rolodex-pages";
import { useRepZone } from "../../api/settings";
import { Icon } from "../../components/icon";
import { AtlasLine, Page, Skeleton } from "../../components/page";
import { Button } from "../../components/ui/button";
import { useNavigator } from "../../store/nav";
import { useReach } from "../../store/reach";
import { PageAsk } from "../page-ask/PageAsk";
import type { PageAction } from "../page-ask/PageAnswers";
import { rolodexPageAsk } from "../page-ask/page-asks";
import { askInBackground, useBackground } from "../session";
import { useScreenMeta } from "../shell/screen-meta";
import { PageHistory, SourceNote } from "./PageDrawers";
import { MergePageSheet } from "./MergePageSheet";
import { InlineHandles, Owes, PageDetails } from "./PageFacts";
import { AtGlance, isHistorySection, OpenSections } from "./PageGlance";
import { pageLine } from "./page-line";
import { placeOfLink } from "./page-links";
import { useRovingList } from "../../components/use-roving-list";
import { cn } from "../../lib/utils";
import { ReminderSheet, useReminder } from "./Reminder";
import { isReminderAsk } from "./reminder-words";
import { dayWindow, endOf } from "../calendar";
import { useNow } from "../../lib/use-now";
import { firstNameOf, initials, kindWord, newestTouch, touchParts, useOpenPage } from "../rolodex";

export function PersonPage() {
  const nav = useStore(useNavigator().$nav);
  const id = (nav.id ?? "").trim();
  const ref = id ? pageRefOf(id) : null;
  const read = useRolodexPage(ref);
  const missing = !id || read.data === null;
  useScreenMeta({
    crumbs: [["Rolodex", ["rolodex"]], [missing ? "Not found" : (read.data?.entry.name ?? "")]],
  });
  if (missing) return <Missing named={!!id} />;
  const heading =
    read.data?.entry.name ??
    (nav.section === "person" && read.isPending ? "Opening person page" : "");
  return <OnePage key={id} read={read} heading={heading} />;
}

function Missing({ named }: { named: boolean }) {
  const navigator = useNavigator();
  const text = named
    ? "Atlas has no page for them in your Rolodex yet."
    : "No one was named, so there is no page to show.";
  return (
    <Page
      title="Not in your Rolodex"
      measure="wide"
      line={
        <AtlasLine
          text={text}
          acts={[
            {
              label: "Back to Rolodex",
              run: () => navigator.go("rolodex"),
              primary: true,
              effect: "goes",
              doing: "Going back to your Rolodex",
            },
          ]}
        />
      }
    />
  );
}

type Beside = { source: string } | "history" | "remind" | "merge" | null;

const shortName = (page: RolodexPage) =>
  page.entry.kind === "person" ? firstNameOf(page.entry.name) : page.entry.name;

const addressOf = (page: RolodexPage | null) =>
  page?.handles.find((handle) => handle.includes("@")) ?? null;

function OnePage({ read, heading }: { read: ReturnType<typeof useRolodexPage>; heading: string }) {
  const page = read.data ?? null;
  const navigator = useNavigator();
  const background = useBackground();
  const zone = useRepZone();
  const offline = useStore(useReach().$reach) === "offline";
  const open = useOpenPage();
  const backs = useBacks();
  const askField = useRef<HTMLTextAreaElement>(null);
  const [beside, setBeside] = useState<Beside>(null);
  const now = useNow(60_000);
  const short = page ? shortName(page) : "";
  const email = addressOf(page);
  const reminds = backs.proactivity && !!email;
  const remind = useReminder(reminds ? email : null, short, offline);
  const meeting = useMeetingWith(page, now);
  const follow = (href: string) => {
    const place = placeOfLink(href);
    if (!place) return null;
    return "page" in place ? () => open(place.page) : () => setBeside({ source: place.source });
  };
  const fix = () => askField.current?.focus();
  const resolved = page
    ? pageLine(
        { page, short, reminder: remind.reminder, meeting, now, zone },
        {
          cancelReminder: remind.cancelSet,
          doIt: (what) =>
            askInBackground(
              background,
              `${what} (${page.entry.name}, Rolodex page ${page.entry.path})`,
              "Atlas is on it. A message it drafts waits in Needs you unless one of your rules lets it go.",
            ),
          openMeeting: (m) => navigator.go("meeting", { id: m.id }),
        },
      )
    : null;
  const topLine =
    read.isError && !page ? (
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
        ask={{ cue: `Fix ${short}'s page`, seen: "ask for a fix", run: fix }}
      />
    ) : undefined;
  return (
    <Page
      docked={!!page}
      measure="wide"
      head={
        <PageHead heading={heading} page={page} now={now} onOpen={open}>
          <HeadKeys
            ready={!!page}
            action={resolved?.action ?? null}
            onRemind={reminds ? () => setBeside("remind") : null}
            reminded={remind.reminder ? `A reminder is already set for ${short}` : null}
            onMerge={
              page && (page.entry.kind === "person" || page.entry.kind === "company")
                ? () => setBeside("merge")
                : null
            }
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
        <Body page={page} now={now} follow={follow} onOpen={open} />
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
      {beside !== null && typeof beside === "object" && (
        <SourceNote path={beside.source} onClose={() => setBeside(null)} />
      )}
      {beside === "history" && page && (
        <PageHistory path={page.entry.path} offline={offline} onClose={() => setBeside(null)} />
      )}
      {beside === "merge" && page && (
        <MergePageSheet page={page} offline={offline} onClose={() => setBeside(null)} />
      )}
      {beside === "remind" && email && (
        <ReminderSheet
          email={email}
          first={short}
          offline={offline}
          onSet={remind.set}
          onClose={() => setBeside(null)}
        />
      )}
    </Page>
  );
}

function HeadKeys({
  ready,
  action,
  onRemind,
  reminded,
  onMerge,
  onHistory,
}: {
  ready: boolean;
  action: PageAction | null;
  onRemind: (() => void) | null;
  reminded: string | null;
  onMerge: (() => void) | null;
  onHistory: () => void;
}) {
  return (
    <>
      {action && (
        <Button variant="quiet" size="sm" onClick={action.run} disabled={!ready}>
          {action.label}
        </Button>
      )}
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
      {onMerge && (
        <Button variant="quiet" size="sm" onClick={onMerge} disabled={!ready}>
          <Icon name="people" size="xs" />
          Merge
        </Button>
      )}
      <Button variant="quiet" size="sm" onClick={onHistory} disabled={!ready}>
        <Icon name="layers" size="xs" />
        History
      </Button>
    </>
  );
}

function PageHead({
  heading,
  page,
  now,
  onOpen,
  children,
}: {
  heading: string;
  page: RolodexPage | null;
  now: number;
  onOpen: (path: string) => void;
  children: ReactNode;
}) {
  const zone = useRepZone();
  const entry = page?.entry;
  const word = entry ? kindWord(entry) : null;
  const touch =
    entry?.kind === "person"
      ? touchParts(entry, now, zone, newestTouch(page?.sections ?? []))
      : null;
  const sub = [
    word ? (
      <span key="word" data-content="">
        {word}
      </span>
    ) : null,
    touch ? (
      <span key="touch">
        {touch.lead}
        {touch.day && (
          <>
            {" "}
            <span data-content="">{touch.day}</span>
          </>
        )}
      </span>
    ) : null,
  ].filter(Boolean);
  return (
    <div className="flex flex-wrap items-center gap-4">
      <span
        aria-hidden="true"
        className="grid size-14 flex-none place-items-center rounded-full bg-paper-3 text-[1.125rem] text-ink-2 shadow-[inset_0_0_0_1px_var(--color-hair-2)]"
      >
        {entry ? initials(entry.name) : null}
      </span>
      <div className="flex min-w-[220px] flex-1 flex-col gap-0.5">
        <h1
          tabIndex={-1}
          data-content=""
          className="m-0 font-display text-page font-normal [overflow-wrap:anywhere] max-[760px]:text-[22px]"
        >
          {heading}
        </h1>
        {(entry?.title || entry?.company) && (
          <span data-content="" className="text-meta text-ink-2">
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
        {sub.length > 0 && (
          <span className="text-faint text-ink-3">
            {sub.map((part, i) => (
              <Fragment key={i}>
                {i > 0 && " · "}
                {part}
              </Fragment>
            ))}
          </span>
        )}
        {page && <InlineHandles page={page} now={now} />}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </div>
  );
}

function useMeetingWith(page: RolodexPage | null, now: number) {
  const [todayFrom, todayTo] = dayWindow(new Date(now));
  const today = useMeetings(todayFrom, todayTo).data?.meetings ?? [];
  if (!page) return null;
  const theirs = new Set(
    [page.entry.name, ...page.handles].map((said) => said.trim().toLowerCase()),
  );
  return (
    today.find(
      (m) => endOf(m) > now && m.attendees.some((name) => theirs.has(name.trim().toLowerCase())),
    ) ?? null
  );
}

type ProfileTab = "overview" | "history" | "details";

const PROFILE_TABS: readonly { key: ProfileTab; label: string }[] = [
  { key: "overview", label: "Overview" },
  { key: "history", label: "History & touches" },
  { key: "details", label: "Details & notes" },
];

function Body({
  page,
  now,
  follow,
  onOpen,
}: {
  page: RolodexPage;
  now: number;
  follow: (href: string) => (() => void) | null;
  onOpen: (path: string) => void;
}) {
  const [tab, setTab] = useState<ProfileTab>("overview");
  const zone = useRepZone();
  const { ref, onKeyDown, onFocus } = useRovingList<HTMLDivElement>({ fromRest: true });
  const historySections = page.sections.filter((section) => isHistorySection(section.heading));
  const detailSections = page.sections.filter((section) => !isHistorySection(section.heading));
  const overviewFallback = detailSections.length > 0 ? detailSections : historySections;
  return (
    <div
      ref={ref}
      onKeyDown={onKeyDown}
      onFocus={onFocus}
      className="flex min-w-0 flex-col gap-6 pb-6"
    >
      <div
        role="tablist"
        aria-label="Profile sections"
        className="flex flex-wrap items-center gap-5 border-b border-hair-2 pb-1"
      >
        {PROFILE_TABS.map((item) => {
          const active = tab === item.key;
          return (
            <button
              key={item.key}
              data-raw="tab"
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => setTab(item.key)}
              className={cn(
                "relative inline-flex items-center px-0 pt-1.5 pb-2.5 text-body transition-colors",
                active
                  ? "font-medium text-ink after:absolute after:inset-x-0 after:-bottom-[5px] after:h-[2px] after:rounded-full after:bg-ink"
                  : "font-normal text-ink-3 hover:text-ink",
              )}
            >
              {item.label}
            </button>
          );
        })}
      </div>

      {tab === "overview" && (
        <div
          role="tabpanel"
          aria-label="Overview"
          className="flex min-w-0 max-w-[720px] flex-col gap-6"
        >
          {page.overview ? (
            <AtGlance overview={page.overview} />
          ) : (
            <>
              <Owes owes={page.owes} now={now} zone={zone} />
              {overviewFallback.length > 0 ? (
                <OpenSections page={page} sections={overviewFallback} follow={follow} />
              ) : (
                <p className="m-0 text-meta text-ink-3">Atlas hasn't written this page yet.</p>
              )}
            </>
          )}
        </div>
      )}

      {tab === "history" && (
        <div
          role="tabpanel"
          aria-label="History & touches"
          className="flex min-w-0 max-w-[720px] flex-col gap-6"
        >
          {historySections.length > 0 ? (
            <OpenSections page={page} sections={historySections} follow={follow} />
          ) : (
            <p className="m-0 text-meta text-ink-3">No recorded touches or history yet.</p>
          )}
        </div>
      )}

      {tab === "details" && (
        <div
          role="tabpanel"
          aria-label="Details & notes"
          className="flex min-w-0 max-w-[720px] flex-col gap-6"
        >
          <PageDetails page={page} now={now} onOpen={onOpen} />
          {detailSections.length > 0 && (
            <div className="border-t border-hair-2 pt-6">
              <OpenSections page={page} sections={detailSections} follow={follow} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
